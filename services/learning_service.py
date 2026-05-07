#ai_chat_customer_service/services/learning_service.py
"""
学习服务 - 完整运营级实现
"""
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, Optional

from flask import current_app

from extensions import db
from models.learning_task import LearningTask
from models.learning_sample import LearningSample
from core.learner.engine import LearningEngine
from core.monitor import metrics_collector

# 不要在这里导入 tasks.learning
# from tasks.learning import run_learning_task  # 删除这行

logger = logging.getLogger(__name__)


class LearningService:
    """学习服务 - 运营级别"""

    def __init__(self):
        self.logger = logger

    def run_learning(
        self,
        tenant_id: int,
        trigger_type: str = 'auto',
        force: bool = False,
        task_id: Optional[str] = None,
    ) -> Optional[LearningTask]:
        """
        执行学习
        :param tenant_id: 租户ID
        :param trigger_type: 触发类型
        :param force: 是否强制学习
        :return: LearningTask对象
        """
        try:
            # 检查租户是否存在
            from models.tenant import Tenant
            tenant = db.session.get(Tenant, tenant_id)
            if not tenant:
                self.logger.error(f"Tenant {tenant_id} not found")
                return None

            # 创建学习引擎
            engine = LearningEngine(tenant_id)

            # 执行学习
            task = engine.run_learning(
                trigger_type=trigger_type,
                force=force,
                task_id=task_id,
            )

            return task

        except Exception as e:
            self.logger.error(f"Failed to run learning for tenant {tenant_id}: {e}", exc_info=True)
            return None

    def trigger_learning_async(
        self,
        tenant_id: int,
        force: bool = False
    ) -> Dict[str, Any]:
        """
        异步触发学习
        :param tenant_id: 租户ID
        :param force: 是否强制学习
        :return: 任务信息
        """
        try:
            # 检查是否有正在运行的任务
            running = LearningTask.query.filter_by(
                tenant_id=tenant_id,
                status='running'
            ).first()

            if running:
                # 检查是否超时（超过1小时）
                if running.started_at and (datetime.utcnow() - running.started_at) > timedelta(hours=1):
                    running.status = 'failed'
                    running.error_message = 'timeout'
                    db.session.commit()
                else:
                    return {
                        'status': 'already_running',
                        'task_id': running.task_id,
                        'round': running.round,
                        'started_at': running.started_at.isoformat() if running.started_at else None
                    }

            # 显式投递到 learning 队列，避免落入默认 celery 队列后无人消费。
            from tasks.learning import run_learning_task
            task = run_learning_task.apply_async(
                args=(tenant_id, force),
                queue='learning',
                routing_key='learning',
            )

            return {
                'status': 'triggered',
                'task_id': task.id,
                'tenant_id': tenant_id
            }

        except Exception as e:
            self.logger.error(f"Failed to trigger learning: {e}", exc_info=True)
            return {
                'status': 'failed',
                'error': str(e)
            }

    def trigger_all_learning_async(self, force: bool = False) -> Dict[str, Any]:
        """异步触发所有启用租户的学习任务。"""
        try:
            from models.tenant import Tenant

            tenants = Tenant.query.filter_by(status=1).all()
            triggered = 0
            skipped = 0
            failed = 0
            items = []

            for tenant in tenants:
                settings = tenant.settings or {}
                learning_settings = settings.get('learning', {})
                if not learning_settings.get('enabled', True):
                    skipped += 1
                    items.append({'tenant_id': tenant.id, 'status': 'disabled'})
                    continue

                result = self.trigger_learning_async(tenant.id, force=force)
                status = result.get('status')
                if status in ('triggered', 'already_running'):
                    triggered += 1
                else:
                    failed += 1

                items.append({'tenant_id': tenant.id, 'status': status, 'task_id': result.get('task_id')})

            return {
                'status': 'triggered',
                'total': len(tenants),
                'triggered': triggered,
                'skipped': skipped,
                'failed': failed,
                'items': items,
            }
        except Exception as e:
            self.logger.error(f"Failed to trigger all learning tasks: {e}", exc_info=True)
            return {
                'status': 'failed',
                'error': str(e),
            }

    def get_learning_status(self, tenant_id: int) -> Dict[str, Any]:
        """
        获取学习状态
        :param tenant_id: 租户ID
        :return: 状态字典
        """
        try:
            engine = LearningEngine(tenant_id)
            return engine.get_status()

        except Exception as e:
            self.logger.error(f"Failed to get learning status: {e}", exc_info=True)
            return {
                'status': 'error',
                'error': str(e),
                'tenant_id': tenant_id
            }

    def get_learning_report(
        self,
        tenant_id: int,
        days: int = 7
    ) -> Dict[str, Any]:
        """
        获取学习报告
        :param tenant_id: 租户ID
        :param days: 天数
        :return: 报告数据
        """
        try:
            engine = LearningEngine(tenant_id)
            return engine.get_report(days=days)

        except Exception as e:
            self.logger.error(f"Failed to get learning report: {e}", exc_info=True)
            return {
                'error': str(e),
                'tenant_id': tenant_id
            }

    def get_realtime_metrics(self, tenant_id: int) -> Dict[str, Any]:
        """
        获取实时指标
        :param tenant_id: 租户ID
        :return: 指标数据
        """
        try:
            today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

            # 今日样本
            today_samples = LearningSample.query.filter(
                LearningSample.tenant_id == tenant_id,
                LearningSample.created_at >= today_start
            ).count()

            # 今日平均评分
            from sqlalchemy import func
            avg_rating = db.session.query(func.avg(LearningSample.user_rating)).filter(
                LearningSample.tenant_id == tenant_id,
                LearningSample.created_at >= today_start,
                LearningSample.user_rating.isnot(None)
            ).scalar() or 0

            # 今日问题分布
            issues_today = db.session.query(
                LearningSample.issues,
                func.count(LearningSample.id)
            ).filter(
                LearningSample.tenant_id == tenant_id,
                LearningSample.created_at >= today_start
            ).group_by(LearningSample.issues).all()

            # 待处理样本
            pending = LearningSample.query.filter(
                LearningSample.tenant_id == tenant_id,
                LearningSample.status.in_(['pending', 'rework'])
            ).count()

            # 今日优化
            optimized_today = LearningSample.query.filter(
                LearningSample.tenant_id == tenant_id,
                LearningSample.status.in_(['optimized', 'applied']),
                LearningSample.optimized_at >= today_start
            ).count()

            return {
                'today_samples': today_samples,
                'avg_rating_today': round(avg_rating, 2),
                'pending_samples': pending,
                'optimized_today': optimized_today,
                'issues_today': [{'issues': i, 'count': c} for i, c in issues_today],
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            self.logger.error(f"Failed to get realtime metrics: {e}", exc_info=True)
            return {}

    def get_tenant_settings(self, tenant_id: int) -> Dict[str, Any]:
        """
        获取租户学习设置
        :param tenant_id: 租户ID
        :return: 设置字典
        """
        try:
            from models.tenant import Tenant
            tenant = db.session.get(Tenant, tenant_id)

            if not tenant:
                return {}

            # 从租户配置获取学习设置
            settings = tenant.settings or {}
            learning_settings = settings.get('learning', {})

            return {
                'auto_learn': learning_settings.get('auto_learn', True),
                'sample_threshold': learning_settings.get('sample_threshold', 100),
                'schedule': learning_settings.get('schedule', '0 2 * * *'),  # 每天凌晨2点
                'min_rating_for_optimization': learning_settings.get('min_rating_for_optimization', 4.0),
                'auto_apply': learning_settings.get('auto_apply', True),
                'enabled': learning_settings.get('enabled', True)
            }

        except Exception as e:
            self.logger.error(f"Failed to get tenant settings: {e}", exc_info=True)
            return {}

    def update_tenant_settings(
        self,
        tenant_id: int,
        settings: Dict[str, Any]
    ) -> bool:
        """
        更新租户学习设置
        :param tenant_id: 租户ID
        :param settings: 设置字典
        :return: 是否成功
        """
        try:
            from models.tenant import Tenant
            tenant = db.session.get(Tenant, tenant_id)

            if not tenant:
                return False

            if not tenant.settings:
                tenant.settings = {}

            if 'learning' not in tenant.settings:
                tenant.settings['learning'] = {}

            tenant.settings['learning'].update(settings)
            db.session.commit()

            self.logger.info(f"Updated learning settings for tenant {tenant_id}: {settings}")
            return True

        except Exception as e:
            self.logger.error(f"Failed to update tenant settings: {e}", exc_info=True)
            db.session.rollback()
            return False