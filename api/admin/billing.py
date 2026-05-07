from flask import Blueprint, request, g, current_app, send_file
from flasgger import swag_from
from middleware.auth import require_admin, require_auth  # 导入两种认证
from services.billing_service import BillingService
from extensions import db
from models.tenant import Tenant
from datetime import datetime, timedelta
import os

bp = Blueprint("admin_billing", __name__, url_prefix="/api/admin/billing")
billing_service = BillingService()


def success(data=None):
    return {
        "code": 0,
        "message": "success",
        "data": data if data is not None else {}
    }


def error(message, code=400):
    return {
        "code": code,
        "message": message
    }


# =====================================
# 套餐管理 - 租户只能查看，管理员可以增删改
# =====================================

@bp.route("/plans", methods=["GET"])
@require_admin
def get_plans():
    """获取所有套餐 - 管理员和租户都可查看"""
    try:
        active_only = request.args.get("active_only", "true").lower() == "true"
        plans = billing_service.get_all_plans(active_only)
        # 确保返回数组
        result = [p.to_dict() for p in plans] if plans else []
        return success(result)
    except Exception as e:
        current_app.logger.error(f"获取套餐失败: {str(e)}")
        return success([])


@bp.route("/plans/<int:plan_id>", methods=["GET"])
@require_admin  # 只有管理员可以查看套餐详情
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "获取套餐详情"
})
def get_plan(plan_id):
    """获取套餐详情 - 管理员和租户都可查看"""
    try:
        plan = billing_service.get_plan(plan_id)
        if not plan:
            return error("plan_not_found", 404)
        return success(plan.to_dict())
    except Exception as e:
        current_app.logger.error(f"获取套餐详情失败: {str(e)}")
        return error("get_plan_failed", 500)


@bp.route("/plans", methods=["POST"])
@require_admin  # 只有管理员可以创建
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "创建套餐"
})
def create_plan():
    """创建套餐 - 仅管理员"""
    try:
        data = request.json or {}
        plan = billing_service.create_plan(data)
        return success(plan.to_dict())
    except Exception as e:
        current_app.logger.error(f"创建套餐失败: {str(e)}")
        return error("create_plan_failed", 500)


@bp.route("/plans/<int:plan_id>", methods=["PUT"])
@require_admin  # 只有管理员可以更新
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "更新套餐"
})
def update_plan(plan_id):
    """更新套餐 - 仅管理员"""
    try:
        data = request.json or {}
        plan = billing_service.update_plan(plan_id, data)
        if not plan:
            return error("plan_not_found", 404)
        return success(plan.to_dict())
    except Exception as e:
        current_app.logger.error(f"更新套餐失败: {str(e)}")
        return error("update_plan_failed", 500)


@bp.route("/plans/<int:plan_id>", methods=["DELETE"])
@require_admin  # 只有管理员可以删除
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "删除套餐"
})
def delete_plan(plan_id):
    """删除套餐 - 仅管理员"""
    try:
        success = billing_service.delete_plan(plan_id)
        if not success:
            return error("plan_not_found", 404)
        return success({"deleted": True})
    except Exception as e:
        current_app.logger.error(f"删除套餐失败: {str(e)}")
        return error("delete_plan_failed", 500)


# =====================================
# 租户订阅 - 租户只能看自己的，管理员可以管理所有
# =====================================

@bp.route("/tenant/<int:tenant_id>/subscription", methods=["GET"])
@require_auth  # 租户和管理员都可以查看
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "获取租户订阅"
})
def get_tenant_subscription(tenant_id):
    """获取租户当前订阅 - 管理员可查看任何租户，租户只能看自己"""
    try:
        # 权限检查：如果是租户，只能看自己的订阅
        if hasattr(g, 'user_type') and g.user_type == 'tenant' and g.tenant_id != tenant_id:
            return error("permission_denied", 403)
            
        subscription = billing_service.get_tenant_subscription(tenant_id)
        if not subscription:
            # 如果没有订阅，返回默认信息
            tenant = db.session.get(Tenant, tenant_id)
            if not tenant:
                return error("tenant_not_found", 404)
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


@bp.route("/tenant/<int:tenant_id>/subscription", methods=["POST"])
@require_admin  # 只有管理员可以创建订阅
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "创建租户订阅"
})
def create_subscription(tenant_id):
    """创建租户订阅 - 仅管理员"""
    try:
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
        current_app.logger.error(f"创建订阅失败: {str(e)}")
        return error("create_subscription_failed", 500)


@bp.route("/tenant/<int:tenant_id>/subscription/cancel", methods=["POST"])
@require_admin  # 只有管理员可以取消订阅
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "取消租户订阅"
})
def cancel_subscription(tenant_id):
    """取消租户订阅 - 仅管理员"""
    try:
        success = billing_service.cancel_subscription(tenant_id)
        if not success:
            return error("subscription_not_found", 404)
        return success({"cancelled": True})
    except Exception as e:
        current_app.logger.error(f"取消订阅失败: {str(e)}")
        return error("cancel_subscription_failed", 500)


@bp.route("/tenant/<int:tenant_id>/subscription/renew", methods=["POST"])
@require_admin  # 只有管理员可以续费
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "续费租户订阅"
})
def renew_subscription(tenant_id):
    """续费租户订阅 - 仅管理员"""
    try:
        subscription = billing_service.renew_subscription(tenant_id)
        if not subscription:
            return error("subscription_not_found", 404)
        return success(subscription.to_dict())
    except Exception as e:
        current_app.logger.error(f"续费订阅失败: {str(e)}")
        return error("renew_subscription_failed", 500)


# =====================================
# 用量统计 - 管理员专用
# =====================================

@bp.route("/usage", methods=["GET"])
@require_admin  # 只有管理员可以查看用量统计
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "获取用量统计"
})
def get_usage():
    """获取用量统计 - 仅管理员可用"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        period = request.args.get("period", "month")

        if tenant_id:
            # 管理员查看指定租户
            usage = billing_service.get_tenant_usage(tenant_id, period)
            if not usage:
                return success({
                    "tenant_id": tenant_id,
                    "period": period,
                    "usage": {},
                    "overage_amount": 0
                })
            return success(usage)
        else:
            # 管理员查看所有租户的汇总数据
            all_usage = billing_service.get_all_tenants_usage(period)
            return success(all_usage)
            
    except Exception as e:
        current_app.logger.error(f"获取用量统计失败: {str(e)}")
        return error("get_usage_failed", 500)


# =====================================
# 账单管理 - 管理员专用
# =====================================

@bp.route("/invoices", methods=["GET"])
@require_admin  # 只有管理员可以查看账单列表
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "获取账单列表"
})
def get_invoices():
    """获取账单列表 - 仅管理员可用"""
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        tenant_id = request.args.get("tenant_id", type=int)
        status = request.args.get("status")

        if tenant_id:
            # 管理员查看指定租户
            result = billing_service.get_tenant_invoices(tenant_id, page, per_page, status)
        else:
            # 管理员查看所有租户的账单
            result = billing_service.get_all_tenants_invoices(page, per_page, status)
        
        return success(result)
    except Exception as e:
        current_app.logger.error(f"获取账单列表失败: {str(e)}")
        return error("get_invoices_failed", 500)


@bp.route("/invoices/<int:invoice_id>", methods=["GET"])
@require_admin  # 只有管理员可以查看账单详情
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "获取账单详情"
})
def get_invoice(invoice_id):
    """获取账单详情 - 仅管理员"""
    try:
        invoice = billing_service.get_invoice(invoice_id)
        if not invoice:
            return error("invoice_not_found", 404)
        
        return success(invoice)
    except Exception as e:
        current_app.logger.error(f"获取账单详情失败: {str(e)}")
        return error("get_invoice_failed", 500)


@bp.route("/invoices/<int:invoice_id>/pay", methods=["POST"])
@require_admin  # 只有管理员可以支付账单
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "支付账单"
})
def pay_invoice(invoice_id):
    """支付账单 - 仅管理员"""
    try:
        invoice = billing_service.get_invoice(invoice_id)
        if not invoice:
            return error("invoice_not_found", 404)
        
        data = request.json or {}
        payment_method = data.get("payment_method", "balance")
        
        invoice = billing_service.pay_invoice(invoice_id, payment_method)
        if not invoice:
            return error("pay_invoice_failed", 500)
        return success(invoice)
    except Exception as e:
        current_app.logger.error(f"支付账单失败: {str(e)}")
        return error("pay_invoice_failed", 500)


@bp.route("/invoices/<int:invoice_id>/download", methods=["GET"])
@require_admin  # 只有管理员可以下载发票
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "下载发票"
})
def download_invoice(invoice_id):
    """下载发票 - 仅管理员"""
    try:
        invoice = billing_service.get_invoice(invoice_id)
        if not invoice:
            return error("invoice_not_found", 404)

        # 这里应该生成PDF文件
        # 暂时返回模拟文件
        return send_file(
            "static/invoice_sample.pdf",
            as_attachment=True,
            download_name=f"invoice_{invoice.get('invoice_no', invoice_id)}.pdf"
        )
    except Exception as e:
        current_app.logger.error(f"下载发票失败: {str(e)}")
        return error("download_invoice_failed", 500)


# =====================================
# 系统统计 - 管理员专用
# =====================================

@bp.route("/stats", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Billing"],
    "summary": "获取计费系统统计"
})
def get_billing_stats():
    """获取计费系统统计 - 仅管理员"""
    try:
        stats = billing_service.get_billing_stats()
        return success(stats)
    except Exception as e:
        current_app.logger.error(f"获取计费统计失败: {str(e)}")
        return error("get_billing_stats_failed", 500)