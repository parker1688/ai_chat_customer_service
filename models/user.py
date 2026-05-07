"""
用户模型
记录所有租户下的终端用户信息，支持用户画像和扩展信息
"""
from datetime import datetime, timedelta
import secrets
from extensions import db


class User(db.Model):
    """
    用户表 - 记录所有租户下的终端用户
    支持可扩展的JSON字段，用于存储用户画像、标签等信息
    """
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    
    # 用户标识
    user_id = db.Column(db.String(100), unique=True, nullable=False, index=True)  # 格式：原始ID@租户ID
    original_user_id = db.Column(db.String(64), nullable=False)  # 租户传来的原始用户ID
    tenant_id = db.Column(db.Integer, db.ForeignKey('tenants.id'), nullable=False, index=True)
    
    # ========== 新增认证字段 ==========
    api_key = db.Column(db.String(64), unique=True, index=True)  # 用户API密钥
    api_key_expires_at = db.Column(db.DateTime)  # API密钥过期时间
    # ==================================
    
    # 用户基本信息
    nickname = db.Column(db.String(100))
    avatar = db.Column(db.Text)
    email = db.Column(db.String(100))
    phone = db.Column(db.String(20))
    
    # 扩展信息（JSON格式，用于存储租户自定义的用户信息）
    extra_info = db.Column(db.JSON, default={})
    
    # 用户标签（用于分组、筛选、画像分析）
    tags = db.Column(db.JSON, default=[])
    
    # 用户画像数据（用于AI推荐）
    profile = db.Column(db.JSON, default={})
    
    # 用户等级/状态
    user_level = db.Column(db.String(50), default='normal')  # normal, vip, vvip, blocked
    
    # 统计信息
    total_conversations = db.Column(db.Integer, default=0)  # 总会话次数
    total_messages = db.Column(db.Integer, default=0)  # 总消息数
    avg_response_time = db.Column(db.Float, default=0)  # 平均响应时间（用户等待时间）
    
    # 消费相关（用于画像）
    total_recharge = db.Column(db.Numeric(10, 2), default=0)  # 总充值金额
    total_withdraw = db.Column(db.Numeric(10, 2), default=0)  # 总提现金额
    last_recharge_time = db.Column(db.DateTime)  # 最后充值时间
    last_withdraw_time = db.Column(db.DateTime)  # 最后提现时间
    
    # 游戏相关（可扩展）
    game_id = db.Column(db.String(100))  # 游戏ID
    game_level = db.Column(db.Integer)  # 游戏等级
    game_server = db.Column(db.String(50))  # 游戏服务器
    
    # 时间信息
    first_seen = db.Column(db.DateTime, default=datetime.utcnow)  # 首次访问时间
    last_seen = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)  # 最后访问时间
    last_message_time = db.Column(db.DateTime)  # 最后发言时间
    
    # 状态
    is_online = db.Column(db.Boolean, default=False)
    status = db.Column(db.String(20), default='active')  # active, blocked, deleted
    
    # 关系
    tenant = db.relationship('Tenant', backref=db.backref('users', lazy='dynamic'))
    
    # 会话关系
    conversations = db.relationship(
        'Conversation',
        primaryjoin="and_(User.tenant_id==Conversation.tenant_id, User.user_id==Conversation.user_id)",
        foreign_keys="[Conversation.tenant_id, Conversation.user_id]",
        lazy='dynamic',
        viewonly=True
    )
    
    # Token关系 - 使用 back_populates 而不是 backref
    tokens = db.relationship(
        'UserToken',
        back_populates='user',  # 关键修改：使用 back_populates
        lazy='dynamic',
        cascade='all, delete-orphan'
    )
    
    __table_args__ = (
        db.Index('idx_user_tenant', 'tenant_id', 'user_id'),
        db.Index('idx_user_original', 'tenant_id', 'original_user_id'),
        db.Index('idx_user_status', 'tenant_id', 'status'),
        db.Index('idx_user_level', 'tenant_id', 'user_level'),
        db.Index('idx_user_tags', 'tenant_id'),
        db.Index('idx_user_api_key', 'api_key'),
    )

    def generate_api_key(self, expires_in=24):
        """生成新的API KEY"""
        self.api_key = secrets.token_urlsafe(32)
        self.api_key_expires_at = datetime.utcnow() + timedelta(hours=expires_in)
        return self.api_key

    def verify_api_key(self, api_key):
        """验证API KEY"""
        if self.api_key != api_key:
            return False
        if self.api_key_expires_at and self.api_key_expires_at < datetime.utcnow():
            return False
        return True

    def can_extend_api_key(self):
        """检查是否可以自动续期"""
        if not self.api_key_expires_at:
            return True
        
        max_expiry = datetime.utcnow() + timedelta(days=7)
        if self.api_key_expires_at > max_expiry:
            return False
        
        if self.last_seen and (datetime.utcnow() - self.last_seen) < timedelta(hours=1):
            return True
        
        return False

    def extend_api_key(self, hours=24):
        """延长API KEY有效期"""
        if self.api_key_expires_at:
            new_expiry = self.api_key_expires_at + timedelta(hours=hours)
            max_expiry = datetime.utcnow() + timedelta(days=7)
            self.api_key_expires_at = min(new_expiry, max_expiry)
        else:
            self.generate_api_key(hours)
        return self.api_key_expires_at

    def to_dict(self):
        """转换为字典 - 修复版：安全处理租户名称"""
        # 安全地获取租户名称
        tenant_name = None
        if self.tenant:
            tenant_name = self.tenant.platform_name
        elif self.tenant_id:
            # 如果租户对象不存在，尝试从数据库查询
            try:
                from models.tenant import Tenant
                tenant = db.session.get(Tenant, self.tenant_id)
                tenant_name = tenant.platform_name if tenant else f"租户{self.tenant_id}"
            except:
                # 如果查询失败，返回一个默认值
                tenant_name = f"租户{self.tenant_id}"
        
        return {
            'id': self.id,
            'user_id': self.user_id,
            'original_user_id': self.original_user_id,
            'tenant_id': self.tenant_id,
            'tenant_name': tenant_name,  # 使用安全获取的租户名称
            'nickname': self.nickname,
            'avatar': self.avatar,
            'email': self.email,
            'phone': self.phone,
            'extra_info': self.extra_info,
            'tags': self.tags,
            'profile': self.profile,
            'user_level': self.user_level,
            'total_conversations': self.total_conversations,
            'total_messages': self.total_messages,
            'avg_response_time': self.avg_response_time,
            'total_recharge': float(self.total_recharge) if self.total_recharge else 0,
            'total_withdraw': float(self.total_withdraw) if self.total_withdraw else 0,
            'last_recharge_time': self.last_recharge_time.isoformat() if self.last_recharge_time else None,
            'last_withdraw_time': self.last_withdraw_time.isoformat() if self.last_withdraw_time else None,
            'game_id': self.game_id,
            'game_level': self.game_level,
            'game_server': self.game_server,
            'first_seen': self.first_seen.isoformat() if self.first_seen else None,
            'last_seen': self.last_seen.isoformat() if self.last_seen else None,
            'last_message_time': self.last_message_time.isoformat() if self.last_message_time else None,
            'is_online': self.is_online,
            'status': self.status,
            'api_key': self.api_key,
            'api_key_expires_at': self.api_key_expires_at.isoformat() if self.api_key_expires_at else None
        }

    def to_profile_dict(self):
        """转换为用户画像字典 - 修复版"""
        return {
            'id': self.id,
            'user_id': self.user_id,
            'original_user_id': self.original_user_id,
            'tenant_id': self.tenant_id,
            'nickname': self.nickname,
            'avatar': self.avatar,
            'email': self.email,
            'phone': self.phone,
            'tags': self.tags,
            'profile': self.profile,
            'user_level': self.user_level,
            'total_conversations': self.total_conversations,
            'total_messages': self.total_messages,
            'total_recharge': float(self.total_recharge) if self.total_recharge else 0,
            'total_withdraw': float(self.total_withdraw) if self.total_withdraw else 0,
            'game_level': self.game_level,
            'avg_response_time': self.avg_response_time,
            'last_active': self.last_seen.isoformat() if self.last_seen else None,
            'created_at': self.first_seen.isoformat() if self.first_seen else None,
            'status': self.status
        }

    @classmethod
    def get_or_create(cls, tenant_id, original_user_id, user_info=None):
        """获取或创建用户"""
        user_id = f"{original_user_id}@{tenant_id}"
        
        user = cls.query.filter_by(
            tenant_id=tenant_id,
            user_id=user_id
        ).first()
        
        if not user:
            nickname = user_info.get('nickname') if user_info else original_user_id
            avatar = user_info.get('avatar') if user_info else None
            if not avatar:
                from models.user_avatar_preset import UserAvatarPreset
                gender = user_info.get('gender') if user_info else None
                avatar = UserAvatarPreset.random_avatar(gender)
                if not avatar:
                    from constants.user_avatars import get_random_user_avatar
                    avatar = get_random_user_avatar()
            extra_info = {k: v for k, v in user_info.items() if k not in ['nickname', 'avatar']} if user_info else {}
            
            user = cls(
                tenant_id=tenant_id,
                user_id=user_id,
                original_user_id=original_user_id,
                nickname=nickname,
                avatar=avatar,
                extra_info=extra_info,
                first_seen=datetime.utcnow()
            )
            db.session.add(user)
            db.session.flush()
            user.generate_api_key()
        
        user.last_seen = datetime.utcnow()
        user.is_online = True
        
        return user

    def update_activity(self):
        """更新用户活动时间"""
        self.last_seen = datetime.utcnow()
        db.session.commit()

    def increment_stats(self, message_count=1, response_time=None):
        """增加统计计数"""
        self.total_messages += message_count
        self.last_message_time = datetime.utcnow()
        
        if response_time:
            if self.avg_response_time:
                self.avg_response_time = (self.avg_response_time * (self.total_messages - 1) + response_time) / self.total_messages
            else:
                self.avg_response_time = response_time
        
        db.session.commit()

    def add_tag(self, tag):
        """添加用户标签"""
        if not self.tags:
            self.tags = []
        if tag not in self.tags:
            self.tags.append(tag)
            db.session.commit()

    def remove_tag(self, tag):
        """移除用户标签"""
        if self.tags and tag in self.tags:
            self.tags.remove(tag)
            db.session.commit()

    def set_level(self, level):
        """设置用户等级"""
        self.user_level = level
        db.session.commit()

    def update_profile(self, profile_data):
        """更新用户画像数据"""
        if not self.profile:
            self.profile = {}
        self.profile.update(profile_data)
        db.session.commit()

    def block(self):
        """拉黑用户"""
        self.status = 'blocked'
        db.session.commit()

    def unblock(self):
        """解除拉黑"""
        self.status = 'active'
        db.session.commit()

    def update_recharge(self, amount):
        """更新充值信息"""
        self.total_recharge = (self.total_recharge or 0) + amount
        self.last_recharge_time = datetime.utcnow()
        db.session.commit()

    def update_withdraw(self, amount):
        """更新提现信息"""
        self.total_withdraw = (self.total_withdraw or 0) + amount
        self.last_withdraw_time = datetime.utcnow()
        db.session.commit()
        