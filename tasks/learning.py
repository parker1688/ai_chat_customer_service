# -*- coding: utf-8 -*-
"""
学习相关异步任务 - 运营级别
"""
import logging
from celery import shared_task
from celery.utils.log import get_task_logger
from datetime import datetime

from extensions import db
from models.learning_task import LearningTask
from core.monitor import metrics_collector

logger = get_task_logger(__name__)


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
    soft_time_limit=1800,
    time_limit=2100,
    name='tasks.learning.run_learning_task'
)
def run_learning_task(self, tenant_id: int, force: bool = False, question: str = None, answer: str = None, intent: str = None):
    """
    执行学习任务
    :param tenant_id: 租户ID
    :param force: 是否强制学习
    :param question: 用户问题（可选，用于记录）
    :param answer: AI回答（可选，用于记录）
    :param intent: 意图（可选，用于记录）
    :return: 任务结果
    """
    # 局部导入，避免循环导入
    from services.learning_service import LearningService
    
    task_id = self.request.id
    logger.info(f"Starting learning task {task_id} for tenant {tenant_id}, force={force}")

    start_time = datetime.utcnow()

    try:
        service = LearningService()
        task = service.run_learning(
            tenant_id=tenant_id,
            trigger_type='scheduled' if not force else 'manual',
            force=force,
            task_id=task_id,
        )

        if task:
            processing_time = (datetime.utcnow() - start_time).total_seconds()

            # 记录指标
            metrics_collector.record_async_task(
                task_name='learning',
                tenant_id=tenant_id,
                success=True,
                processing_time=processing_time,
                metadata={
                    'round': task.round,
                    'samples': task.total_samples,
                    'optimized': task.optimized_count
                }
            )

            logger.info(
                f"Learning task {task_id} completed: "
                f"round={task.round}, samples={task.total_samples}, "
                f"optimized={task.optimized_count}, time={processing_time:.2f}s"
            )

            return {
                'status': 'success',
                'task_id': task_id,
                'tenant_id': tenant_id,
                'round': task.round,
                'sample_count': task.total_samples,
                'optimized_count': task.optimized_count,
                'guardrail_summary': ((task.result or {}) if isinstance(task.result, dict) else {}).get('guardrail_summary') or {},
                'processing_time': processing_time
            }
        else:
            logger.error(f"Learning task {task_id} failed: no task returned")
            return {
                'status': 'failed',
                'task_id': task_id,
                'tenant_id': tenant_id,
                'error': 'No task returned'
            }

    except Exception as e:
        logger.error(f"Learning task {task_id} failed: {e}", exc_info=True)

        # 记录失败指标
        processing_time = (datetime.utcnow() - start_time).total_seconds()
        metrics_collector.record_async_task(
            task_name='learning',
            tenant_id=tenant_id,
            success=False,
            processing_time=processing_time,
            error=str(e)[:200]
        )

        # 重试异常
        self.retry(exc=e)


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 2},
    name='tasks.learning.collect_samples_task'
)
def collect_samples_task(self, tenant_id: int, conversation_id: int):
    """
    采集样本任务
    :param tenant_id: 租户ID
    :param conversation_id: 对话ID
    :return: 样本ID
    """
    from core.learner.collector import SampleCollector
    
    task_id = self.request.id
    logger.info(f"Collecting samples from conversation {conversation_id} for tenant {tenant_id}")

    try:
        collector = SampleCollector(tenant_id)
        sample = collector.collect_from_conversation(conversation_id)

        if sample:
            logger.info(f"Collected sample {sample.id} from conversation {conversation_id}")
            return {
                'status': 'success',
                'sample_id': sample.id,
                'conversation_id': conversation_id,
                'issues': sample.issues
            }
        else:
            logger.info(f"No sample collected from conversation {conversation_id}")
            return {
                'status': 'skipped',
                'conversation_id': conversation_id,
                'reason': 'no_rating_or_exists'
            }

    except Exception as e:
        logger.error(f"Failed to collect sample: {e}", exc_info=True)
        self.retry(exc=e)


@shared_task(name='tasks.learning.scheduled_learning')
def scheduled_learning():
    """
    定时学习任务（每天凌晨2点执行）
    """
    from services.learning_service import LearningService
    from models.tenant import Tenant
    
    logger.info("Starting scheduled learning for all tenants")

    # 获取所有启用了自动学习的租户
    tenants = Tenant.query.filter_by(status=1).all()

    success_count = 0
    fail_count = 0

    for tenant in tenants:
        try:
            # 检查租户是否启用了自动学习
            settings = tenant.settings or {}
            learning_settings = settings.get('learning', {})
            if not learning_settings.get('enabled', True):
                logger.info(f"Tenant {tenant.id} has learning disabled, skipping")
                continue

            # 触发学习
            run_learning_task.delay(tenant.id, force=False)
            success_count += 1

        except Exception as e:
            logger.error(f"Failed to trigger learning for tenant {tenant.id}: {e}")
            fail_count += 1

    logger.info(f"Scheduled learning completed: {success_count} triggered, {fail_count} failed")

    return {
        'status': 'completed',
        'triggered': success_count,
        'failed': fail_count,
        'timestamp': datetime.utcnow().isoformat()
    }


@shared_task(name='tasks.learning.cleanup_old_samples')
def cleanup_old_samples(days: int = 90):
    """
    清理旧样本
    :param days: 保留天数
    """
    from models.learning_sample import LearningSample
    from datetime import datetime, timedelta

    logger.info(f"Cleaning up samples older than {days} days")

    cutoff_date = datetime.utcnow() - timedelta(days=days)

    # 删除已处理的旧样本
    deleted = LearningSample.query.filter(
        LearningSample.status.in_(['applied', 'rejected']),
        LearningSample.created_at < cutoff_date
    ).delete(synchronize_session=False)

    db.session.commit()

    logger.info(f"Cleaned up {deleted} old samples")
    return {'deleted': deleted}