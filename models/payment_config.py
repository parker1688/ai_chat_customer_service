#ai_chat_customer_service/models/payment_config.py
"""
支付方式配置模型
"""
from extensions import db
from datetime import datetime


class PaymentConfig(db.Model):
    """支付方式配置表"""
    __tablename__ = 'payment_configs'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)  # 支付方式名称：alipay, wechat, bank, usdt
    display_name = db.Column(db.String(50), nullable=False)  # 显示名称：支付宝、微信支付、银行卡、USDT
    icon = db.Column(db.String(100))  # 图标
    is_enabled = db.Column(db.Boolean, default=True)  # 是否启用
    sort_order = db.Column(db.Integer, default=0)  # 排序
    
    # 支付配置
    qr_code_url = db.Column(db.String(500))  # 收款二维码URL
    pay_link = db.Column(db.String(500))  # 支付跳转链接
    account = db.Column(db.String(200))  # 收款账号
    merchant_id = db.Column(db.String(100))  # 商户号
    
    description = db.Column(db.String(200))  # 说明
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'display_name': self.display_name,
            'icon': self.icon,
            'is_enabled': self.is_enabled,
            'sort_order': self.sort_order,
            'qr_code_url': self.qr_code_url,
            'pay_link': self.pay_link,
            'account': self.account,
            'description': self.description
        }