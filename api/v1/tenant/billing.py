"""
租户账单管理API
"""
from flask import Blueprint, request, g, jsonify
from datetime import datetime, timedelta
from extensions import db
from models import Tenant, Invoice, Subscription, Plan
from middleware.auth import require_auth

bp = Blueprint("tenant_billing", __name__, url_prefix="/api/v1/tenant/billing")


def success(data=None):
    return jsonify({
        "code": 0,
        "message": "success",
        "data": data or {}
    })


def error(message, code=400):
    return jsonify({
        "code": code,
        "message": message
    }), code


@bp.route("/invoices", methods=["GET"])
@require_auth
def get_invoices():
    """获取租户账单列表"""
    try:
        tenant_id = g.tenant_id
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        status = request.args.get("status")

        query = Invoice.query.filter_by(tenant_id=tenant_id)
        if status:
            query = query.filter_by(status=status)

        pagination = query.order_by(Invoice.created_at.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )

        return success({
            "items": [inv.to_dict() for inv in pagination.items],
            "total": pagination.total,
            "page": page,
            "per_page": per_page,
            "pages": pagination.pages
        })

    except Exception as e:
        return error(str(e), 500)


@bp.route("/quota", methods=["GET"])
@require_auth
def get_quota():
    """获取租户配额信息"""
    try:
        tenant_id = g.tenant_id
        tenant = db.session.get(Tenant, tenant_id)

        # 获取今日已用量
        today = datetime.utcnow().date()
        from models import Conversation
        today_used = Conversation.query.filter(
            Conversation.tenant_id == tenant_id,
            Conversation.created_at >= today
        ).count()

        # 获取订阅信息
        subscription = Subscription.query.filter_by(
            tenant_id=tenant_id,
            status='active'
        ).first()

        plan = db.session.get(Plan, subscription.plan_id) if subscription else None

        return success({
            "used": today_used,
            "total": tenant.daily_quota,
            "balance": float(tenant.balance) if tenant.balance else 0,
            "plan_name": plan.name if plan else "免费版",
            "plan_type": tenant.plan_type,
            "expire_date": subscription.end_date.isoformat() if subscription and subscription.end_date else None
        })

    except Exception as e:
        return error(str(e), 500)


@bp.route("/invoices/<int:invoice_id>", methods=["GET"])
@require_auth
def get_invoice_detail(invoice_id):
    """获取账单详情"""
    try:
        tenant_id = g.tenant_id
        invoice = Invoice.query.filter_by(
            id=invoice_id,
            tenant_id=tenant_id
        ).first()

        if not invoice:
            return error("invoice_not_found", 404)

        return success(invoice.to_dict())

    except Exception as e:
        return error(str(e), 500)


@bp.route("/invoices/<int:invoice_id>/pay", methods=["POST"])
@require_auth
def pay_invoice(invoice_id):
    """支付账单"""
    try:
        tenant_id = g.tenant_id
        invoice = Invoice.query.filter_by(
            id=invoice_id,
            tenant_id=tenant_id
        ).first()

        if not invoice:
            return error("invoice_not_found", 404)

        if invoice.status == 'paid':
            return error("invoice_already_paid", 400)

        # 这里实现支付逻辑
        invoice.status = 'paid'
        invoice.paid_at = datetime.utcnow()
        db.session.commit()

        return success({"paid": True})

    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


@bp.route("/plans", methods=["GET"])
@require_auth
def get_plans():
    """获取套餐列表"""
    try:
        plans = Plan.query.filter_by(is_active=True).all()
        return success([plan.to_dict() for plan in plans])

    except Exception as e:
        return error(str(e), 500)


@bp.route("/subscription", methods=["GET"])
@require_auth
def get_subscription():
    """获取当前订阅"""
    try:
        tenant_id = g.tenant_id
        subscription = Subscription.query.filter_by(
            tenant_id=tenant_id,
            status='active'
        ).first()

        if not subscription:
            return success({
                "has_subscription": False
            })

        return success(subscription.to_dict())

    except Exception as e:
        return error(str(e), 500)