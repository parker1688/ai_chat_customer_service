from datetime import datetime
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    Index
)
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import db


class Admin(db.Model):
    """
    管理员表
    """

    __tablename__ = "admins"

    id = Column(Integer, primary_key=True)

    username = Column(
        String(64),
        unique=True,
        nullable=False,
        index=True
    )

    password_hash = Column(String(255), nullable=False)

    real_name = Column(String(64))

    email = Column(String(128))

    phone = Column(String(32))

    role = Column(
        String(32),
        default="business",
        index=True
    )

    status = Column(
        Integer,
        default=1,
        index=True
    )

    last_login = Column(DateTime)

    last_login_ip = Column(String(64))

    created_at = Column(
        DateTime,
        default=datetime.utcnow
    )

    updated_at = Column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    __table_args__ = (

        Index("idx_admin_role", "role"),

        Index("idx_admin_status", "status"),

    )

    # -----------------------
    # 密码管理
    # -----------------------

    def set_password(self, password: str):
        """
        设置密码
        """
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """
        验证密码
        """
        return check_password_hash(self.password_hash, password)

    # -----------------------
    # 登录更新
    # -----------------------

    def update_login(self, ip: str):
        self.last_login = datetime.utcnow()
        self.last_login_ip = ip
        db.session.commit()

    # -----------------------
    # 序列化
    # -----------------------

    def to_dict(self):

        return {
            "id": self.id,
            "username": self.username,
            "real_name": self.real_name,
            "email": self.email,
            "phone": self.phone,
            "role": self.role,
            "status": self.status,
            "last_login": self.last_login.isoformat() if self.last_login else None,
            "last_login_ip": self.last_login_ip,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat()
        }