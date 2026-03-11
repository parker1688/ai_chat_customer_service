from functools import wraps
from flask import g, jsonify

from services.tenant_service import TenantService

tenant_service = TenantService()


def require_quota(f):

    @wraps(f)
    def wrapper(*args, **kwargs):

        tenant_id = getattr(g, "tenant_id", None)

        if not tenant_id:
            return jsonify({"code":403,"message":"tenant_missing"}),403

        allowed = tenant_service.check_quota(tenant_id)

        if not allowed:
            return jsonify({
                "code":403,
                "message":"quota_exceeded"
            }),403

        return f(*args, **kwargs)

    return wrapper