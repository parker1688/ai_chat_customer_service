#api/admin/tenants.py
from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from datetime import datetime

from middleware.auth import require_admin
from services.tenant_service import TenantService
from services.stats_service import StatsService
from services.log_service import LogService  # 添加这个导入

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

        if page < 1:
            return error("page must be greater than 0", 400)
        if per_page < 1 or per_page > 100:
            return error("per_page must be between 1 and 100", 400)

        pagination = tenant_service.list(page, per_page, search, status)
        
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

        required_fields = [
            "platform_name", "platform_code", "contact_name", 
            "contact_email", "contact_phone", "start_date", "end_date",
            "username"
        ]
        for field in required_fields:
            if field not in data:
                return error(f"missing required field: {field}", 400)

        start_date = data.get("start_date")
        end_date = data.get("end_date")
        
        if not start_date:
            return error("start_date is required", 400)
        if not end_date:
            return error("end_date is required", 400)
        
        try:
            datetime.fromisoformat(start_date.replace('Z', '+00:00'))
            datetime.fromisoformat(end_date.replace('Z', '+00:00'))
        except ValueError:
            return error("Invalid date format. Use ISO format (YYYY-MM-DD)", 400)

        if not data.get("password"):
            return error("password is required", 400)
        if len(data.get("password")) < 6:
            return error("password must be at least 6 characters", 400)

        tenant = tenant_service.create(data, created_by=g.admin_id)

        # 使用 LogService 记录日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.admin_id,
            module='tenant',
            action='create',
            resource_type='tenant',
            resource_id=tenant.id,
            resource_name=tenant.platform_name,
            description=f'创建租户 {tenant.platform_name}',
            detail={
                "platform_name": tenant.platform_name,
                "platform_code": tenant.platform_code,
                "username": tenant.username,
                "merchant_no": tenant.merchant_no
            },
            request_method='POST',
            request_path=request.path,
            request_id=getattr(g, 'request_id', None)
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

        # 使用 LogService 记录日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.admin_id,
            module='tenant',
            action='update',
            resource_type='tenant',
            resource_id=tenant_id,
            resource_name=tenant.platform_name,
            description=f'更新租户 {tenant.platform_name}',
            detail={k: v for k, v in data.items() if k in ["platform_name", "platform_code", "contact_name", "username", "status"]},
            request_method='PUT',
            request_path=request.path,
            request_id=getattr(g, 'request_id', None)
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

        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        new_api_key = tenant_service.reset_api_key(tenant_id)

        # 使用 LogService 记录日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.admin_id,
            module='tenant',
            action='reset_api_key',
            resource_type='tenant',
            resource_id=tenant_id,
            resource_name=tenant.platform_name,
            description=f'重置租户 {tenant.platform_name} API密钥',
            request_method='POST',
            request_path=request.path,
            request_id=getattr(g, 'request_id', None)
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

        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        tenant_service.update_password(tenant_id, new_password)

        # 使用 LogService 记录日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.admin_id,
            module='tenant',
            action='reset_password',
            resource_type='tenant',
            resource_id=tenant_id,
            resource_name=tenant.platform_name,
            description=f'重置租户 {tenant.platform_name} 密码',
            request_method='POST',
            request_path=request.path,
            request_id=getattr(g, 'request_id', None)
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

        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        tenant_service.freeze(tenant_id)

        # 使用 LogService 记录日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.admin_id,
            module='tenant',
            action='freeze',
            resource_type='tenant',
            resource_id=tenant_id,
            resource_name=tenant.platform_name,
            description=f'冻结租户 {tenant.platform_name}',
            request_method='POST',
            request_path=request.path,
            request_id=getattr(g, 'request_id', None)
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

        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        tenant_service.unfreeze(tenant_id)

        # 使用 LogService 记录日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.admin_id,
            module='tenant',
            action='unfreeze',
            resource_type='tenant',
            resource_id=tenant_id,
            resource_name=tenant.platform_name,
            description=f'解冻租户 {tenant.platform_name}',
            request_method='POST',
            request_path=request.path,
            request_id=getattr(g, 'request_id', None)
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

        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        new_secret = tenant_service.reset_secret(tenant_id)

        # 使用 LogService 记录日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.admin_id,
            module='tenant',
            action='reset_secret',
            resource_type='tenant',
            resource_id=tenant_id,
            resource_name=tenant.platform_name,
            description=f'重置租户 {tenant.platform_name} App Secret',
            request_method='POST',
            request_path=request.path,
            request_id=getattr(g, 'request_id', None)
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

        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        tenant_service.delete(tenant_id)

        # 使用 LogService 记录日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.admin_id,
            module='tenant',
            action='delete',
            resource_type='tenant',
            resource_id=tenant_id,
            resource_name=tenant.platform_name,
            description=f'删除租户 {tenant.platform_name}',
            request_method='DELETE',
            request_path=request.path,
            request_id=getattr(g, 'request_id', None)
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
        tenant = tenant_service.get_tenant(tenant_id)
        if not tenant:
            return error("tenant_not_found", 404)

        stats = stats_service.tenant_stats(tenant_id)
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
                tenant = tenant_service.get_tenant(tenant_id)
                if tenant:
                    tenant_service.freeze(tenant_id)
                    
                    # 记录每个成功冻结的操作日志
                    LogService.log_operation(
                        operator=g.get('admin_username') or g.get('username') or 'system',
                        operator_type='admin',
                        operator_id=g.admin_id,
                        module='tenant',
                        action='freeze',
                        resource_type='tenant',
                        resource_id=tenant_id,
                        resource_name=tenant.platform_name if tenant else str(tenant_id),
                        description=f'批量冻结租户 {tenant_id}',
                        request_method='POST',
                        request_path=request.path,
                        request_id=getattr(g, 'request_id', None)
                    )
                    
                    success_count += 1
                else:
                    failed_ids.append(tenant_id)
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
                tenant = tenant_service.get_tenant(tenant_id)
                if tenant:
                    tenant_service.unfreeze(tenant_id)
                    
                    LogService.log_operation(
                        operator=g.get('admin_username') or g.get('username') or 'system',
                        operator_type='admin',
                        operator_id=g.admin_id,
                        module='tenant',
                        action='unfreeze',
                        resource_type='tenant',
                        resource_id=tenant_id,
                        resource_name=tenant.platform_name if tenant else str(tenant_id),
                        description=f'批量解冻租户 {tenant_id}',
                        request_method='POST',
                        request_path=request.path,
                        request_id=getattr(g, 'request_id', None)
                    )
                    
                    success_count += 1
                else:
                    failed_ids.append(tenant_id)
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
        check_permission()

        ids = request.json.get("tenant_ids", [])

        if not ids:
            return error("tenant_ids is required", 400)
        if len(ids) > 100:
            return error("too many tenant_ids, max 100", 400)

        success_count = 0
        failed_ids = []

        for tenant_id in ids:
            try:
                tenant = tenant_service.get_tenant(tenant_id)
                if tenant:
                    tenant_service.delete(tenant_id)
                    
                    LogService.log_operation(
                        operator=g.get('admin_username') or g.get('username') or 'system',
                        operator_type='admin',
                        operator_id=g.admin_id,
                        module='tenant',
                        action='delete',
                        resource_type='tenant',
                        resource_id=tenant_id,
                        resource_name=tenant.platform_name if tenant else str(tenant_id),
                        description=f'批量删除租户 {tenant_id}',
                        request_method='POST',
                        request_path=request.path,
                        request_id=getattr(g, 'request_id', None)
                    )
                    
                    success_count += 1
                else:
                    failed_ids.append(tenant_id)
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