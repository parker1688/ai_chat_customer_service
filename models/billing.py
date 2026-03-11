"""
计费系统模型
"""
from datetime import datetime
from extensions import db
from sqlalchemy import Index, UniqueConstraint


class PricePlan(db.Model):
    """价格套餐表"""
    __tablename__ = 'price_plans'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)  # 套餐名称
    code = db.Column(db.String(50), unique=True, nullable=False)  # 套餐代码
    
    # 价格配置
    price_monthly = db.Column(db.Numeric(10, 2), default=0)  # 月付价格
    price_quarterly = db.Column(db.Numeric(10, 2), default=0)  # 季付价格
    price_yearly = db.Column(db.Numeric(10, 2), default=0)  # 年付价格
    
    # 配额限制
    agent_limit = db.Column(db.Integer, default=1)  # 客服坐席数
    conversation_limit = db.Column(db.Integer, default=1000)  # 月会话数
    message_limit = db.Column(db.Integer, default=10000)  # 月消息数
    api_call_limit = db.Column(db.Integer, default=10000)  # API调用次数
    knowledge_base_limit = db.Column(db.Integer, default=100)  # 知识库条目数
    storage_limit = db.Column(db.Integer, default=1024)  # 存储空间(MB)
    
    # 功能特性 (JSON)
    features = db.Column(db.JSON, default=[])
    
    # 计费规则
    overage_unit_price = db.Column(db.Numeric(10, 4), default=0.01)  # 超额单价
    overage_unit_type = db.Column(db.String(20), default='message')  # 超额计费单位
    
    # 状态
    is_active = db.Column(db.Boolean, default=True)
    sort_order = db.Column(db.Integer, default=0)
    
    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index('idx_plan_code', 'code'),
        Index('idx_plan_active', 'is_active'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'code': self.code,
            'price_monthly': float(self.price_monthly),
            'price_quarterly': float(self.price_quarterly),
            'price_yearly': float(self.price_yearly),
            'agent_limit': self.agent_limit,
            'conversation_limit': self.conversation_limit,
            'message_limit': self.message_limit,
            'api_call_limit': self.api_call_limit,
            'knowledge_base_limit': self.knowledge_base_limit,
            'storage_limit': self.storage_limit,
            'features': self.features,
            'overage_unit_price': float(self.overage_unit_price),
            'overage_unit_type': self.overage_unit_type,
            'is_active': self.is_active,
            'sort_order': self.sort_order
        }


class TenantSubscription(db.Model):
    """租户订阅表"""
    __tablename__ = 'tenant_subscriptions'

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.Integer, db.ForeignKey('tenants.id'), nullable=False, index=True)
    plan_id = db.Column(db.Integer, db.ForeignKey('price_plans.id'), nullable=False)
    
    # 订阅周期
    billing_cycle = db.Column(db.String(20), default='monthly')  # monthly, quarterly, yearly
    start_date = db.Column(db.DateTime, nullable=False)
    end_date = db.Column(db.DateTime, nullable=False)
    
    # 续费状态
    auto_renew = db.Column(db.Boolean, default=True)
    status = db.Column(db.String(20), default='active')  # active, expired, cancelled
    
    # 配额使用（实时更新）
    agent_used = db.Column(db.Integer, default=0)
    conversation_used = db.Column(db.Integer, default=0)
    message_used = db.Column(db.Integer, default=0)
    api_call_used = db.Column(db.Integer, default=0)
    knowledge_base_used = db.Column(db.Integer, default=0)
    storage_used = db.Column(db.Integer, default=0)
    
    # 超额费用
    overage_amount = db.Column(db.Numeric(10, 2), default=0)
    
    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # 关系
    tenant = db.relationship('Tenant', backref=db.backref('subscriptions', lazy='dynamic'))
    plan = db.relationship('PricePlan')

    __table_args__ = (
        Index('idx_sub_tenant', 'tenant_id'),
        Index('idx_sub_status', 'status'),
        Index('idx_sub_dates', 'start_date', 'end_date'),
    )

    def to_dict(self):
        plan = self.plan.to_dict() if self.plan else {}
        return {
            'id': self.id,
            'tenant_id': self.tenant_id,
            'plan_id': self.plan_id,
            'plan_name': plan.get('name'),
            'billing_cycle': self.billing_cycle,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'auto_renew': self.auto_renew,
            'status': self.status,
            'usage': {
                'agent': {'used': self.agent_used, 'limit': plan.get('agent_limit', 0)},
                'conversation': {'used': self.conversation_used, 'limit': plan.get('conversation_limit', 0)},
                'message': {'used': self.message_used, 'limit': plan.get('message_limit', 0)},
                'api_call': {'used': self.api_call_used, 'limit': plan.get('api_call_limit', 0)},
                'knowledge_base': {'used': self.knowledge_base_used, 'limit': plan.get('knowledge_base_limit', 0)},
                'storage': {'used': self.storage_used, 'limit': plan.get('storage_limit', 0)}
            },
            'overage_amount': float(self.overage_amount),
            'created_at': self.created_at.isoformat() if self.created_at else None
        }


class UsageRecord(db.Model):
    """用量记录表"""
    __tablename__ = 'usage_records'

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.Integer, db.ForeignKey('tenants.id'), nullable=False, index=True)
    subscription_id = db.Column(db.Integer, db.ForeignKey('tenant_subscriptions.id'), index=True)
    
    # 用量类型
    usage_type = db.Column(db.String(50), nullable=False)  # agent, conversation, message, api_call, storage
    quantity = db.Column(db.Integer, default=0)
    
    # 计费信息
    unit_price = db.Column(db.Numeric(10, 4), default=0)
    amount = db.Column(db.Numeric(10, 2), default=0)
    is_overage = db.Column(db.Boolean, default=False)  # 是否超额
    
    # 记录时间
    recorded_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    description = db.Column(db.String(200))

    __table_args__ = (
        Index('idx_usage_tenant_type', 'tenant_id', 'usage_type'),
        Index('idx_usage_date', 'recorded_at'),
    )


class Invoice(db.Model):
    """账单表"""
    __tablename__ = 'invoices'

    id = db.Column(db.Integer, primary_key=True)
    invoice_no = db.Column(db.String(50), unique=True, nullable=False)  # 账单号
    tenant_id = db.Column(db.Integer, db.ForeignKey('tenants.id'), nullable=False, index=True)
    subscription_id = db.Column(db.Integer, db.ForeignKey('tenant_subscriptions.id'))
    
    # 账单周期
    period_start = db.Column(db.DateTime, nullable=False)
    period_end = db.Column(db.DateTime, nullable=False)
    
    # 费用明细 (JSON)
    items = db.Column(db.JSON, default=[])
    
    # 金额
    subtotal = db.Column(db.Numeric(10, 2), default=0)  # 小计
    discount = db.Column(db.Numeric(10, 2), default=0)  # 折扣
    tax = db.Column(db.Numeric(10, 2), default=0)  # 税费
    total = db.Column(db.Numeric(10, 2), default=0)  # 总计
    
    # 支付状态
    status = db.Column(db.String(20), default='pending')  # pending, paid, overdue, cancelled
    paid_at = db.Column(db.DateTime)
    payment_method = db.Column(db.String(50))
    transaction_id = db.Column(db.String(100))
    
    # 发票文件
    invoice_file = db.Column(db.String(200))  # 发票文件路径
    
    # 备注
    remark = db.Column(db.Text)
    
    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # 关系
    tenant = db.relationship('Tenant', backref=db.backref('invoices', lazy='dynamic'))

    __table_args__ = (
        Index('idx_invoice_tenant', 'tenant_id'),
        Index('idx_invoice_status', 'status'),
        Index('idx_invoice_period', 'period_start', 'period_end'),
        UniqueConstraint('invoice_no', name='uq_invoice_no')
    )

    def to_dict(self):
        return {
            'id': self.id,
            'invoice_no': self.invoice_no,
            'tenant_id': self.tenant_id,
            'tenant_name': self.tenant.platform_name if self.tenant else None,
            'period_start': self.period_start.isoformat() if self.period_start else None,
            'period_end': self.period_end.isoformat() if self.period_end else None,
            'items': self.items,
            'subtotal': float(self.subtotal),
            'discount': float(self.discount),
            'tax': float(self.tax),
            'total': float(self.total),
            'status': self.status,
            'paid_at': self.paid_at.isoformat() if self.paid_at else None,
            'payment_method': self.payment_method,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }