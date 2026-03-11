import secrets
from typing import Dict
from werkzeug.security import generate_password_hash, check_password_hash
from itsdangerous import URLSafeSerializer

SECRET_KEY = "change-this-secret"


# ==========================================
# 密码哈希
# ==========================================

def hash_password(password: str) -> str:

    return generate_password_hash(password)


def verify_password(password: str, password_hash: str) -> bool:

    return check_password_hash(password_hash, password)


# ==========================================
# 随机字符串
# ==========================================

def generate_random_string(length: int = 32) -> str:

    return secrets.token_hex(length // 2)


# ==========================================
# Token加密
# ==========================================

serializer = URLSafeSerializer(SECRET_KEY)


def encrypt_token(data: Dict) -> str:

    return serializer.dumps(data)


def decrypt_token(token: str):

    try:
        return serializer.loads(token)
    except Exception:
        return None