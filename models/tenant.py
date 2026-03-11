import uuid
import secrets
from datetime import datetime, date

from sqlalchemy import (
    Column,
    Integer,
    String,
    Date,
    DateTime,
    Numeric,
    ForeignKey,
    Index,
    Text
)

from sqlalchemy.orm import relationship, validates

from extensions import db
from werkzeug.security import generate_password_hash, check_password_hash


# ==========================================
# 租户表
# ==========================================

class Tenant(db.Model):

    __tablename__ = "tenants"

    id = Column(Integer, primary_key=True)

    # API凭证
    app_id = Column(String(64), unique=True, nullable=False, index=True)
    app_secret = Column(String(128), nullable=False)

    # 平台信息
    platform_name = Column(String(100), nullable=False)
    platform_code = Column(String(50), nullable=False, unique=True)

    # 联系信息
    contact_name = Column(String(50), nullable=False)
    contact_email = Column(String(100), nullable=False)
    contact_phone = Column(String(20), nullable=False)

    # ========== 新增字段 ==========
    # 商户号（三方平台唯一标识）
    merchant_no = Column(String(64), unique=True, nullable=False, index=True)
    
    # API加密密钥
    api_key = Column(String(128), nullable=False)
    
    # IP白名单（逗号分隔）
    api_ip_whitelist = Column(Text)
    
    # 登录账号信息
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    
    # 权限组
    role_id = Column(Integer, ForeignKey("roles.id"))
    role = relationship("Role", backref="tenants", foreign_keys=[role_id])
    
    # 最后登录时间
    last_login = Column(DateTime)
    # =============================

    # 套餐
    plan_type = Column(String(20), default="free")

    # 状态
    status = Column(Integer, default=1, index=True)

    # 配额
    daily_quota = Column(Integer, nullable=False, default=1000)
    monthly_quota = Column(Integer, nullable=True)

    # 计费
    billing_type = Column(String(20), default="postpaid")
    unit_price = Column(Numeric(10, 4), default=0.008)

    # 账户余额
    balance = Column(Numeric(12, 2), default=0)

    # 时间
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)

    remark = Column(Text)

    created_by = Column(Integer)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # ======================================
    # 关系
    # ======================================

    configs = relationship(
        "TenantConfig",
        back_populates="tenant",
        cascade="all, delete-orphan"
    )

    # ======================================
    # 索引
    # ======================================

    __table_args__ = (
        Index("idx_tenant_plan", "plan_type"),
        Index("idx_tenant_status", "status"),
        Index("idx_tenant_merchant", "merchant_no"),
        Index("idx_tenant_username", "username"),
    )

    # ======================================
    # 自动生成凭证
    # ======================================

    @staticmethod
    def generate_app_id():
        return f"game_{uuid.uuid4().hex[:10]}"

    @staticmethod
    def generate_app_secret():
        return "sk_" + secrets.token_hex(16)
    
    @staticmethod
    def generate_merchant_no():
        """生成唯一商户号"""
        return "M" + uuid.uuid4().hex[:15].upper()
    
    @staticmethod
    def generate_api_key():
        """生成API加密密钥"""
        return secrets.token_hex(32)

    # ======================================
    # 密码处理
    # ======================================
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    # ======================================
    # 字段验证
    # ======================================

    @validates("contact_email")
    def validate_email(self, key, value):
        if "@" not in value:
            raise ValueError("Invalid email address")
        return value

    @validates("plan_type")
    def validate_plan(self, key, value):

        allowed = ["free", "pro", "enterprise"]

        if value not in allowed:
            raise ValueError("Invalid plan type")

        return value

    # ======================================
    # 状态判断
    # ======================================

    def is_active(self):
        return self.status == 1

    def is_expired(self):

        if self.end_date:
            return date.today() > self.end_date

        return False

    # ======================================
    # 转换为字典
    # ======================================

    def to_dict(self):

        return {
            "id": self.id,
            "app_id": self.app_id,
            "app_secret": self.app_secret,
            "platform_name": self.platform_name,
            "platform_code": self.platform_code,
            "contact_name": self.contact_name,
            "contact_email": self.contact_email,
            "contact_phone": self.contact_phone,
            # 新增字段
            "merchant_no": self.merchant_no,
            "api_key": self.api_key,
            "api_ip_whitelist": self.api_ip_whitelist,
            "username": self.username,
            "role_id": self.role_id,
            "last_login": self.last_login.isoformat() if self.last_login else None,
            # 原有字段
            "plan_type": self.plan_type,
            "status": self.status,
            "daily_quota": self.daily_quota,
            "monthly_quota": self.monthly_quota,
            "billing_type": self.billing_type,
            "unit_price": float(self.unit_price),
            "balance": float(self.balance),
            "start_date": str(self.start_date),
            "end_date": str(self.end_date),
            "remark": self.remark,
            "created_at": self.created_at.isoformat() if self.created_at else None
        }

    # ======================================
    # 创建租户
    # ======================================

    @classmethod
    def create_tenant(cls, **kwargs):
        # 如果有密码，需要hash
        password = kwargs.pop("password", None)
        
        tenant = cls(
            app_id=cls.generate_app_id(),
            app_secret=cls.generate_app_secret(),
            merchant_no=cls.generate_merchant_no(),
            api_key=cls.generate_api_key(),
            **kwargs
        )
        
        if password:
            tenant.set_password(password)

        db.session.add(tenant)
        db.session.commit()

        return tenant

    # ======================================
    # 查询方法
    # ======================================

    @classmethod
    def get_by_app_id(cls, app_id):
        return cls.query.filter_by(app_id=app_id).first()
    
    @classmethod
    def get_by_merchant_no(cls, merchant_no):
        return cls.query.filter_by(merchant_no=merchant_no).first()
    
    @classmethod
    def get_by_username(cls, username):
        return cls.query.filter_by(username=username).first()

    @classmethod
    def get_active_tenants(cls):
        return cls.query.filter_by(status=1).all()

    @classmethod
    def search(cls, keyword):
        return cls.query.filter(
            cls.platform_name.ilike(f"%{keyword}%")
        ).all()


# ==========================================
# 租户配置
# ==========================================

class TenantConfig(db.Model):

    __tablename__ = "tenant_configs"

    id = Column(Integer, primary_key=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    config_key = Column(String(100), nullable=False)
    config_value = Column(Text)

    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    tenant = relationship(
        "Tenant",
        back_populates="configs"
    )

    __table_args__ = (
        Index("idx_tenant_config_key", "tenant_id", "config_key"),
    )

    # ======================================
    # 转字典
    # ======================================

    def to_dict(self):

        return {
            "id": self.id,
            "tenant_id": self.tenant_id,
            "config_key": self.config_key,
            "config_value": self.config_value,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None
        }

    # ======================================
    # 查询配置
    # ======================================

    @classmethod
    def get_config(cls, tenant_id, key):

        config = cls.query.filter_by(
            tenant_id=tenant_id,
            config_key=key
        ).first()

        if config:
            return config.config_value

        return None

    # ======================================
    # 设置配置
    # ======================================

    @classmethod
    def set_config(cls, tenant_id, key, value):

        config = cls.query.filter_by(
            tenant_id=tenant_id,
            config_key=key
        ).first()

        if not config:

            config = cls(
                tenant_id=tenant_id,
                config_key=key,
                config_value=value
            )

            db.session.add(config)

        else:
            config.config_value = value

        db.session.commit()

        return config


