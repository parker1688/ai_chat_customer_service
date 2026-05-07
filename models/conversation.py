from datetime import datetime, timedelta
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    Boolean,
    DateTime,
    ForeignKey,
    Float,
    Index,
    JSON
)
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import BIGINT

from extensions import db


class Conversation(db.Model):
    """
    对话记录表
    """

    __tablename__ = "conversations"

    id = Column(BIGINT, primary_key=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    agent_id = Column(
        Integer,
        ForeignKey("agents.id"),
        index=True
    )

    user_id = Column(String(64), index=True)  # 对应 User.user_id

    session_id = Column(String(128), index=True)

    question = Column(Text)

    answer = Column(Text)

    intent_type = Column(String(64))

    intent_confidence = Column(Float)

    response_time = Column(Integer)  # ms

    user_rating = Column(Integer)

    user_feedback = Column(Text)

    resolved = Column(Boolean, default=True)

    need_human = Column(Boolean, default=False)

    created_at = Column(
        DateTime,
        default=datetime.utcnow,
        index=True
    )

    # 会话状态
    status = Column(String(20), default='active')  # active, offline, resolved, pending, closed
    
    # 会话信息
    user_info = Column(JSON)  # 用户信息（昵称、头像等）
    last_message = Column(Text)
    last_message_time = Column(DateTime)
    
    # 新增字段：最后活动时间（用户最后发送消息时间）
    last_user_activity = Column(DateTime)
    
    # 消息计数
    message_count = Column(Integer, default=0)

    # 关系
    tenant = relationship(
        "Tenant",
        backref="conversations"
    )

    agent = relationship(
        "Agent",
        backref="conversations"
    )
    
    # 消息关系
    messages = relationship(
        "Message",
        backref="conversation",
        lazy="dynamic",
        cascade="all, delete-orphan"
    )
    
    # 用户关系 - 使用复合外键
    user = relationship(
        "User",
        primaryjoin="and_(Conversation.tenant_id==User.tenant_id, Conversation.user_id==User.user_id)",
        foreign_keys="[Conversation.tenant_id, Conversation.user_id]",
        viewonly=True,
        uselist=False
    )
    
    # 添加 tokens 关系
    tokens = relationship(
        'UserToken',
        back_populates='conversation',
        lazy='dynamic',
        cascade='all, delete-orphan'
    )

    # 兼容属性：通过 property 提供 user_info 访问，避免与 JSON 字段冲突
    @property
    def user_info_obj(self):
        """获取关联的用户对象"""
        return self.user

    @property
    def response(self):
        """兼容旧学习链路读取 conversation.response。"""
        return self.answer

    def update_user_activity(self):
        """更新用户最后活动时间"""
        self.last_user_activity = datetime.utcnow()
        if self.status == 'offline':
            self.status = 'active'
        db.session.commit()

    def check_and_update_status(self):
        """检查并更新会话状态（用户2分钟无消息设为离线）"""
        if self.last_user_activity:
            time_diff = datetime.utcnow() - self.last_user_activity
            # 2分钟（120秒）没有用户消息，且状态为active，则设为offline
            if time_diff > timedelta(minutes=2) and self.status == 'active':
                self.status = 'offline'
                db.session.commit()
                return True
        return False

    @classmethod
    def sync_offline_by_expired_tokens(cls, tenant_id=None):
        """将无有效对话 token 的 active 会话批量置为 offline。"""
        from models.user_token import UserToken

        now = datetime.utcnow()
        valid_token_exists = db.session.query(UserToken.id).filter(
            UserToken.conversation_id == cls.id,
            UserToken.expires_at > now
        ).exists()

        query = cls.query.filter(cls.status == 'active')
        if tenant_id is not None:
            query = query.filter(cls.tenant_id == tenant_id)

        updated = query.filter(~valid_token_exists).update(
            {'status': 'offline'},
            synchronize_session=False
        )
        if updated:
            db.session.commit()
        return updated

    __table_args__ = (
        # 租户 + 时间
        Index("idx_conv_tenant_time", "tenant_id", "created_at"),
        # 用户会话
        Index("idx_conv_user_session", "user_id", "session_id"),
        # 意图统计
        Index("idx_conv_intent", "intent_type"),
        # 会话状态
        Index("idx_conv_status", "tenant_id", "status"),
        # 复合索引用于用户关联
        Index("idx_conv_user_tenant", "tenant_id", "user_id"),
    )

    # ---------------------------
    # 序列化
    # ---------------------------

    def to_dict(self):
        return {
            "id": self.id,
            "tenant_id": self.tenant_id,
            "agent_id": self.agent_id,
            "user_id": self.user_id,
            "session_id": self.session_id,
            "question": self.question,
            "answer": self.answer,
            "intent_type": self.intent_type,
            "intent_confidence": self.intent_confidence,
            "response_time": self.response_time,
            "user_rating": self.user_rating,
            "user_feedback": self.user_feedback,
            "resolved": self.resolved,
            "need_human": self.need_human,
            "status": self.status,
            "user_info": self.user_info,
            "last_message": self.last_message,
            "last_message_time": self.last_message_time.isoformat() if self.last_message_time else None,
            "last_user_activity": self.last_user_activity.isoformat() if self.last_user_activity else None,
            "message_count": self.message_count,
            "created_at": self.created_at.isoformat()
        }

    def to_detail_dict(self):
        """详情字典，包含消息列表"""
        result = self.to_dict()
        from models.message import Message
        result["messages"] = [msg.to_dict() for msg in self.messages.order_by(Message.created_at.asc()).all()]
        return result

    # ---------------------------
    # 批量插入
    # ---------------------------

    @classmethod
    def bulk_insert(cls, rows):
        db.session.bulk_insert_mappings(cls, rows)
        db.session.commit()

    # ---------------------------
    # 查询方法
    # ---------------------------

    @classmethod
    def get_user_history(cls, tenant_id, user_id, limit=20):
        return (
            cls.query
            .filter_by(
                tenant_id=tenant_id,
                user_id=user_id
            )
            .order_by(cls.created_at.desc())
            .limit(limit)
            .all()
        )

    @classmethod
    def get_session_history(cls, session_id):
        return (
            cls.query
            .filter_by(session_id=session_id)
            .order_by(cls.created_at.asc())
            .all()
        )

    @classmethod
    def stats_by_intent(cls, tenant_id):
        return (
            db.session.query(
                cls.intent_type,
                db.func.count(cls.id)
            )
            .filter_by(tenant_id=tenant_id)
            .group_by(cls.intent_type)
            .all()
        )

    @classmethod
    def avg_response_time(cls, tenant_id):
        return (
            db.session.query(
                db.func.avg(cls.response_time)
            )
            .filter_by(tenant_id=tenant_id)
            .scalar()
        )

    @classmethod
    def unresolved_rate(cls, tenant_id):
        total = (
            db.session.query(db.func.count(cls.id))
            .filter_by(tenant_id=tenant_id)
            .scalar()
        )
        unresolved = (
            db.session.query(db.func.count(cls.id))
            .filter_by(tenant_id=tenant_id, resolved=False)
            .scalar()
        )
        if not total:
            return 0
        return unresolved / total


class ApiCall(db.Model):
    """
    API调用统计
    """

    __tablename__ = "api_calls"

    id = Column(BIGINT, primary_key=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    api_name = Column(String(64), index=True)

    tokens_used = Column(Integer)

    cost = Column(Float)

    response_time = Column(Integer)

    status_code = Column(Integer)

    cached = Column(Boolean, default=False)

    created_at = Column(
        DateTime,
        default=datetime.utcnow,
        index=True
    )

    tenant = relationship(
        "Tenant",
        backref="api_calls"
    )

    __table_args__ = (
        Index("idx_api_tenant_time", "tenant_id", "created_at"),
        Index("idx_api_name", "api_name"),
    )

    # ---------------------------
    # 统计方法
    # ---------------------------

    @classmethod
    def usage_stats(cls, tenant_id):
        return (
            db.session.query(
                db.func.count(cls.id).label("calls"),
                db.func.sum(cls.tokens_used).label("tokens"),
                db.func.sum(cls.cost).label("cost")
            )
            .filter_by(tenant_id=tenant_id)
            .first()
        )

    @classmethod
    def avg_response_time(cls, tenant_id):
        return (
            db.session.query(
                db.func.avg(cls.response_time)
            )
            .filter_by(tenant_id=tenant_id)
            .scalar()
        )