from datetime import datetime
from extensions import db
from werkzeug.security import generate_password_hash, check_password_hash
import uuid


class AgentStatus:
    """客服状态常量"""
    ONLINE = 1      # 在线
    BUSY = 2        # 忙碌
    OFFLINE = 3     # 离线
    DISABLED = 4    # 禁用


class Agent(db.Model):
    """
    客服账号表
    """
    __tablename__ = "agents"

    id = db.Column(db.Integer, primary_key=True)
    
    # 账号信息
    username = db.Column(db.String(50), unique=True, nullable=False, index=True)  # 登录账号
    password_hash = db.Column(db.String(256), nullable=False)  # 密码hash
    nickname = db.Column(db.String(64), nullable=False)  # 昵称/显示名称
    
    # 归属租户
    tenant_id = db.Column(
        db.Integer,
        db.ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    tenant = db.relationship("Tenant", backref=db.backref("agents", lazy="dynamic"))
    
    # 状态: 1=在线, 2=忙碌, 3=离线, 4=禁用
    status = db.Column(db.Integer, default=AgentStatus.OFFLINE)
    
    # 登录白名单（IP限制）
    ip_whitelist = db.Column(db.Text)  # 多个IP用逗号分隔
    
    # 客服配置
    avatar = db.Column(db.Text)  # 头像（支持 base64 / URL）
    welcome_message = db.Column(db.String(200), default="您好，我是客服助手，有什么可以帮您的吗？")
    max_concurrent = db.Column(db.Integer, default=10)  # 最大同时接待数
    current_concurrent = db.Column(db.Integer, default=0)  # 当前接待数
    
    # 个性特征（原有字段，可保留）
    gender = db.Column(db.String(16))
    personality = db.Column(db.JSON, default={})
    style_tags = db.Column(db.JSON, default=[])
    
    # 活跃时间
    active_time_start = db.Column(db.Time)
    active_time_end = db.Column(db.Time)
    
    # 优先级
    priority = db.Column(db.Integer, default=10)
    
    # 使用统计
    usage_count = db.Column(db.Integer, default=0)
    avg_rating = db.Column(db.Float, default=5.0)
    last_used = db.Column(db.DateTime)
    
    # 时间戳
    last_login = db.Column(db.DateTime)
    last_login_ip = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey('admins.id'))  # 创建者（管理员ID）

    __table_args__ = (
        db.Index("idx_agent_tenant", "tenant_id"),
        db.Index("idx_agent_tenant_status", "tenant_id", "status"),
        db.Index("idx_agent_username", "username"),
    )

    def __init__(self, **kwargs):
        super(Agent, self).__init__(**kwargs)
        if not self.username:
            self.username = self.generate_username()
    
    @staticmethod
    def generate_username():
        """生成唯一用户名"""
        return "agent_" + uuid.uuid4().hex[:8]
    
    def set_password(self, password):
        """设置密码"""
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        """验证密码"""
        return check_password_hash(self.password_hash, password)
    
    def verify_ip(self, client_ip):
        """验证IP是否在白名单中"""
        if not self.ip_whitelist:
            return True
        whitelist = [ip.strip() for ip in self.ip_whitelist.split(',') if ip.strip()]
        return client_ip in whitelist if whitelist else True
    
    def get_status_text(self):
        """获取状态文本"""
        status_map = {
            AgentStatus.ONLINE: '在线',
            AgentStatus.BUSY: '忙碌',
            AgentStatus.OFFLINE: '离线',
            AgentStatus.DISABLED: '禁用'
        }
        return status_map.get(self.status, '未知')
    
    def to_dict(self):
        """转换为字典"""
        return {
            "id": self.id,
            "username": self.username,
            "nickname": self.nickname,
            "tenant_id": self.tenant_id,
            "tenant_name": self.tenant.platform_name if self.tenant else None,
            "status": self.status,
            "status_text": self.get_status_text(),
            "ip_whitelist": self.ip_whitelist,
            "avatar": self.avatar,
            "gender": self.gender,
            "welcome_message": self.welcome_message,
            "max_concurrent": self.max_concurrent,
            "current_concurrent": self.current_concurrent,
            "personality": self.personality,
            "style_tags": self.style_tags,
            "active_time_start": str(self.active_time_start) if self.active_time_start else None,
            "active_time_end": str(self.active_time_end) if self.active_time_end else None,
            "priority": self.priority,
            "usage_count": self.usage_count,
            "avg_rating": self.avg_rating,
            "last_used": self.last_used.isoformat() if self.last_used else None,
            "last_login": self.last_login.isoformat() if self.last_login else None,
            "last_login_ip": self.last_login_ip,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "created_by": self.created_by
        }
    
    # 原有的查询方法可以保留
    @classmethod
    def get_active_agents(cls, tenant_id):
        """获取租户所有启用客服"""
        return cls.query.filter_by(
            tenant_id=tenant_id,
            status=AgentStatus.ONLINE
        ).all()

    @classmethod
    def get_by_priority(cls, tenant_id):
        """按优先级排序客服"""
        return cls.query.filter_by(
            tenant_id=tenant_id,
            status=AgentStatus.ONLINE
        ).order_by(cls.priority.desc()).all()

    @classmethod
    def get_available_by_time(cls, tenant_id, current_time=None):
        """根据当前时间选择客服"""
        if not current_time:
            current_time = datetime.utcnow().time()

        return cls.query.filter(
            cls.tenant_id == tenant_id,
            cls.status == AgentStatus.ONLINE,
            cls.active_time_start <= current_time,
            cls.active_time_end >= current_time
        ).order_by(cls.priority.desc()).all()

    @classmethod
    def get_random_agent(cls, tenant_id):
        """随机客服"""
        return cls.query.filter_by(
            tenant_id=tenant_id,
            status=AgentStatus.ONLINE
        ).order_by(db.func.random()).first()

    def record_usage(self):
        """更新使用统计"""
        self.usage_count += 1
        self.last_used = datetime.utcnow()
        db.session.commit()


class TenantAgentConfig(db.Model):
    """租户客服配置（保持不变）"""
    __tablename__ = "tenant_agent_configs"

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(
        db.Integer,
        db.ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        unique=True
    )
    strategy = db.Column(db.String(32), default="time_based")
    session_keep = db.Column(db.Boolean, default=True)
    allow_user_switch = db.Column(db.Boolean, default=False)
    default_agent_id = db.Column(db.Integer, db.ForeignKey("agents.id"))
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    tenant = db.relationship("Tenant", backref="agent_config")
    default_agent = db.relationship("Agent", lazy="joined")

    def to_dict(self):
        return {
            "tenant_id": self.tenant_id,
            "strategy": self.strategy,
            "session_keep": self.session_keep,
            "allow_user_switch": self.allow_user_switch,
            "default_agent_id": self.default_agent_id,
            "updated_at": self.updated_at.isoformat()
        }