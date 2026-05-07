# -*- coding: utf-8 -*-
"""
学习引擎 - 运营级别
包含：完整学习流程、任务管理、并发控制、性能监控
"""
import time
import logging
from datetime import datetime
from typing import Optional, Dict, Any

from flask import current_app

from extensions import db
from models.learning_task import LearningTask
from models.learning_sample import LearningSample
from core.learner.collector import SampleCollector
from core.learner.analyzer import SampleAnalyzer
from core.learner.optimizer import ResponseOptimizer
from core.monitor import metrics_collector
from utils.lock import RedisLock

logger = logging.getLogger(__name__)


class LearningEngine:
    """学习引擎 - 运营级别"""

    def __init__(self, tenant_id: int):
        self.tenant_id = tenant_id
        self.logger = logging.getLogger(f"{__name__}.tenant_{tenant_id}")

        # 初始化组件
        self.collector = SampleCollector(tenant_id)
        self.analyzer = SampleAnalyzer(tenant_id)
        self.optimizer = ResponseOptimizer(tenant_id)

    def run_learning(
        self,
        trigger_type: str = 'auto',
        force: bool = False,
        task_id: Optional[str] = None
    ) -> LearningTask:
        """
        执行一轮学习
        :param trigger_type: 触发类型 (auto, manual, scheduled)
        :param force: 是否强制学习
        :param task_id: Celery任务ID
        :return: LearningTask对象
        """
        lock_key = f"learn:tenant:{self.tenant_id}"
        start_time = time.time()
        self.logger.info(f"Starting learning round, trigger={trigger_type}, force={force}")
        with RedisLock(lock_key, timeout=3600, blocking=False) as lock:
            if not lock:
                self.logger.warning(f"Learning already running for tenant {self.tenant_id}")
                raise Exception(f"学习任务正在执行中，请稍后重试")

            # 创建学习任务
            task = LearningTask.create_task(
                tenant_id=self.tenant_id,
                trigger_type=trigger_type,
                task_id=task_id
            )

            try:
                # 1. 采集样本
                samples = self.collector.collect_pending_samples(limit=200)

                if not samples and not force:
                    self.logger.info("No samples to learn")
                    task.complete({'message': 'no_samples'})
                    return task

                self.logger.info(f"Collected {len(samples)} samples")

                # 2. 分析样本
                analysis = self.analyzer.analyze_samples(samples)

                # 3. 优化样本
                optimizations = self.optimizer.batch_optimize(
                    samples,
                    min_improvement=0.1,
                    auto_apply=True  # 高质量优化自动应用
                )
                guardrail_summary = self.optimizer.last_batch_summary or {}

                # 4. 更新任务统计
                processing_time = time.time() - start_time
                task.update_stats(samples, optimizations, processing_time)

                # 5. 记录应用数量
                task.applied_count = LearningSample.query.filter_by(
                    tenant_id=self.tenant_id,
                    status='applied'
                ).count()

                # 6. 完成学习
                result = {
                    'analysis': analysis,
                    'optimizations': optimizations,
                    'guardrail_summary': guardrail_summary,
                    'processing_time': processing_time
                }
                task.complete(result)

                # 记录指标
                metrics_collector.record_learning_round(
                    tenant_id=self.tenant_id,
                    round=task.round,
                    samples=len(samples),
                    optimized=len(optimizations),
                    applied=task.applied_count,
                    processing_time=processing_time
                )

                self.logger.info(
                    f"Learning round {task.round} completed: "
                    f"samples={len(samples)}, optimized={len(optimizations)}, "
                    f"time={processing_time:.2f}s"
                )

                return task

            except Exception as e:
                self.logger.error(f"Learning round failed: {e}", exc_info=True)
                task.fail(str(e))
                raise

    def get_status(self) -> Dict[str, Any]:
        """获取学习状态"""
        try:
            # 最新任务
            last_task = LearningTask.query.filter_by(
                tenant_id=self.tenant_id
            ).order_by(
                LearningTask.created_at.desc()
            ).first()

            # 待处理样本数
            pending_count = LearningSample.query.filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.status.in_(['pending', 'rework'])
            ).count()

            # 今日样本数
            today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
            today_samples = LearningSample.query.filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.created_at >= today_start
            ).count()

            # 平均评分
            from sqlalchemy import func
            avg_rating = db.session.query(func.avg(LearningSample.user_rating)).filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.user_rating.isnot(None)
            ).scalar() or 0

            # 问题分布
            issues = db.session.query(
                LearningSample.issues,
                func.count(LearningSample.id)
            ).filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.status.in_(['pending', 'rework'])
            ).group_by(LearningSample.issues).all()

            return {
                'status': last_task.status if last_task else 'idle',
                'last_learning': last_task.to_report() if last_task else None,
                'pending_samples': pending_count,
                'today_samples': today_samples,
                'avg_rating': round(avg_rating, 2),
                'issues_breakdown': [{'issues': i, 'count': c} for i, c in issues],
                'tenant_id': self.tenant_id,
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            self.logger.error(f"Failed to get learning status: {e}", exc_info=True)
            return {
                'status': 'error',
                'error': str(e),
                'tenant_id': self.tenant_id
            }

    def get_report(self, days: int = 7) -> Dict[str, Any]:
        """
        获取学习报告
        :param days: 天数
        :return: 报告数据
        """
        try:
            # 使用分析器生成报告
            report = self.analyzer.generate_report(days=days, include_trends=True)

            # 补充任务信息
            tasks = LearningTask.query.filter(
                LearningTask.tenant_id == self.tenant_id,
                LearningTask.status == 'completed'
            ).order_by(
                LearningTask.round.desc()
            ).limit(10).all()

            report['recent_tasks'] = [t.to_report() for t in tasks]

            return report

        except Exception as e:
            self.logger.error(f"Failed to get learning report: {e}", exc_info=True)
            return {}