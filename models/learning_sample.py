# -*- coding: utf-8 -*-
"""
学习样本模型
运营级别：包含完整的状态管理、索引优化、数据版本控制
"""
from datetime import datetime
import threading
import time
from sqlalchemy import Index, event
from extensions import db


class LearningSample(db.Model):
    """学习样本 - 记录需要学习和已优化的对话样本"""
    __tablename__ = 'learning_samples'

    _id_lock = threading.Lock()
    _last_generated_id = 0

    id = db.Column(db.BigInteger, primary_key=True)
    tenant_id = db.Column(db.Integer, db.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False, index=True)
    conversation_id = db.Column(db.BigInteger, db.ForeignKey('conversations.id', ondelete='SET NULL'), index=True)

    # 原始内容
    question = db.Column(db.Text, nullable=False)
    question_hash = db.Column(db.String(64), index=True)  # 用于去重
    answer = db.Column(db.Text, nullable=False)
    source = db.Column(db.String(20), nullable=False, default='ai')  # ai, human, knowledge, system

    # 上下文信息
    intent = db.Column(db.String(50), index=True)
    intent_confidence = db.Column(db.Float, default=0.0)
    scene = db.Column(db.String(50))  # recharge, withdraw, activity, game_rule
    user_level = db.Column(db.String(20))  # vip, normal, risk

    # 用户反馈（核心学习依据）
    user_rating = db.Column(db.Float)  # 1-5分
    user_feedback = db.Column(db.Text)
    resolved = db.Column(db.Boolean, default=False)

    # 分析结果（自动识别的问题类型）
    issues = db.Column(db.JSON, default=list)  # ['too_short', 'too_many_negatives', 'irrelevant', 'missing_info', 'wrong_info']

    # 优化信息
    optimized_answer = db.Column(db.Text)
    improvement_score = db.Column(db.Float)  # 预估提升分数 0-1
    status = db.Column(db.String(20), default='pending', index=True)  # pending, rework, optimized, rejected, applied

    # 版本控制
    version = db.Column(db.Integer, default=1)
    previous_version_id = db.Column(db.BigInteger)

    # 审核信息
    reviewed_by = db.Column(db.Integer, db.ForeignKey('admins.id'))
    reviewed_at = db.Column(db.DateTime)
    review_comment = db.Column(db.Text)

    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    optimized_at = db.Column(db.DateTime)

    # 元数据
    extra_data = db.Column(db.JSON, default=dict)

    # 关系
    tenant = db.relationship('Tenant', backref=db.backref('learning_samples', lazy='dynamic'))
    conversation = db.relationship('Conversation', backref=db.backref('learning_samples', lazy='dynamic'))
    reviewer = db.relationship('Admin', foreign_keys=[reviewed_by])

    __table_args__ = (
        # 复合索引优化查询性能
        Index('idx_learning_tenant_status_rating', 'tenant_id', 'status', 'user_rating'),
        Index('idx_learning_tenant_intent', 'tenant_id', 'intent'),
        Index('idx_learning_tenant_created', 'tenant_id', 'created_at'),
        Index('idx_learning_question_hash', 'question_hash'),
        # 确保每个租户的样本不重复（基于问题和来源）
        db.UniqueConstraint('tenant_id', 'question_hash', 'source', name='uq_learning_tenant_question_source'),
    )

    def __init__(self, **kwargs):
        """初始化时自动生成问题哈希"""
        if 'id' not in kwargs or kwargs.get('id') is None:
            kwargs['id'] = self._generate_sample_id()
        if 'question' in kwargs and 'question_hash' not in kwargs:
            import hashlib
            kwargs['question_hash'] = hashlib.md5(kwargs['question'].encode('utf-8')).hexdigest()
        super().__init__(**kwargs)

    @classmethod
    def _generate_sample_id(cls) -> int:
        """生成兼容多数据库的样本ID。"""
        with cls._id_lock:
            candidate = time.time_ns()
            if candidate <= cls._last_generated_id:
                candidate = cls._last_generated_id + 1
            cls._last_generated_id = candidate
            return candidate

    @staticmethod
    def _tokenize_text(text):
        """分词工具：优先使用 jieba，缺失时退化为简单切词。"""
        if not text:
            return []

        try:
            import importlib
            jieba = importlib.import_module('jieba')
            return [tok.strip() for tok in jieba.cut(text) if tok and tok.strip()]
        except Exception:
            # 兜底：按常见中英文分隔符拆分，避免依赖缺失导致学习流程中断。
            import re
            return [tok for tok in re.split(r"[\s,，。！？；;:：、/\\()（）\[\]{}<>\-]+", text) if tok]

    @staticmethod
    def _resolve_conversation_answer(conversation):
        answer = getattr(conversation, 'answer', None)
        if answer:
            return answer
        return getattr(conversation, 'response', None)

    @staticmethod
    def _resolve_conversation_source(conversation):
        return getattr(conversation, 'source', None) or 'ai'

    @staticmethod
    def _extract_keywords(text, limit=10):
        if not text:
            return ''

        tokens = []
        for token in LearningSample._tokenize_text(text):
            token = token.strip()
            if not token or token in tokens:
                continue
            tokens.append(token)
            if len(tokens) >= limit:
                break

        return ','.join(tokens)

    @classmethod
    def create_from_conversation(cls, conversation, user_rating=None):
        """
        从对话创建学习样本
        :param conversation: Conversation对象
        :param user_rating: 可选，如果未提供则使用conversation.user_rating
        :return: LearningSample对象
        """
        rating = user_rating or conversation.user_rating
        if not rating:
            return None

        answer = cls._resolve_conversation_answer(conversation)
        if not conversation.question or not answer:
            return None

        # 检查是否已存在
        import hashlib
        question_hash = hashlib.md5(conversation.question.encode('utf-8')).hexdigest()
        existing = cls.query.filter_by(
            tenant_id=conversation.tenant_id,
            question_hash=question_hash,
            source=cls._resolve_conversation_source(conversation)
        ).first()

        if existing:
            return existing

        sample = cls(
            tenant_id=conversation.tenant_id,
            conversation_id=conversation.id,
            question=conversation.question,
            question_hash=question_hash,
            answer=answer,
            source=cls._resolve_conversation_source(conversation),
            intent=conversation.intent_type,
            intent_confidence=conversation.intent_confidence,
            user_rating=rating,
            user_feedback=conversation.user_feedback,
            resolved=conversation.resolved
        )

        # 自动分析问题
        sample.analyze_issues()

        db.session.add(sample)
        db.session.commit()

        return sample

    def analyze_issues(self):
        """
        自动分析问题类型
        运营级别：多维度问题检测
        """
        issues = []
        answer = self.answer or ''
        question = self.question or ''

        # 1. 回答过短检测
        if len(answer) < 30:
            issues.append('too_short')
        elif len(answer) < 50 and self.user_rating and self.user_rating < 4:
            issues.append('too_short')

        # 2. 否定词过多检测
        negative_words = ['不', '没', '无法', '不能', '不行', '拒绝', '抱歉', '对不起', '无法提供']
        negative_count = sum(1 for w in negative_words if w in answer)
        if negative_count > 3:
            issues.append('too_many_negatives')
        elif negative_count > 2 and self.user_rating and self.user_rating < 4:
            issues.append('too_many_negatives')

        # 3. 答非所问检测（关键词重叠度）
        q_words = set(self._tokenize_text(question))
        a_words = set(self._tokenize_text(answer))
        if q_words and a_words:
            overlap = len(q_words & a_words) / len(q_words)
            if overlap < 0.15:
                issues.append('irrelevant')
            elif overlap < 0.25 and self.user_rating and self.user_rating < 4:
                issues.append('irrelevant')

        # 4. 信息缺失检测（基于意图）
        required_keywords = {
            'recharge': ['渠道', '方式', '多久', '限额'],
            'withdraw': ['时间', '手续费', '限额', '审核'],
            'activity': ['规则', '奖励', '时间', '参与'],
            'game_rule': ['玩法', '规则', '技巧', '说明'],
            'account': ['安全', '密码', '绑定', '验证']
        }

        if self.intent in required_keywords:
            missing = [k for k in required_keywords[self.intent] if k not in answer]
            if missing and len(missing) >= 2:
                issues.append('missing_info')

        # 5. 信息错误检测（简单规则）
        error_patterns = {
            'recharge': ['不支持', '无法充值', '错误'],
            'withdraw': ['无法提现', '失败', '错误']
        }
        if self.intent in error_patterns:
            if any(p in answer for p in error_patterns[self.intent]):
                issues.append('wrong_info')

        self.issues = list(set(issues))  # 去重
        return self.issues

    def mark_optimized(self, optimized_answer, improvement_score):
        """
        标记为已优化
        :param optimized_answer: 优化后的回答
        :param improvement_score: 预估提升分数 0-1
        """
        self.optimized_answer = optimized_answer
        self.improvement_score = improvement_score
        self.status = 'optimized'
        self.optimized_at = datetime.utcnow()
        db.session.commit()

    def apply_to_knowledge_base(self, created_by=None):
        """
        应用到知识库
        :param created_by: 创建人ID
        :return: KnowledgeBase对象
        """
        if self.status != 'optimized' or not self.optimized_answer:
            return None

        from models.knowledge_base import KnowledgeBase

        keywords = self._extract_keywords(self.question)

        # 检查是否已存在
        existing = KnowledgeBase.query.filter_by(
            tenant_id=self.tenant_id,
            content=self.question
        ).first()

        if existing:
            # 更新现有知识
            existing.title = self.question
            existing.content = self.question
            existing.response = self.optimized_answer
            existing.keywords = keywords
            existing.updated_at = datetime.utcnow()
            kb = existing
        else:
            # 创建新知识
            kb = KnowledgeBase(
                tenant_id=self.tenant_id,
                category=self.intent or 'general',
                keywords=keywords,
                title=self.question,
                content=self.question,
                response=self.optimized_answer,
                created_by=created_by,
                is_active=True
            )
            db.session.add(kb)

        self.status = 'applied'
        self.version += 1
        db.session.commit()

        return kb

    def to_dict(self):
        """转换为字典（运营监控用）"""
        return {
            'id': str(self.id),
            'tenant_id': self.tenant_id,
            'conversation_id': str(self.conversation_id) if self.conversation_id else None,
            'question': self.question[:200],  # 截断长文本
            'answer': self.answer[:200],
            'source': self.source,
            'intent': self.intent,
            'intent_confidence': self.intent_confidence,
            'user_rating': self.user_rating,
            'user_feedback': self.user_feedback,
            'resolved': self.resolved,
            'issues': self.issues,
            'optimized_answer': self.optimized_answer[:200] if self.optimized_answer else None,
            'improvement_score': self.improvement_score,
            'status': self.status,
            'version': self.version,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'optimized_at': self.optimized_at.isoformat() if self.optimized_at else None,
            'reviewed_at': self.reviewed_at.isoformat() if self.reviewed_at else None,
            'review_comment': self.review_comment,
            'reviewer': self.reviewer.username if self.reviewer else None,
            'extra_data': self.extra_data or {}
        }


# 监听模型事件，自动更新时间戳
@event.listens_for(LearningSample, 'before_update')
def receive_before_update(mapper, connection, target):
    target.updated_at = datetime.utcnow()