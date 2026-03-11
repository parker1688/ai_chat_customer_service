import re
import jsonschema
from datetime import datetime
from typing import Any, Dict


EMAIL_REGEX = r"^[\w\.-]+@[\w\.-]+\.\w+$"
PHONE_REGEX = r"^1[3-9]\d{9}$"
TIME_REGEX = r"^\d{2}:\d{2}$"


def validate_email(email: str) -> bool:
    if not email:
        return False
    return re.match(EMAIL_REGEX, email) is not None


def validate_phone(phone: str) -> bool:
    if not phone:
        return False
    return re.match(PHONE_REGEX, phone) is not None


def validate_date(date_str: str) -> bool:
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
        return True
    except Exception:
        return False


def validate_time(time_str: str) -> bool:

    if not re.match(TIME_REGEX, time_str):
        return False

    h, m = map(int, time_str.split(":"))

    return 0 <= h <= 23 and 0 <= m <= 59


def validate_json(data: Dict, schema: Dict) -> bool:

    try:
        jsonschema.validate(instance=data, schema=schema)
        return True
    except jsonschema.ValidationError:
        return False


# ==========================================
# 租户验证
# ==========================================

class TenantValidator:

    REQUIRED_FIELDS = [
        "platform_name",
        "platform_code",
        "contact_email"
    ]

    @staticmethod
    def validate(data: Dict[str, Any]) -> None:

        for field in TenantValidator.REQUIRED_FIELDS:

            if field not in data:
                raise ValueError(f"{field} required")

        if not validate_email(data["contact_email"]):
            raise ValueError("invalid email")

        if "contact_phone" in data:

            if not validate_phone(data["contact_phone"]):
                raise ValueError("invalid phone")

        if "start_date" in data:

            if not validate_date(data["start_date"]):
                raise ValueError("invalid start_date")

        if "end_date" in data:

            if not validate_date(data["end_date"]):
                raise ValueError("invalid end_date")


# ==========================================
# 客服验证
# ==========================================

class AgentValidator:

    @staticmethod
    def validate(data: Dict[str, Any]) -> None:

        if "name" not in data:
            raise ValueError("agent name required")

        if "active_time_start" in data:

            if not validate_time(data["active_time_start"]):
                raise ValueError("invalid start time")

        if "active_time_end" in data:

            if not validate_time(data["active_time_end"]):
                raise ValueError("invalid end time")