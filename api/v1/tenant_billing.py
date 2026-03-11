"""
租户账单管理API
租户只能查看自己租户的账单信息
"""
from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from middleware.auth import require_auth
from services.billing_service import BillingService

bp = Blueprint("tenant_billing", __name__, url_prefix="/api/v1/tenant/billing")
billing_service = BillingService()


def success(data=None):
    return {
        "code": 0,
        "message": "success",
        "data": data or {}
    }


def error(message, code=400):
    return {
        "code": code,
        "message": message
    }


@bp.route("/usage", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Billing"],
    "summary": "获取租户用量统计"
})
def get_usage():
    """
    租户获取自己的用量统计
    """
    try:
        tenant_id = g.tenant_id
        period = request.args.get("period", "month")

        usage = billing_service.get_tenant_usage(tenant_id, period)
        if not usage:
            return success({
                "tenant_id": tenant_id,
                "period": period,
                "usage": {},
                "overage_amount": 0
            })
        return success(usage)

    except Exception as e:
        current_app.logger.error(f"获取租户用量统计失败: {str(e)}")
        return error("get_usage_failed", 500)


@bp.route("/invoices", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Billing"],
    "summary": "获取租户账单列表"
})
def get_invoices():
    """
    租户获取自己的账单列表
    """
    try:
        tenant_id = g.tenant_id
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        status = request.args.get("status")

        result = billing_service.get_tenant_invoices(tenant_id, page, per_page, status)
        return success(result)

    except Exception as e:
        current_app.logger.error(f"获取租户账单列表失败: {str(e)}")
        return error("get_invoices_failed", 500)


@bp.route("/invoices/<int:invoice_id>", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Billing"],
    "summary": "获取租户账单详情"
})
def get_invoice(invoice_id):
    """
    租户获取自己的账单详情
    """
    try:
        tenant_id = g.tenant_id
        
        invoice = billing_service.get_invoice(invoice_id)
        if not invoice:
            return error("invoice_not_found", 404)
        
        # 检查账单是否属于该租户
        if invoice.get('tenant_id') != tenant_id:
            return error("invoice_not_found", 404)

        return success(invoice)

    except Exception as e:
        current_app.logger.error(f"获取租户账单详情失败: {str(e)}")
        return error("get_invoice_failed", 500)


@bp.route("/invoices/<int:invoice_id>/pay", methods=["POST"])
@require_auth
@swag_from({
    "tags": ["Tenant Billing"],
    "summary": "支付租户账单"
})
def pay_invoice(invoice_id):
    """
    租户支付自己的账单
    """
    try:
        tenant_id = g.tenant_id
        
        # 先获取账单信息检查权限
        invoice = billing_service.get_invoice(invoice_id)
        if not invoice:
            return error("invoice_not_found", 404)
        
        # 检查账单是否属于该租户
        if invoice.get('tenant_id') != tenant_id:
            return error("invoice_not_found", 404)
        
        data = request.json or {}
        payment_method = data.get("payment_method", "balance")
        
        invoice = billing_service.pay_invoice(invoice_id, payment_method)
        if not invoice:
            return error("pay_invoice_failed", 500)
        return success(invoice)

    except Exception as e:
        current_app.logger.error(f"支付租户账单失败: {str(e)}")
        return error("pay_invoice_failed", 500)


@bp.route("/plans", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Billing"],
    "summary": "获取套餐列表"
})
def get_plans():
    """
    租户获取所有可用套餐
    """
    try:
        plans = billing_service.get_all_plans(active_only=True)
        return success([p.to_dict() for p in plans])

    except Exception as e:
        current_app.logger.error(f"获取套餐列表失败: {str(e)}")
        return error("get_plans_failed", 500)


@bp.route("/subscription", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Billing"],
    "summary": "获取租户当前订阅"
})
def get_subscription():
    """
    租户获取自己的当前订阅
    """
    try:
        tenant_id = g.tenant_id
        subscription = billing_service.get_tenant_subscription(tenant_id)
        
        if not subscription:
            return success({
                "tenant_id": tenant_id,
                "plan_id": None,
                "plan_name": "无订阅",
                "status": "none"
            })
            
        return success(subscription.to_dict())

    except Exception as e:
        current_app.logger.error(f"获取租户订阅失败: {str(e)}")
        return error("get_subscription_failed", 500)


@bp.route("/subscription", methods=["POST"])
@require_auth
@swag_from({
    "tags": ["Tenant Billing"],
    "summary": "创建/升级租户订阅"
})
def create_subscription():
    """
    租户创建或升级自己的订阅
    """
    try:
        tenant_id = g.tenant_id
        data = request.json or {}
        
        plan_id = data.get("plan_id")
        billing_cycle = data.get("billing_cycle", "monthly")
        auto_renew = data.get("auto_renew", True)

        if not plan_id:
            return error("plan_id is required", 400)

        subscription = billing_service.create_subscription(
            tenant_id, plan_id, billing_cycle, auto_renew
        )
        if not subscription:
            return error("create_subscription_failed", 500)

        return success(subscription.to_dict())

    except Exception as e:
        current_app.logger.error(f"创建租户订阅失败: {str(e)}")
        return error("create_subscription_failed", 500)


@bp.route("/subscription/cancel", methods=["POST"])
@require_auth
@swag_from({
    "tags": ["Tenant Billing"],
    "summary": "取消租户订阅"
})
def cancel_subscription():
    """
    租户取消自己的订阅
    """
    try:
        tenant_id = g.tenant_id
        
        success = billing_service.cancel_subscription(tenant_id)
        if not success:
            return error("subscription_not_found", 404)
            
        return success({"cancelled": True})

    except Exception as e:
        current_app.logger.error(f"取消租户订阅失败: {str(e)}")
        return error("cancel_subscription_failed", 500)