"""
用户Token模型
用于管理每个对话的访问令牌
"""
from datetime import datetime, timedelta
import secrets
from extensions import db


class UserToken(db.Model):
    """
    用户对话Token表
    每个对话生成一个独立的token，用于认证用户身份
    """
    __tablename__ = 'user_tokens'

    id = db.Column(db.Integer, primary_key=True)
    
    # 关联用户
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    
    # 关联会话
    conversation_id = db.Column(db.Integer, db.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False, index=True)
    
    # Token信息
    token = db.Column(db.String(64), unique=True, nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    
    # 使用统计
    used_count = db.Column(db.Integer, default=0)
    last_used_at = db.Column(db.DateTime)
    last_ip = db.Column(db.String(50))
    
    # 创建时间
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    welcomed_at = db.Column(db.DateTime)
    
    # 关系 - 使用 back_populates 而不是 backref
    user = db.relationship('User', back_populates='tokens')
    conversation = db.relationship('Conversation', back_populates='tokens')
    
    __table_args__ = (
        db.Index('idx_user_token_user', 'user_id', 'conversation_id'),
        db.Index('idx_user_token_expires', 'expires_at'),
    )

    # 会话时效策略：仅滑动过期（用户持续活跃则持续续期）
    SLIDING_EXPIRE_MINUTES = 5

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.token = self.generate_token()
        # 5 分钟活跃窗口过期，每次使用将顺延
        self.expires_at = datetime.utcnow() + timedelta(minutes=self.SLIDING_EXPIRE_MINUTES)

    @staticmethod
    def generate_token():
        """生成随机token"""
        return secrets.token_urlsafe(48)

    def is_valid(self):
        """检查token是否有效（仅滑动过期）"""
        now = datetime.utcnow()
        return bool(self.expires_at and self.expires_at > now)

    def use(self, ip=None):
        """使用token（记录使用情况并顺延 5 分钟活跃窗口）"""
        self.used_count += 1
        self.last_used_at = datetime.utcnow()
        self.last_ip = ip
        # 每次使用顺延 5 分钟
        self.expires_at = datetime.utcnow() + timedelta(minutes=self.SLIDING_EXPIRE_MINUTES)
        db.session.commit()

    def should_send_welcome(self):
        """当前 token 是否应发送欢迎语（每个 token 只发一次）"""
        return self.welcomed_at is None

    def mark_welcome_sent(self):
        """标记欢迎语已发送"""
        self.welcomed_at = datetime.utcnow()
        db.session.commit()

    def expire_now(self):
        """立即使 token 失效"""
        self.expires_at = datetime.utcnow()
        db.session.commit()

    def refresh(self, days=30):
        """刷新token有效期"""
        self.expires_at = datetime.utcnow() + timedelta(days=days)
        db.session.commit()

    def to_dict(self):
        """转换为字典"""
        return {
            'id': self.id,
            'user_id': self.user_id,
            'conversation_id': self.conversation_id,
            'token': self.token,
            'expires_at': self.expires_at.isoformat() if self.expires_at else None,
            'used_count': self.used_count,
            'last_used_at': self.last_used_at.isoformat() if self.last_used_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'welcomed_at': self.welcomed_at.isoformat() if self.welcomed_at else None
        }