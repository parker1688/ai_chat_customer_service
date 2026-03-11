import jwt
import datetime
from flask import request, current_app

from extensions import redis_client
from utils.logger import logger


TENANT_EXPIRE = 7200
ADMIN_EXPIRE = 28800


class AuthError(Exception):
    pass


# =========================================
# 租户 Token
# =========================================
def generate_token(tenant_id):

    payload = {
        "tenant_id": tenant_id,
        "type": "tenant",
        "exp": datetime.datetime.utcnow() + datetime.timedelta(seconds=TENANT_EXPIRE),
        "iat": datetime.datetime.utcnow()
    }

    token = jwt.encode(
        payload,
        current_app.config["JWT_SECRET_KEY"],
        algorithm="HS256"
    )

    return token


# =========================================
# 管理员 Token
# =========================================
def generate_admin_token(admin_id, role="super_admin"):

    payload = {
        "admin_id": admin_id,
        "type": "admin",
        "role": role,
        "exp": datetime.datetime.utcnow() + datetime.timedelta(seconds=ADMIN_EXPIRE),
        "iat": datetime.datetime.utcnow()
    }

    token = jwt.encode(
        payload,
        current_app.config["JWT_SECRET_KEY"],
        algorithm="HS256"
    )

    return token


# =========================================
# Token 验证
# =========================================
def verify_token(token):

    try:

        # 黑名单检测（增加异常保护）
        try:
            if redis_client:
                if redis_client.get(f"token_blacklist:{token}"):
                    raise AuthError("Token revoked")
        except Exception as e:
            logger.warning(f"Redis blacklist check failed: {e}")

        payload = jwt.decode(
            token,
            current_app.config["JWT_SECRET_KEY"],
            algorithms=["HS256"]
        )

        return payload

    except jwt.ExpiredSignatureError:
        raise AuthError("Token expired")

    except jwt.InvalidTokenError:
        raise AuthError("Invalid token")


# =========================================
# Admin Token 验证
# =========================================
def verify_admin_token(token):

    payload = verify_token(token)

    if payload.get("type") != "admin" and payload.get("role") is None:
        raise AuthError("Invalid admin token")

    return payload


# =========================================
# 从 Header 获取 Token
# =========================================
def get_token_from_header():

    auth_header = request.headers.get("Authorization")

    if not auth_header:
        raise AuthError("Missing Authorization header")

    parts = auth_header.split()

    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise AuthError("Invalid Authorization header")

    return parts[1]


# =========================================
# Token 拉黑
# =========================================
def blacklist_token(token):

    try:

        redis_client.setex(
            f"token_blacklist:{token}",
            86400,
            "1"
        )

        logger.info("Token blacklisted")

    except Exception as e:

        logger.warning(f"Redis blacklist failed: {e}")