from datetime import datetime
from extensions import db


class UserAvatarPreset(db.Model):
    """用户默认头像预设（支持男女头像池）"""

    __tablename__ = 'user_avatar_presets'

    id = db.Column(db.Integer, primary_key=True)
    gender = db.Column(db.String(16), nullable=False, index=True)  # male / female
    avatar = db.Column(db.Text, nullable=False)
    style = db.Column(db.String(32), default='default')
    is_active = db.Column(db.Boolean, default=True, index=True)
    sort_order = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.Index('idx_user_avatar_gender_active', 'gender', 'is_active'),
    )

    @classmethod
    def normalize_gender(cls, value):
        if not value:
            return None
        text = str(value).strip().lower()
        if text in ('male', 'm', 'man', 'boy', '1', '男'):
            return 'male'
        if text in ('female', 'f', 'woman', 'girl', '0', '2', '女'):
            return 'female'
        return None

    @classmethod
    def random_avatar(cls, gender=None):
        """按性别随机取一个头像；无匹配时回退到全量随机。"""
        normalized = cls.normalize_gender(gender)

        query = cls.query.filter_by(is_active=True)
        if normalized:
            row = query.filter_by(gender=normalized).order_by(db.func.random()).first()
            if row:
                return row.avatar

        row = query.order_by(db.func.random()).first()
        return row.avatar if row else None
