"""
计费服务层
处理套餐管理、用量统计、账单生成等
"""
from datetime import datetime, timedelta
from sqlalchemy import func, and_, extract
from extensions import db
from models.tenant import Tenant
from models.billing import PricePlan, TenantSubscription, UsageRecord, Invoice
from models.conversation import Conversation
from models.message import Message
from models.agent import Agent
from models.knowledge_base import KnowledgeBase
import random
import string
import traceback
from utils.logger import logger


class BillingService:
    
    def __init__(self):
        pass
    
    # =====================================
    # 套餐管理
    # =====================================
    
    def get_all_plans(self, active_only=True):
        """获取所有套餐"""
        query = PricePlan.query
        if active_only:
            query = query.filter_by(is_active=True)
        return query.order_by(PricePlan.sort_order).all()
    
    def get_plan(self, plan_id):
        """获取套餐详情"""
        return db.session.get(PricePlan, plan_id)
    
    def create_plan(self, data):
        """创建套餐"""
        plan = PricePlan(
            name=data.get('name'),
            code=data.get('code'),
            price_monthly=data.get('price_monthly', 0),
            price_quarterly=data.get('price_quarterly', 0),
            price_yearly=data.get('price_yearly', 0),
            agent_limit=data.get('agent_limit', 1),
            conversation_limit=data.get('conversation_limit', 1000),
            message_limit=data.get('message_limit', 10000),
            api_call_limit=data.get('api_call_limit', 10000),
            knowledge_base_limit=data.get('knowledge_base_limit', 100),
            storage_limit=data.get('storage_limit', 1024),
            features=data.get('features', []),
            overage_unit_price=data.get('overage_unit_price', 0.01),
            overage_unit_type=data.get('overage_unit_type', 'message'),
            sort_order=data.get('sort_order', 0),
            is_active=data.get('is_active', True)
        )
        db.session.add(plan)
        db.session.commit()
        return plan
    
    def update_plan(self, plan_id, data):
        """更新套餐"""
        plan = self.get_plan(plan_id)
        if not plan:
            return None
        
        updatable_fields = [
            'name', 'code', 'price_monthly', 'price_quarterly', 'price_yearly',
            'agent_limit', 'conversation_limit', 'message_limit', 'api_call_limit',
            'knowledge_base_limit', 'storage_limit', 'features', 'overage_unit_price',
            'overage_unit_type', 'sort_order', 'is_active'
        ]
        
        for field in updatable_fields:
            if field in data:
                setattr(plan, field, data[field])
        
        plan.updated_at = datetime.utcnow()
        db.session.commit()
        return plan
    
    def delete_plan(self, plan_id):
        """删除套餐（软删除）"""
        plan = self.get_plan(plan_id)
        if plan:
            plan.is_active = False
            db.session.commit()
            return True
        return False
    
    # =====================================
    # 租户订阅管理
    # =====================================
    
    def get_tenant_subscription(self, tenant_id):
        """获取租户当前有效的订阅"""
        now = datetime.utcnow()
        return TenantSubscription.query.filter(
            TenantSubscription.tenant_id == tenant_id,
            TenantSubscription.status == 'active',
            TenantSubscription.start_date <= now,
            TenantSubscription.end_date >= now
        ).first()
    
    def generate_invoice_no(self):
        """生成唯一账单号"""
        prefix = 'INV'
        date_str = datetime.utcnow().strftime('%Y%m%d%H%M%S')
        random_str = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
        return f"{prefix}{date_str}{random_str}"
    
    def create_subscription(self, tenant_id, plan_id, billing_cycle='monthly', auto_renew=True):
        """
        创建租户订阅（创建待支付订单，返回订单信息）
        """
        import traceback
        try:
            logger.debug(f"create_subscription: tenant_id={tenant_id}, plan_id={plan_id}, billing_cycle={billing_cycle}")
            plan = self.get_plan(plan_id)
            if not plan:
                logger.warning(f"create_subscription: plan_id={plan_id} not found")
                return None
            
            # 计算价格
            if billing_cycle == 'monthly':
                amount = float(plan.price_monthly)
                duration_days = 30
            elif billing_cycle == 'quarterly':
                amount = float(plan.price_quarterly) if plan.price_quarterly else float(plan.price_monthly) * 3
                duration_days = 90
            else:  # yearly
                amount = float(plan.price_yearly) if plan.price_yearly else float(plan.price_monthly) * 12
                duration_days = 365
            
            now = datetime.utcnow()
            period_end = now + timedelta(days=duration_days)
            
            # 构建账单项
            items = [{
                'plan_id': plan_id,
                'plan_name': plan.name,
                'billing_cycle': billing_cycle,
                'quantity': 1,
                'unit_price': amount,
                'amount': amount
            }]
            
            # 创建待支付订单
            invoice = Invoice(
                invoice_no=self.generate_invoice_no(),
                tenant_id=tenant_id,
                period_start=now,
                period_end=period_end,
                items=items,
                subtotal=amount,
                discount=0,
                tax=0,
                total=amount,
                status='pending'
            )
            db.session.add(invoice)
            db.session.commit()
            
            # 返回订单信息
            return {
                'invoice': invoice.to_dict(),
                'plan': plan.to_dict(),
                'order_id': invoice.id
            }
        except Exception as e:
            logger.error(f"create_subscription 失败: {str(e)}\n{traceback.format_exc()}")
            db.session.rollback()
            return None
    
    def activate_subscription_by_invoice(self, invoice_id):
        """支付成功后激活订阅"""
        invoice = db.session.get(Invoice, invoice_id)
        if not invoice or invoice.status != 'paid':
            return None
        
        # 从 items 中提取订阅信息
        items = invoice.items
        if items and len(items) > 0:
            plan_id = items[0].get('plan_id')
            billing_cycle = items[0].get('billing_cycle', 'monthly')
        else:
            return None
        
        if not plan_id:
            return None
        
        now = datetime.utcnow()
        
        # 计算订阅周期结束时间
        if billing_cycle == 'monthly':
            end_date = now + timedelta(days=30)
        elif billing_cycle == 'quarterly':
            end_date = now + timedelta(days=90)
        elif billing_cycle == 'yearly':
            end_date = now + timedelta(days=365)
        else:
            end_date = now + timedelta(days=30)
        
        # 停用旧的订阅
        old_sub = self.get_tenant_subscription(invoice.tenant_id)
        if old_sub:
            old_sub.status = 'cancelled'
        
        # 创建新订阅
        subscription = TenantSubscription(
            tenant_id=invoice.tenant_id,
            plan_id=plan_id,
            billing_cycle=billing_cycle,
            start_date=now,
            end_date=end_date,
            auto_renew=True,
            status='active',
            invoice_id=invoice.id
        )
        db.session.add(subscription)
        
        # 更新账单关联的订阅ID
        invoice.subscription_id = subscription.id
        db.session.commit()
        
        return subscription
    
    def cancel_subscription(self, tenant_id):
        """取消租户订阅"""
        sub = self.get_tenant_subscription(tenant_id)
        if sub:
            sub.status = 'cancelled'
            db.session.commit()
            return True
        return False
    
    def renew_subscription(self, tenant_id):
        """续费租户订阅"""
        sub = self.get_tenant_subscription(tenant_id)
        if not sub:
            return None
        
        # 生成账单
        invoice = self.generate_invoice(tenant_id, sub)
        if invoice:
            # 延长订阅期
            if sub.billing_cycle == 'monthly':
                sub.end_date += timedelta(days=30)
            elif sub.billing_cycle == 'quarterly':
                sub.end_date += timedelta(days=90)
            elif sub.billing_cycle == 'yearly':
                sub.end_date += timedelta(days=365)
            
            db.session.commit()
            
        return sub
    
    # =====================================
    # 用量统计
    # =====================================
    
    def update_usage(self, tenant_id, usage_type, quantity=1):
        """更新租户用量"""
        sub = self.get_tenant_subscription(tenant_id)
        if not sub:
            return False
        
        # 更新对应类型的用量
        if usage_type == 'agent':
            sub.agent_used += quantity
        elif usage_type == 'conversation':
            sub.conversation_used += quantity
        elif usage_type == 'message':
            sub.message_used += quantity
        elif usage_type == 'api_call':
            sub.api_call_used += quantity
        elif usage_type == 'knowledge_base':
            sub.knowledge_base_used += quantity
        elif usage_type == 'storage':
            sub.storage_used += quantity
        else:
            return False
        
        # 检查是否超额
        plan = sub.plan
        limit_map = {
            'agent': plan.agent_limit,
            'conversation': plan.conversation_limit,
            'message': plan.message_limit,
            'api_call': plan.api_call_limit,
            'knowledge_base': plan.knowledge_base_limit,
            'storage': plan.storage_limit
        }
        
        used_map = {
            'agent': sub.agent_used,
            'conversation': sub.conversation_used,
            'message': sub.message_used,
            'api_call': sub.api_call_used,
            'knowledge_base': sub.knowledge_base_used,
            'storage': sub.storage_used
        }
        
        # 如果超额，记录超额用量
        if limit_map[usage_type] != -1 and used_map[usage_type] > limit_map[usage_type]:
            overage = used_map[usage_type] - limit_map[usage_type]
            # 计算超额费用
            overage_amount = overage * float(plan.overage_unit_price)
            sub.overage_amount += overage_amount
            
            # 记录超额用量
            record = UsageRecord(
                tenant_id=tenant_id,
                subscription_id=sub.id,
                usage_type=usage_type,
                quantity=quantity,
                unit_price=plan.overage_unit_price,
                amount=overage_amount,
                is_overage=True,
                description=f"{usage_type}超额使用"
            )
            db.session.add(record)
        
        db.session.commit()
        return True
    
    def get_tenant_usage(self, tenant_id, period='month'):
        """获取租户用量统计"""
        sub = self.get_tenant_subscription(tenant_id)
        if not sub:
            return None
        
        # 计算周期内总用量
        now = datetime.utcnow()
        if period == 'month':
            start_date = datetime(now.year, now.month, 1)
        elif period == 'quarter':
            quarter = (now.month - 1) // 3 + 1
            start_date = datetime(now.year, 3 * quarter - 2, 1)
        elif period == 'year':
            start_date = datetime(now.year, 1, 1)
        else:
            start_date = sub.start_date
        
        # 查询会话数
        conversations = Conversation.query.filter(
            Conversation.tenant_id == tenant_id,
            Conversation.created_at >= start_date
        ).count()
        
        # 查询消息数
        messages = Message.query.join(Conversation).filter(
            Conversation.tenant_id == tenant_id,
            Message.created_at >= start_date
        ).count()
        
        # 查询客服数
        agents = Agent.query.filter_by(tenant_id=tenant_id).count()
        
        # 查询知识库条目
        knowledge = KnowledgeBase.query.filter_by(tenant_id=tenant_id).count()
        
        # 查询API调用（从ApiCall表）
        from models.conversation import ApiCall
        api_calls = ApiCall.query.filter(
            ApiCall.tenant_id == tenant_id,
            ApiCall.created_at >= start_date
        ).count()
        
        return {
            'tenant_id': tenant_id,
            'period': period,
            'start_date': start_date.isoformat(),
            'end_date': now.isoformat(),
            'usage': {
                'agent': {'used': agents, 'limit': sub.plan.agent_limit if sub.plan.agent_limit != -1 else 999999},
                'conversation': {'used': conversations, 'limit': sub.plan.conversation_limit if sub.plan.conversation_limit != -1 else 999999},
                'message': {'used': messages, 'limit': sub.plan.message_limit if sub.plan.message_limit != -1 else 999999},
                'api_call': {'used': api_calls, 'limit': sub.plan.api_call_limit if sub.plan.api_call_limit != -1 else 999999},
                'knowledge_base': {'used': knowledge, 'limit': sub.plan.knowledge_base_limit if sub.plan.knowledge_base_limit != -1 else 999999}
            },
            'overage_amount': float(sub.overage_amount)
        }
    
    # =====================================
    # 获取所有租户用量统计（管理员用）
    # =====================================
    
    def get_all_tenants_usage(self, period='month'):
        """获取所有租户的用量统计汇总"""
        now = datetime.utcnow()
        if period == 'month':
            start_date = datetime(now.year, now.month, 1)
        elif period == 'quarter':
            quarter = (now.month - 1) // 3 + 1
            start_date = datetime(now.year, 3 * quarter - 2, 1)
        elif period == 'year':
            start_date = datetime(now.year, 1, 1)
        else:
            start_date = now - timedelta(days=30)
        
        # 获取所有活跃租户
        tenants = Tenant.query.filter_by(status=1).all()
        
        total_tenants = len(tenants)
        total_conversations = 0
        total_messages = 0
        total_api_calls = 0
        total_overage = 0
        
        # 汇总所有租户的用量
        for tenant in tenants:
            # 会话数
            conversations = Conversation.query.filter(
                Conversation.tenant_id == tenant.id,
                Conversation.created_at >= start_date
            ).count()
            total_conversations += conversations
            
            # 消息数
            messages = Message.query.join(Conversation).filter(
                Conversation.tenant_id == tenant.id,
                Message.created_at >= start_date
            ).count()
            total_messages += messages
            
            # API调用
            from models.conversation import ApiCall
            api_calls = ApiCall.query.filter(
                ApiCall.tenant_id == tenant.id,
                ApiCall.created_at >= start_date
            ).count()
            total_api_calls += api_calls
            
            # 超额费用
            sub = self.get_tenant_subscription(tenant.id)
            if sub:
                total_overage += float(sub.overage_amount)
        
        return {
            'period': period,
            'start_date': start_date.isoformat(),
            'end_date': now.isoformat(),
            'total_tenants': total_tenants,
            'total_conversations': total_conversations,
            'total_messages': total_messages,
            'total_api_calls': total_api_calls,
            'total_amount': total_overage,
            'tenant_usage': []  # 如果需要详细列表，可以在这里添加
        }
    
    # =====================================
    # 账单管理
    # =====================================
    
    def generate_invoice(self, tenant_id, subscription=None):
        """生成账单"""
        if not subscription:
            subscription = self.get_tenant_subscription(tenant_id)
        
        if not subscription:
            return None
        
        plan = subscription.plan
        
        # 计算周期费用
        if subscription.billing_cycle == 'monthly':
            base_amount = plan.price_monthly
        elif subscription.billing_cycle == 'quarterly':
            base_amount = plan.price_quarterly
        elif subscription.billing_cycle == 'yearly':
            base_amount = plan.price_yearly
        else:
            base_amount = plan.price_monthly
        
        # 构建账单项
        items = [
            {
                'name': f"{plan.name} - {subscription.billing_cycle}",
                'quantity': 1,
                'unit_price': float(base_amount),
                'amount': float(base_amount)
            }
        ]
        
        # 如果有超额费用
        if subscription.overage_amount > 0:
            items.append({
                'name': '超额使用费',
                'quantity': 1,
                'unit_price': float(subscription.overage_amount),
                'amount': float(subscription.overage_amount)
            })
        
        subtotal = float(base_amount) + float(subscription.overage_amount)
        
        # 创建账单
        invoice = Invoice(
            invoice_no=self.generate_invoice_no(),
            tenant_id=tenant_id,
            subscription_id=subscription.id,
            period_start=subscription.start_date,
            period_end=subscription.end_date,
            items=items,
            subtotal=subtotal,
            total=subtotal,
            status='pending'
        )
        
        db.session.add(invoice)
        db.session.commit()
        
        return invoice
    
    def get_tenant_invoices(self, tenant_id, page=1, per_page=20, status=None):
        """获取租户账单列表"""
        query = Invoice.query.filter_by(tenant_id=tenant_id)
        
        if status:
            query = query.filter_by(status=status)
        
        pagination = query.order_by(Invoice.created_at.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        return {
            'items': [inv.to_dict() for inv in pagination.items],
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        }
    
    # =====================================
    # 获取所有租户账单列表（管理员用）
    # =====================================
    
    def get_all_tenants_invoices(self, page=1, per_page=20, status=None):
        """获取所有租户的账单列表"""
        query = Invoice.query
        
        if status:
            query = query.filter_by(status=status)
        
        # 按租户和创建时间排序
        query = query.order_by(Invoice.tenant_id, Invoice.created_at.desc())
        
        pagination = query.paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        # 增强返回数据，添加租户名称
        items = []
        for inv in pagination.items:
            inv_dict = inv.to_dict()
            tenant = db.session.get(Tenant, inv.tenant_id)
            if tenant:
                inv_dict['tenant_name'] = tenant.platform_name
            items.append(inv_dict)
        
        return {
            'items': items,
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        }
    
    def get_invoice(self, invoice_id):
        """获取账单详情"""
        invoice = db.session.get(Invoice, invoice_id)
        if invoice:
            # 添加租户名称
            invoice_dict = invoice.to_dict()
            tenant = db.session.get(Tenant, invoice.tenant_id)
            if tenant:
                invoice_dict['tenant_name'] = tenant.platform_name
            return invoice_dict
        return None
    
    def pay_invoice(self, invoice_id, payment_method='balance'):
        """支付账单"""
        invoice = db.session.get(Invoice, invoice_id)
        if not invoice:
            return None
        
        if invoice.status == 'paid':
            return self.get_invoice(invoice_id)
        
        # 更新账单状态
        invoice.status = 'paid'
        invoice.paid_at = datetime.utcnow()
        invoice.payment_method = payment_method
        invoice.transaction_id = f"TXN{int(datetime.utcnow().timestamp())}"
        
        db.session.commit()
        
        # 支付成功后激活订阅
        self.activate_subscription_by_invoice(invoice_id)
        
        # 重新获取更新后的账单
        return self.get_invoice(invoice_id)
    
    # =====================================
    # 系统统计
    # =====================================
    
    def get_billing_stats(self):
        """获取计费系统统计"""
        # 总收入
        total_revenue = db.session.query(func.sum(Invoice.total))\
            .filter_by(status='paid').scalar() or 0
        
        # 本月收入
        now = datetime.utcnow()
        month_start = datetime(now.year, now.month, 1)
        monthly_revenue = db.session.query(func.sum(Invoice.total))\
            .filter(
                Invoice.status == 'paid',
                Invoice.paid_at >= month_start
            ).scalar() or 0
        
        # 待支付账单
        pending_invoices = Invoice.query.filter_by(status='pending').count()
        
        # 活跃订阅
        active_subscriptions = TenantSubscription.query.filter_by(status='active').count()
        
        return {
            'total_revenue': float(total_revenue),
            'monthly_revenue': float(monthly_revenue),
            'pending_invoices': pending_invoices,
            'active_subscriptions': active_subscriptions
        }
    
    def update_invoice_status(self, invoice_id: int, status: str) -> bool:
        """
        更新账单状态

        Args:
            invoice_id: 账单ID
            status: 状态 (pending, paid, cancelled, refunded)

        Returns:
            是否更新成功
        """
        try:
            invoice = db.session.get(Invoice, invoice_id)
            if not invoice:
                return False

            invoice.status = status
            if status == 'paid':
                invoice.paid_at = datetime.utcnow()

            db.session.commit()
            return True
        except Exception as e:
            db.session.rollback()
            logger.error(f"更新账单状态失败: {str(e)}")
            return False