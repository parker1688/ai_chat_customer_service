# -*- coding: utf-8 -*-
"""
学习任务模型
运营级别：记录每次学习任务的详细统计和结果
"""
from datetime import datetime
from extensions import db


class LearningTask(db.Model):
    """学习任务 - 记录每轮学习的执行情况"""
    __tablename__ = 'learning_tasks'

    id = db.Column(db.BigInteger, primary_key=True)
    tenant_id = db.Column(db.Integer, db.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False, index=True)

    # 任务标识
    task_id = db.Column(db.String(64), unique=True, index=True)  # Celery任务ID
    round = db.Column(db.Integer, nullable=False)  # 第几轮学习

    # 触发方式
    trigger_type = db.Column(db.String(20), default='auto')  # auto, manual, scheduled

    # 样本统计
    total_samples = db.Column(db.Integer, default=0)  # 总处理样本
    high_quality_samples = db.Column(db.Integer, default=0)  # 高质量样本(评分>=4)
    low_quality_samples = db.Column(db.Integer, default=0)  # 低质量样本(评分<3)
    optimized_count = db.Column(db.Integer, default=0)  # 优化数量
    applied_count = db.Column(db.Integer, default=0)  # 应用到知识库的数量

    # 问题分布统计
    issues_stats = db.Column(db.JSON, default=dict)  # {'too_short': 10, 'irrelevant': 5}

    # 场景统计
    scene_stats = db.Column(db.JSON, default=dict)  # {'recharge': {'count': 20, 'avg_rating': 3.5}}

    # 性能指标
    processing_time = db.Column(db.Float)  # 处理耗时(秒)
    avg_improvement = db.Column(db.Float)  # 平均提升分数

    # 任务状态
    status = db.Column(db.String(20), default='running', index=True)  # running, completed, failed
    error_message = db.Column(db.Text)

    # 结果数据
    result = db.Column(db.JSON, default=dict)  # 详细结果

    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    started_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)

    # 关系
    tenant = db.relationship('Tenant', backref=db.backref('learning_tasks', lazy='dynamic'))

    __table_args__ = (
        db.Index('idx_task_tenant_round', 'tenant_id', 'round'),
        db.Index('idx_task_tenant_status', 'tenant_id', 'status'),
        db.UniqueConstraint('tenant_id', 'round', name='uq_task_tenant_round'),
    )

    @classmethod
    def create_task(cls, tenant_id, trigger_type='auto', task_id=None):
        """
        创建新的学习任务
        :param tenant_id: 租户ID
        :param trigger_type: 触发类型
        :param task_id: Celery任务ID
        :return: LearningTask对象
        """
        if task_id:
            existing = cls.query.filter_by(task_id=task_id).first()
            if existing:
                if existing.tenant_id != tenant_id:
                    raise ValueError("task_id tenant mismatch")

                if existing.status == 'failed':
                    existing.status = 'running'
                    existing.error_message = None
                    existing.started_at = datetime.utcnow()
                    existing.completed_at = None
                    db.session.commit()

                return existing

        # 获取下一轮编号
        last_task = cls.query.filter_by(tenant_id=tenant_id).order_by(cls.round.desc()).first()
        next_round = (last_task.round + 1) if last_task else 1

        task = cls(
            tenant_id=tenant_id,
            task_id=task_id,
            round=next_round,
            trigger_type=trigger_type,
            status='running',
            started_at=datetime.utcnow()
        )
        db.session.add(task)
        db.session.commit()
        return task

    def update_stats(self, samples, optimizations, processing_time):
        """
        更新统计信息
        :param samples: 样本列表
        :param optimizations: 优化结果列表
        :param processing_time: 处理耗时
        """
        self.total_samples = len(samples)
        self.processing_time = processing_time

        # 样本质量统计
        self.high_quality_samples = sum(1 for s in samples if s.user_rating and s.user_rating >= 4)
        self.low_quality_samples = sum(1 for s in samples if s.user_rating and s.user_rating < 3)

        # 优化统计
        self.optimized_count = len(optimizations)
        if optimizations:
            self.avg_improvement = sum(o.get('improvement', 0) for o in optimizations) / len(optimizations)

        # 问题分布
        issues_stats = {}
        for sample in samples:
            for issue in (sample.issues or []):
                issues_stats[issue] = issues_stats.get(issue, 0) + 1
        self.issues_stats = issues_stats

        # 场景统计
        scene_stats = {}
        for sample in samples:
            intent = sample.intent or 'unknown'
            if intent not in scene_stats:
                scene_stats[intent] = {
                    'count': 0,
                    'total_rating': 0,
                    'avg_rating': 0
                }
            scene_stats[intent]['count'] += 1
            if sample.user_rating:
                scene_stats[intent]['total_rating'] += sample.user_rating
                scene_stats[intent]['avg_rating'] = (
                    scene_stats[intent]['total_rating'] / scene_stats[intent]['count']
                )

            # 问题统计
            if 'issues' not in scene_stats[intent]:
                scene_stats[intent]['issues'] = {}
            for issue in (sample.issues or []):
                scene_stats[intent]['issues'][issue] = scene_stats[intent]['issues'].get(issue, 0) + 1

        self.scene_stats = scene_stats

    def complete(self, result=None):
        """
        完成任务
        :param result: 结果数据
        """
        self.status = 'completed'
        self.completed_at = datetime.utcnow()
        if result:
            self.result = result
        db.session.commit()

    def fail(self, error_message):
        """
        任务失败
        :param error_message: 错误信息
        """
        self.status = 'failed'
        self.error_message = error_message[:500]  # 截断长错误
        self.completed_at = datetime.utcnow()
        db.session.commit()

    def to_report(self):
        """生成报告数据"""
        result = self.result if isinstance(self.result, dict) else {}
        return {
            'task_id': self.id,
            'round': self.round,
            'trigger_type': self.trigger_type,
            'status': self.status,
            'total_samples': self.total_samples,
            'optimized_count': self.optimized_count,
            'applied_count': self.applied_count,
            'avg_improvement': round(self.avg_improvement * 100, 2) if self.avg_improvement else 0,
            'processing_time': round(self.processing_time, 2) if self.processing_time else 0,
            'issues_stats': self.issues_stats,
            'scene_stats': self.scene_stats,
            'guardrail_summary': result.get('guardrail_summary') or {},
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None
        }