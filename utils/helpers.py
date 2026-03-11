import uuid
import json
from datetime import datetime
from typing import Any, Dict
from flask import request


# ==========================================
# request id
# ==========================================

def generate_request_id() -> str:
    return uuid.uuid4().hex


# ==========================================
# 统一响应
# ==========================================

def format_response(code: int = 0, message: str = "success", data: Any = None) -> Dict:

    return {
        "code": code,
        "message": message,
        "data": data
    }


# ==========================================
# 分页
# ==========================================

def paginate(query, page: int, per_page: int):

    total = query.count()

    items = query.offset(
        (page - 1) * per_page
    ).limit(per_page).all()

    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": items
    }


# ==========================================
# 时间解析
# ==========================================

def parse_datetime(dt_str: str):

    try:
        return datetime.fromisoformat(dt_str)
    except Exception:
        return None


# ==========================================
# 敏感信息脱敏
# ==========================================

SENSITIVE_FIELDS = ["password", "token", "app_secret"]


def mask_sensitive(data: Dict):

    masked = {}

    for k, v in data.items():

        if k.lower() in SENSITIVE_FIELDS:
            masked[k] = "***"

        else:
            masked[k] = v

    return masked


# ==========================================
# 成本计算
# ==========================================

MODEL_PRICE = {
    "doubao-lite-32k": 0.0008,
    "doubao-pro-32k": 0.002
}


def calculate_cost(tokens: int, model: str) -> float:

    price = MODEL_PRICE.get(model, 0.001)

    return round(tokens * price / 1000, 6)


# ==========================================
# 获取IP
# ==========================================

def get_client_ip():

    if request.headers.get("X-Forwarded-For"):

        return request.headers.get(
            "X-Forwarded-For"
        ).split(",")[0]

    return request.remote_addr


# ==========================================
# JSON安全解析
# ==========================================

def safe_json_loads(json_str: str):

    try:
        return json.loads(json_str)
    except Exception:
        return {}