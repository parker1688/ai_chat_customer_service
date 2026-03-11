# middleware/auth.py
from functools import wraps
from flask import request, g, jsonify
from core.auth import verify_token, verify_admin_token
from services.tenant_service import TenantService

tenant_service = TenantService()


def _get_token():
    auth = request.headers.get("Authorization")

    if not auth:
        return None

    parts = auth.split()

    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None

    return parts[1]


# =========================================
# 通用认证（兼容旧代码）
# =========================================
def require_auth(f):
    """
    默认租户认证
    兼容旧代码 require_auth
    """

    @wraps(f)
    def wrapper(*args, **kwargs):

        token = _get_token()

        if not token:
            return jsonify({"code": 401, "message": "missing_token"}), 401

        try:

            data = verify_token(token)

            tenant_id = data.get("tenant_id")

            tenant = tenant_service.get_tenant(tenant_id)

            if not tenant:
                return jsonify({"code": 401, "message": "tenant_not_found"}), 401

            g.tenant_id = tenant_id
            g.tenant = tenant
            g.merchant_no = tenant.merchant_no
            g.user_type = "tenant"

        except Exception as e:

            return jsonify({
                "code": 401,
                "message": str(e)
            }), 401

        return f(*args, **kwargs)

    return wrapper


# =========================================
# 管理员认证
# =========================================
def require_admin(f):

    @wraps(f)
    def wrapper(*args, **kwargs):

        token = _get_token()

        if not token:
            return jsonify({"code": 401, "message": "missing_token"}), 401

        try:

            data = verify_admin_token(token)

            g.admin_id = data.get("admin_id")
            g.admin_role = data.get("role")
            g.admin_username = data.get("username")
            g.user_type = "admin"

            # 延迟导入，避免循环导入
            from api.admin.me import get_admin_permissions
            
            # 预加载当前管理员的权限列表，供后续权限检查使用
            g.admin_permissions = set(get_admin_permissions(g.admin_role))

        except Exception as e:

            return jsonify({
                "code": 401,
                "message": str(e)
            }), 401

        return f(*args, **kwargs)

    return wrapper


def require_permission(permission_code):
    """
    按权限码检查管理员权限
    使用方式:

        @bp.route("/xxx")
        @require_permission("system:configure")
        def update_config():
            ...
    """

    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            # 先做管理员认证
            auth_result = require_admin(lambda: None)()
            # require_admin 返回 None 表示认证通过并继续执行
            # 如果返回了响应对象，则直接返回该响应
            if auth_result is not None:
                return auth_result

            permissions = getattr(g, "admin_permissions", set())
            if permission_code not in permissions:
                return jsonify({
                    "code": 403,
                    "message": "permission_denied",
                    "data": {
                        "required": permission_code
                    }
                }), 403

            return f(*args, **kwargs)

        return wrapper

    return decorator


# =========================================
# 租户认证
# =========================================
def require_tenant(f):

    @wraps(f)
    def wrapper(*args, **kwargs):

        token = _get_token()

        if not token:
            return jsonify({"code": 401, "message": "missing_token"}), 401

        try:

            data = verify_token(token)

            tenant_id = data.get("tenant_id")

            tenant = tenant_service.get_tenant(tenant_id)

            if not tenant:
                return jsonify({"code": 401, "message": "tenant_not_found"}), 401

            g.tenant_id = tenant_id
            g.tenant = tenant
            g.merchant_no = tenant.merchant_no
            g.user_type = "tenant"

        except Exception as e:

            return jsonify({
                "code": 401,
                "message": str(e)
            }), 401

        return f(*args, **kwargs)

    return wrapper