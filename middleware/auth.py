# middleware/auth.py
from functools import wraps
from flask import request, g, jsonify
from core.auth import verify_token, verify_admin_token
from core.rate_limit import check_layered_rate_limit
from services.tenant_service import TenantService

tenant_service = TenantService()


def _auth_error(message, code=401):
    return jsonify({"code": code, "message": message}), code


def _rate_limit_error(retry_after=1):
    response = jsonify(
        {
            "code": 429,
            "message": "rate_limited",
            "data": {"retry_after": retry_after},
        }
    )
    response.status_code = 429
    response.headers["Retry-After"] = str(max(1, int(retry_after)))
    return response


def _check_tenant_endpoint_rate_limit(tenant_id):
    endpoint_name = request.endpoint or request.path
    allowed, retry_after = check_layered_rate_limit(
        tenant_id=tenant_id,
        endpoint=endpoint_name,
    )
    if not allowed:
        return _rate_limit_error(retry_after)
    return None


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
            return _auth_error("missing_token")

        try:

            data = verify_token(token)

            tenant_id = data.get("tenant_id")

            tenant = tenant_service.get_tenant(tenant_id)

            if not tenant:
                return _auth_error("tenant_not_found")

            g.tenant_id = tenant_id
            g.tenant = tenant
            g.merchant_no = tenant.merchant_no
            g.user_type = "tenant"

            rate_limit_error = _check_tenant_endpoint_rate_limit(tenant_id)
            if rate_limit_error is not None:
                return rate_limit_error

        except Exception:

            return _auth_error("invalid_token")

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
            return _auth_error("missing_token")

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

        except Exception:

            return _auth_error("invalid_token")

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
            return _auth_error("missing_token")

        try:

            data = verify_token(token)

            tenant_id = data.get("tenant_id")

            tenant = tenant_service.get_tenant(tenant_id)

            if not tenant:
                return _auth_error("tenant_not_found")

            g.tenant_id = tenant_id
            g.tenant = tenant
            g.merchant_no = tenant.merchant_no
            g.user_type = "tenant"

            rate_limit_error = _check_tenant_endpoint_rate_limit(tenant_id)
            if rate_limit_error is not None:
                return rate_limit_error

        except Exception:

            return _auth_error("invalid_token")

        return f(*args, **kwargs)

    return wrapper


def require_admin_or_tenant(f):
    """允许管理员或租户访问同一个接口。"""

    @wraps(f)
    def wrapper(*args, **kwargs):
        token = _get_token()

        if not token:
            return _auth_error("missing_token")

        # 先尝试管理员 token
        try:
            admin_data = verify_admin_token(token)
            g.admin_id = admin_data.get("admin_id")
            g.admin_role = admin_data.get("role")
            g.admin_username = admin_data.get("username")
            g.user_type = "admin"
            return f(*args, **kwargs)
        except Exception:
            pass

        # 再尝试租户 token
        try:
            tenant_data = verify_token(token)
            tenant_id = tenant_data.get("tenant_id")
            tenant = tenant_service.get_tenant(tenant_id)

            if not tenant:
                return _auth_error("tenant_not_found")

            g.tenant_id = tenant_id
            g.tenant = tenant
            g.merchant_no = tenant.merchant_no
            g.user_type = "tenant"

            rate_limit_error = _check_tenant_endpoint_rate_limit(tenant_id)
            if rate_limit_error is not None:
                return rate_limit_error

            return f(*args, **kwargs)
        except Exception:
            return _auth_error("invalid_token")

    return wrapper


# =========================================
# 客服认证
# =========================================
def require_agent_auth(f):
    """
    客服认证装饰器
    """
    from services.agent_service import AgentService
    agent_service = AgentService()

    @wraps(f)
    def wrapper(*args, **kwargs):

        token = _get_token()

        if not token:
            return _auth_error("missing_token")

        try:

            data = verify_token(token)

            # 客服 token 应该包含 agent_id
            agent_id = data.get("agent_id")
            tenant_id = data.get("tenant_id")

            if not agent_id:
                return _auth_error("invalid_token")

            # 验证客服是否存在且状态正常
            agent = agent_service.get_agent(agent_id)
            if not agent or agent.status != 1:
                return _auth_error("invalid_token")

            g.agent_id = agent_id
            g.tenant_id = tenant_id or agent.tenant_id
            g.user_type = "agent"
            g.agent_info = agent

            rate_limit_error = _check_tenant_endpoint_rate_limit(g.tenant_id)
            if rate_limit_error is not None:
                return rate_limit_error

        except Exception:
            return _auth_error("invalid_token")

        return f(*args, **kwargs)

    return wrapper


def require_agent_auth_with_permission(permission_code):
    """
    带权限检查的客服认证
    """
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            # 先做客服认证
            auth_result = require_agent_auth(lambda: None)()
            if auth_result is not None:
                return auth_result

            # 权限检查（如果需要）
            if permission_code:
                permissions = getattr(g, "agent_permissions", set())
                if permission_code not in permissions:
                    return jsonify({
                        "code": 403,
                        "message": "permission_denied",
                        "data": {"required": permission_code}
                    }), 403

            return f(*args, **kwargs)
        return wrapper
    return decorator