from datetime import datetime
from extensions import db

class Plan(db.Model):
    """套餐表"""
    __tablename__ = "plans"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(50), unique=True, nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    daily_quota = db.Column(db.Integer, nullable=False)
    features = db.Column(db.JSON, default={})
    is_active = db.Column(db.Boolean, default=True)
    sort_order = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "code": self.code,
            "price": float(self.price),
            "daily_quota": self.daily_quota,
            "features": self.features,
            "is_active": self.is_active,
            "sort_order": self.sort_order
        }