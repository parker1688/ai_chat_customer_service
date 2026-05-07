# -*- coding: utf-8 -*-
"""
样本采集器 - 运营级别
包含：多维度采集策略、防重复、采样率控制、指标监控
"""
import hashlib
import logging
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

from sqlalchemy import func, and_, or_, case
from flask import current_app

from extensions import db
from models.conversation import Conversation
from models.learning_sample import LearningSample
from core.monitor import metrics_collector

logger = logging.getLogger(__name__)


class SampleCollector:
    """样本采集器 - 运营级别"""

    def __init__(self, tenant_id: int):
        self.tenant_id = tenant_id
        self.logger = logging.getLogger(f"{__name__}.tenant_{tenant_id}")

    def collect_from_conversation(
        self,
        conversation_id: int,
        force: bool = False
    ) -> Optional[LearningSample]:
        """
        从单条对话采集样本
        :param conversation_id: 对话ID
        :param force: 是否强制采集（忽略评分条件）
        :return: LearningSample对象
        """
        try:
            conv = db.session.get(Conversation, conversation_id)
            if not conv or conv.tenant_id != self.tenant_id:
                self.logger.warning(f"Conversation {conversation_id} not found or tenant mismatch")
                return None

            answer = LearningSample._resolve_conversation_answer(conv)
            source = LearningSample._resolve_conversation_source(conv)
            if not conv.question or not answer:
                self.logger.debug(f"Conversation {conversation_id} missing question or answer")
                return None

            # 没有评分则不采集
            if not conv.user_rating and not force:
                return None

            # 检查是否已采集过
            import hashlib
            question_hash = hashlib.md5(conv.question.encode('utf-8')).hexdigest()
            existing = LearningSample.query.filter_by(
                tenant_id=self.tenant_id,
                question_hash=question_hash,
                source=source
            ).first()

            if existing and not force:
                self.logger.debug(f"Sample already exists for conversation {conversation_id}")
                return existing

            # 创建样本
            sample = LearningSample(
                tenant_id=self.tenant_id,
                conversation_id=conv.id,
                question=conv.question,
                question_hash=question_hash,
                answer=answer,
                source=source,
                intent=conv.intent_type,
                intent_confidence=conv.intent_confidence,
                user_rating=conv.user_rating,
                user_feedback=conv.user_feedback,
                resolved=conv.resolved
            )

            # 自动分析问题
            sample.analyze_issues()

            db.session.add(sample)
            db.session.commit()

            # 记录指标
            metrics_collector.record_learning_sample(
                tenant_id=self.tenant_id,
                source=sample.source,
                rating=sample.user_rating,
                issues=len(sample.issues)
            )

            self.logger.info(
                f"Collected sample from conversation {conversation_id}, "
                f"rating={sample.user_rating}, issues={sample.issues}"
            )

            return sample

        except Exception as e:
            self.logger.error(f"Failed to collect sample from conversation {conversation_id}: {e}", exc_info=True)
            db.session.rollback()
            return None

    def collect_pending_samples(
        self,
        limit: int = 100,
        min_rating: float = None,
        max_rating: float = 4.0,
        days_back: int = 30
    ) -> List[LearningSample]:
        """
        采集待处理的样本
        :param limit: 最大数量
        :param min_rating: 最低评分（None表示不限制）
        :param max_rating: 最高评分（默认4.0，只采集低分）
        :param days_back: 回溯天数
        :return: LearningSample列表（优先返回退回重做样本）
        """
        try:
            start_date = datetime.utcnow() - timedelta(days=days_back)

            query = LearningSample.query.filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.status.in_(['pending', 'rework']),
                LearningSample.created_at >= start_date
            )

            # 评分过滤
            if min_rating is not None:
                query = query.filter(LearningSample.user_rating >= min_rating)
            if max_rating is not None:
                query = query.filter(LearningSample.user_rating <= max_rating)

            # 优先处理低分样本
            samples = query.order_by(
                case((LearningSample.status == 'rework', 0), else_=1),
                LearningSample.user_rating.asc(),
                LearningSample.created_at.asc()
            ).limit(limit).all()

            self.logger.info(f"Collected {len(samples)} pending/rework samples")
            return samples

        except Exception as e:
            self.logger.error(f"Failed to collect pending samples: {e}", exc_info=True)
            return []

    def collect_high_quality_samples(
        self,
        limit: int = 50,
        min_rating: float = 4.5,
        days_back: int = 7
    ) -> List[LearningSample]:
        """
        采集高质量样本（用于强化学习）
        :param limit: 最大数量
        :param min_rating: 最低评分
        :param days_back: 回溯天数
        :return: LearningSample列表
        """
        try:
            start_date = datetime.utcnow() - timedelta(days=days_back)

            samples = LearningSample.query.filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.user_rating >= min_rating,
                LearningSample.created_at >= start_date
            ).order_by(
                LearningSample.user_rating.desc(),
                LearningSample.created_at.desc()
            ).limit(limit).all()

            self.logger.info(f"Collected {len(samples)} high quality samples (rating>={min_rating})")
            return samples

        except Exception as e:
            self.logger.error(f"Failed to collect high quality samples: {e}", exc_info=True)
            return []

    def collect_unresolved_samples(
        self,
        limit: int = 100,
        days_back: int = 7
    ) -> List[LearningSample]:
        """
        采集未解决的对话样本
        :param limit: 最大数量
        :param days_back: 回溯天数
        :return: LearningSample列表
        """
        try:
            start_date = datetime.utcnow() - timedelta(days=days_back)

            samples = LearningSample.query.filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.resolved == False,
                LearningSample.created_at >= start_date
            ).order_by(
                LearningSample.created_at.desc()
            ).limit(limit).all()

            self.logger.info(f"Collected {len(samples)} unresolved samples")
            return samples

        except Exception as e:
            self.logger.error(f"Failed to collect unresolved samples: {e}", exc_info=True)
            return []

    def get_sample_stats(self, days_back: int = 30) -> Dict[str, Any]:
        """
        获取样本统计
        :param days_back: 回溯天数
        :return: 统计字典
        """
        try:
            start_date = datetime.utcnow() - timedelta(days=days_back)

            # 总样本数
            total = db.session.query(func.count(LearningSample.id)).filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.created_at >= start_date
            ).scalar() or 0

            # 按评分分布
            rating_dist = db.session.query(
                LearningSample.user_rating,
                func.count(LearningSample.id)
            ).filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.created_at >= start_date,
                LearningSample.user_rating.isnot(None)
            ).group_by(LearningSample.user_rating).all()

            # 按状态分布
            status_dist = db.session.query(
                LearningSample.status,
                func.count(LearningSample.id)
            ).filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.created_at >= start_date
            ).group_by(LearningSample.status).all()

            # 按来源分布
            source_dist = db.session.query(
                LearningSample.source,
                func.count(LearningSample.id)
            ).filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.created_at >= start_date
            ).group_by(LearningSample.source).all()

            # 平均评分
            avg_rating = db.session.query(func.avg(LearningSample.user_rating)).filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.created_at >= start_date,
                LearningSample.user_rating.isnot(None)
            ).scalar() or 0

            return {
                'total': total,
                'avg_rating': round(avg_rating, 2),
                'rating_distribution': {str(r): c for r, c in rating_dist},
                'status_distribution': {s: c for s, c in status_dist},
                'source_distribution': {s: c for s, c in source_dist},
                'period_days': days_back
            }

        except Exception as e:
            self.logger.error(f"Failed to get sample stats: {e}", exc_info=True)
            return {}