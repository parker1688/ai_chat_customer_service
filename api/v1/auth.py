#ai_chat_customer_service/api/v1/auth.py
from flask import Blueprint, request, current_app
from flasgger import swag_from

from core.auth import (
    generate_token,
    verify_token,
    get_token_from_header
)

from services.tenant_service import TenantService
from extensions import redis_client


bp = Blueprint("v1_auth", __name__, url_prefix="/v1/auth")

tenant_service = TenantService()


# ============================
# 统一响应
# ============================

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


# ============================
# 获取Token
# ============================

@bp.route("/token", methods=["POST"])
@swag_from({
    "tags": ["Auth"],
    "summary": "获取访问令牌",
    "parameters": [
        {
            "name": "body",
            "in": "body",
            "required": True,
            "schema": {
                "type": "object",
                "properties": {
                    "app_id": {"type": "string"},
                    "app_secret": {"type": "string"}
                },
                "required": ["app_id", "app_secret"]
            }
        }
    ],
    "responses": {
        200: {
            "description": "成功",
            "schema": {
                "properties": {
                    "access_token": {"type": "string"},
                    "expire_in": {"type": "integer"},
                    "token_type": {"type": "string"}
                }
            }
        }
    }
})
def token():

    try:

        data = request.json or {}

        app_id = data.get("app_id")
        app_secret = data.get("app_secret")

        if not app_id or not app_secret:
            return error("missing_credentials")

        tenant = tenant_service.verify_credentials(
            app_id,
            app_secret
        )

        if not tenant:
            return error("invalid_credentials")

        token = generate_token(tenant.id)

        current_app.logger.info(
            f"Tenant login success: {tenant.id}"
        )

        return success({
            "access_token": token,
            "expire_in": 7200,
            "token_type": "Bearer"
        })

    except Exception as e:

        current_app.logger.error(f"Auth token error: {e}")

        return error("internal_error", 500)


# ============================
# 刷新Token
# ============================

@bp.route("/refresh", methods=["POST"])
@swag_from({
    "tags": ["Auth"],
    "summary": "刷新Token"
})
def refresh():

    try:

        token = get_token_from_header()

        payload = verify_token(token)

        tenant_id = payload.get("tenant_id")

        new_token = generate_token(tenant_id)

        return success({
            "access_token": new_token,
            "expire_in": 7200
        })

    except Exception as e:

        current_app.logger.error(f"Token refresh error: {e}")

        return error("invalid_token")


# ============================
# 登出
# ============================

@bp.route("/logout", methods=["POST"])
@swag_from({
    "tags": ["Auth"],
    "summary": "登出"
})
def logout():

    try:

        token = get_token_from_header()

        payload = verify_token(token)

        expire = payload.get("exp")

        # 加入黑名单
        redis_client.setex(
            f"jwt:blacklist:{token}",
            expire,
            "1"
        )

        return success()

    except Exception as e:

        current_app.logger.error(f"Logout error: {e}")

        return error("invalid_token")