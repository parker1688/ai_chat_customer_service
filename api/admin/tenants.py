from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from datetime import datetime

from middleware.auth import require_admin
from services.tenant_service import TenantService
from services.stats_service import StatsService
from models.operation_log import OperationLog
from models.role import Role

# 修改：在蓝图定义中添加 url_prefix
bp = Blueprint("admin_tenants", __name__, url_prefix="/api/admin/tenants")

tenant_service = TenantService()
stats_service = StatsService()


# =========================
# 统一响应
# =========================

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


# =========================
# 权限检查
# =========================

def check_permission():
    role = g.admin_role

    if role not in ["super_admin", "business"]:
        raise Exception("permission_denied")


# ===================================
# 1. 租户列表
# ===================================

@bp.route("", methods=["GET"])
@require_admin
@swag_from({"tags": ["Admin Tenants"]})
def list_tenants():
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        search = request.args.get("search")
        status = request.args.get("status")

        # 参数验证
        if page < 1:
            return error("page must be greater than 0", 400)
        if per_page < 1 or per_page > 100:
            return error("per_page must be between 1 and 100", 400)

        # 获取分页对象
        pagination = tenant_service.list(page, per_page, search, status)
        
        # 手动转换分页对象为可序列化的字典
        result = {
            "items": [tenant.to_dict() for tenant in pagination.items],
            "total": pagination.total,
            "page": pagination.page,
            "per_page": pagination.per_page,
            "pages": pagination.pages,
            "has_prev": pagination.has_prev,
            "has_next": pagination.has_next,
            "prev_num": pagination.prev_num,
            "next_num": pagination.next_num
        }

        return success(result)

    except ValueError as e:
        current_app.logger.error(f"参数错误: {str(e)}")
        return error(f"Invalid parameter: {str(e)}", 400)
    except Exception as e:
        current_app.logger.error(f"获取租户列表失败: {str(e)}")
        return error("failed_to_get_tenants", 500)


# ===================================
# 2. 创建租户
# ===================================

@bp.route("", methods=["POST"])
@require_admin
def create_tenant():
    try:
        check_permission()

        data = request.json or {}

        # 验证必要字段
        required_fields = [
            "platform_name", "platform_code", "contact_name", 
            "contact_email", "contact_phone", "start_date", "end_date",
            "username"  # 新增必填字段
        ]
        for field in required_fields:
            if field not in data:
                return error(f"missing required field: {field}", 400)

        # 确保日期字段不为空且有正确格式
        start_date = data.get("start_date")
        end_date = data.get("end_date")
        
        if not start_date:
            return error("start_date is required", 400)
        if not end_date:
            return error("end_date is required", 400)
        
        # 验证日期格式
        try:
            datetime.fromisoformat(start_date.replace('Z', '+00:00'))
            datetime.fromisoformat(end_date.replace('Z', '+00:00'))
        except ValueError:
            return error("Invalid date format. Use ISO format (YYYY-MM-DD)", 400)

        # 验证密码
        if not data.get("password"):
            return error("password is required", 400)
        if len(data.get("password")) < 6:
            return error("password must be at least 6 characters", 400)

        tenant = tenant_service.create(
            data,
            created_by=g.admin_id
        )

        # 记录操作日志
        OperationLog.log(
            g.admin_id,
            "create_tenant",
            "tenant",
            tenant.id,
            {
                "platform_name": tenant.platform_name,
                "platform_code": tenant.platform_code,
                "username": tenant.username,
                "merchant_no": tenant.merchant_no
            }
        )

        return success({
            "tenant_id": tenant.id,
            "app_id": tenant.app_id,
            "app_secret": tenant.app_secret,
            "merchant_no": tenant.merchant_no,
            "api_key": tenant.api_key,
            "username": tenant.username
        })

    except ValueError as e:
        current_app.logger.error(f"参数错误: {str(e)}")
        return error(str(e), 400)
    except Exception as e:
        current_app.logger.error(f"创建租户失败: {str(e)}")
        return error("create_tenant_failed", 500)


# ===================================
# 3. 租户详情
# ===================================

@bp.route("/<int:tenant_id>", methods=["GET"])
@require_admin
def tenant_detail(tenant_id):
    try:
        tenant = tenant_service.get_tenant(tenant_id)

        if not tenant:
            return error("tenant_not_found", 404)

        return success(tenant.to_dict())

    except Exception as e:
        current_app.logger.error(f"获取租户详情失败: {str(e)}")
        return error("get_tenant_failed", 500)


# ===================================
# 4. 更新租户
# ===================================

@bp.route("/<int:tenant_id>", methods=["PUT"])
@require_admin
def update_tenant(tenant_id):
    try:
        check_permission()

        data = request.json or {}

        # 检查租户是否存在
        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        # 不允许更新的字段
        data.pop("app_id", None)
        data.pop("app_secret", None)
        data.pop("merchant_no", None)
        data.pop("created_by", None)
        data.pop("created_at", None)

        updated_tenant = tenant_service.update(tenant_id, data)

        OperationLog.log(
            g.admin_id,
            "update_tenant",
            "tenant",
            tenant_id,
            {k: v for k, v in data.items() if k in ["platform_name", "platform_code", "contact_name", "username", "status"]}
        )

        return success({"success": True})

    except ValueError as e:
        current_app.logger.error(f"参数错误: {str(e)}")
        return error(str(e), 400)
    except Exception as e:
        current_app.logger.error(f"更新租户失败: {str(e)}")
        return error("update_failed", 500)


# ===================================
# 5. 重置API密钥
# ===================================

@bp.route("/<int:tenant_id>/reset-api-key", methods=["POST"])
@require_admin
def reset_api_key(tenant_id):
    try:
        check_permission()

        # 检查租户是否存在
        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        new_api_key = tenant_service.reset_api_key(tenant_id)

        OperationLog.log(
            g.admin_id,
            "reset_api_key",
            "tenant",
            tenant_id,
            {}
        )

        return success({
            "api_key": new_api_key
        })

    except Exception as e:
        current_app.logger.error(f"重置API密钥失败: {str(e)}")
        return error("reset_api_key_failed", 500)


# ===================================
# 6. 重置密码
# ===================================

@bp.route("/<int:tenant_id>/reset-password", methods=["POST"])
@require_admin
def reset_password(tenant_id):
    try:
        check_permission()

        data = request.json or {}
        new_password = data.get("new_password")

        if not new_password:
            return error("new_password is required", 400)
        if len(new_password) < 6:
            return error("password must be at least 6 characters", 400)

        # 检查租户是否存在
        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        tenant_service.update_password(tenant_id, new_password)

        OperationLog.log(
            g.admin_id,
            "reset_password",
            "tenant",
            tenant_id,
            {}
        )

        return success({"success": True})

    except Exception as e:
        current_app.logger.error(f"重置密码失败: {str(e)}")
        return error("reset_password_failed", 500)


# ===================================
# 7. 冻结租户
# ===================================

@bp.route("/<int:tenant_id>/freeze", methods=["POST"])
@require_admin
def freeze_tenant(tenant_id):
    try:
        check_permission()

        # 检查租户是否存在
        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        tenant_service.freeze(tenant_id)

        OperationLog.log(
            g.admin_id,
            "freeze_tenant",
            "tenant",
            tenant_id,
            {}
        )

        return success({"success": True})

    except Exception as e:
        current_app.logger.error(f"冻结租户失败: {str(e)}")
        return error("freeze_failed", 500)


# ===================================
# 8. 解冻租户
# ===================================

@bp.route("/<int:tenant_id>/unfreeze", methods=["POST"])
@require_admin
def unfreeze_tenant(tenant_id):
    try:
        check_permission()

        # 检查租户是否存在
        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        tenant_service.unfreeze(tenant_id)

        OperationLog.log(
            g.admin_id,
            "unfreeze_tenant",
            "tenant",
            tenant_id,
            {}
        )

        return success({"success": True})

    except Exception as e:
        current_app.logger.error(f"解冻租户失败: {str(e)}")
        return error("unfreeze_failed", 500)


# ===================================
# 9. 重置App Secret
# ===================================

@bp.route("/<int:tenant_id>/reset-secret", methods=["POST"])
@require_admin
def reset_secret(tenant_id):
    try:
        check_permission()

        # 检查租户是否存在
        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        new_secret = tenant_service.reset_secret(tenant_id)

        OperationLog.log(
            g.admin_id,
            "reset_secret",
            "tenant",
            tenant_id,
            {}
        )

        return success({
            "app_secret": new_secret
        })

    except Exception as e:
        current_app.logger.error(f"重置密钥失败: {str(e)}")
        return error("reset_secret_failed", 500)


# ===================================
# 10. 删除租户
# ===================================

@bp.route("/<int:tenant_id>", methods=["DELETE"])
@require_admin
def delete_tenant(tenant_id):
    try:
        check_permission()

        # 检查租户是否存在
        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        tenant_service.delete(tenant_id)

        OperationLog.log(
            g.admin_id,
            "delete_tenant",
            "tenant",
            tenant_id,
            {}
        )

        return success({"success": True})

    except Exception as e:
        current_app.logger.error(f"删除租户失败: {str(e)}")
        return error("delete_failed", 500)


# ===================================
# 11. 租户统计
# ===================================

@bp.route("/<int:tenant_id>/stats", methods=["GET"])
@require_admin
def tenant_stats(tenant_id):
    try:
        # 检查租户是否存在
        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        stats = stats_service.get_tenant_stats(tenant_id)

        return success(stats)

    except Exception as e:
        current_app.logger.error(f"获取租户统计失败: {str(e)}")
        return error("stats_failed", 500)


# ===================================
# 12. 获取所有角色
# ===================================

@bp.route("/roles", methods=["GET"])
@require_admin
def get_roles():
    try:
        roles = tenant_service.get_all_roles()
        return success([role.to_dict() for role in roles])
    except Exception as e:
        current_app.logger.error(f"获取角色列表失败: {str(e)}")
        return error("get_roles_failed", 500)


# ===================================
# 批量操作
# ===================================

@bp.route("/batch/freeze", methods=["POST"])
@require_admin
def batch_freeze():
    try:
        ids = request.json.get("tenant_ids", [])

        if not ids:
            return error("tenant_ids is required", 400)

        if len(ids) > 100:
            return error("too many tenant_ids, max 100", 400)

        success_count = 0
        failed_ids = []

        for tenant_id in ids:
            try:
                tenant_service.freeze(tenant_id)
                success_count += 1
            except Exception as e:
                failed_ids.append(tenant_id)
                current_app.logger.error(f"批量冻结租户 {tenant_id} 失败: {str(e)}")

        return success({
            "success_count": success_count,
            "failed_ids": failed_ids,
            "total": len(ids)
        })

    except Exception as e:
        current_app.logger.error(f"批量冻结租户失败: {str(e)}")
        return error("batch_freeze_failed", 500)


# ===================================
# 批量解冻
# ===================================

@bp.route("/batch/unfreeze", methods=["POST"])
@require_admin
def batch_unfreeze():
    try:
        ids = request.json.get("tenant_ids", [])

        if not ids:
            return error("tenant_ids is required", 400)

        if len(ids) > 100:
            return error("too many tenant_ids, max 100", 400)

        success_count = 0
        failed_ids = []

        for tenant_id in ids:
            try:
                tenant_service.unfreeze(tenant_id)
                success_count += 1
            except Exception as e:
                failed_ids.append(tenant_id)
                current_app.logger.error(f"批量解冻租户 {tenant_id} 失败: {str(e)}")

        return success({
            "success_count": success_count,
            "failed_ids": failed_ids,
            "total": len(ids)
        })

    except Exception as e:
        current_app.logger.error(f"批量解冻租户失败: {str(e)}")
        return error("batch_unfreeze_failed", 500)


# ===================================
# 批量删除
# ===================================

@bp.route("/batch/delete", methods=["POST"])
@require_admin
def batch_delete():
    try:
        check_permission()  # 删除操作需要权限检查

        ids = request.json.get("tenant_ids", [])

        if not ids:
            return error("tenant_ids is required", 400)

        if len(ids) > 100:
            return error("too many tenant_ids, max 100", 400)

        success_count = 0
        failed_ids = []

        for tenant_id in ids:
            try:
                tenant_service.delete(tenant_id)
                success_count += 1
            except Exception as e:
                failed_ids.append(tenant_id)
                current_app.logger.error(f"批量删除租户 {tenant_id} 失败: {str(e)}")

        return success({
            "success_count": success_count,
            "failed_ids": failed_ids,
            "total": len(ids)
        })

    except Exception as e:
        current_app.logger.error(f"批量删除租户失败: {str(e)}")
        return error("batch_delete_failed", 500)