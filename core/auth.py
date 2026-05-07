import jwt
import datetime
from flask import request, current_app

from extensions import redis_client
from utils.logger import logger

# 默认过期时间（秒），可被 config 中的 JWT_TENANT_EXPIRE / JWT_ADMIN_EXPIRE 覆盖
_DEFAULT_TENANT_EXPIRE = 7200
_DEFAULT_ADMIN_EXPIRE = 28800


class AuthError(Exception):
    pass


def _tenant_expire():
    try:
        return int(current_app.config.get("JWT_TENANT_EXPIRE", _DEFAULT_TENANT_EXPIRE))
    except RuntimeError:
        return _DEFAULT_TENANT_EXPIRE


def _admin_expire():
    try:
        return int(current_app.config.get("JWT_ADMIN_EXPIRE", _DEFAULT_ADMIN_EXPIRE))
    except RuntimeError:
        return _DEFAULT_ADMIN_EXPIRE


# =========================================
# 租户 Token
# =========================================
def generate_token(tenant_id):

    payload = {
        "tenant_id": tenant_id,
        "type": "tenant",
        "exp": datetime.datetime.utcnow() + datetime.timedelta(seconds=_tenant_expire()),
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
        "exp": datetime.datetime.utcnow() + datetime.timedelta(seconds=_admin_expire()),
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
# Admin Token 验证（修复版）
# =========================================
def verify_admin_token(token):

    payload = verify_token(token)

    # 修复：检查 type 为 admin，或者有 role 字段且 type 不是 tenant
    # 兼容两种 token 格式：
    # 1. 新格式：{"type": "admin", "role": "super_admin", ...}
    # 2. 旧格式：{"admin_id": 1, "role": "super_admin", ...} (无 type 字段)
    token_type = payload.get("type")
    role = payload.get("role")
    admin_id = payload.get("admin_id")
    
    # 如果有 admin_id 和 role，认为是有效的 admin token
    if admin_id and role:
        return payload
    
    # 如果有 type 为 admin，也认为是有效的
    if token_type == "admin":
        return payload
    
    # 其他情况认为无效
    raise AuthError("Invalid admin token")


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