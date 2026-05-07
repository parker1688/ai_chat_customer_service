from flask import Blueprint, jsonify, g, request
import re

from middleware.auth import require_admin_or_tenant
from extensions import db
from models.tenant import Tenant, TenantConfig
from models.operation_log import OperationLog
from services.tenant_strategy_service import TenantStrategyService


bp = Blueprint("admin_tenant_strategy", __name__, url_prefix="/api/admin/tenant-strategy")
tenant_strategy_service = TenantStrategyService()


DEFAULT_STRATEGY = TenantStrategyService.DEFAULT_STRATEGY


INT_KEYS = {
    "finance_repeat_inquiry_threshold",
    "finance_identify_max_rounds",
    "finance_multi_order_lookback_minutes",
}


KEYWORD_KEYS = {
    "finance_recharge_keywords",
    "finance_withdraw_keywords",
    "finance_pending_keywords",
    "finance_activity_keywords",
}


CUSTOM_KEY_PREFIX = "strategy_custom:"
CUSTOM_KEY_PATTERN = re.compile(r"^[a-zA-Z][a-zA-Z0-9_.-]{1,63}$")


CUSTOM_STRATEGY_TEMPLATES = [
    {
        "id": "rule_switches",
        "name": "规则开关",
        "description": "控制资金规则引擎与活动推荐规则是否启用",
        "items": [
            {"key": "finance_rule_engine_enabled", "value": "true", "description": "资金规则总开关"},
            {"key": "activity_recommendation_enabled", "value": "true", "description": "活动推荐规则开关"},
        ],
    },
    {
        "id": "finance_reply_suffix",
        "name": "资金话术后缀",
        "description": "升级或处理中回复追加租户提示语",
        "items": [
            {"key": "finance_escalate_reply_suffix", "value": "【请保持电话畅通】", "description": "升级回复后缀"},
            {"key": "finance_in_progress_reply_suffix", "value": "【如需加急可回复人工】", "description": "处理中回复后缀"},
        ],
    },
    {
        "id": "activity_reply_suffix",
        "name": "活动话术后缀",
        "description": "活动推荐回复追加租户营销文案",
        "items": [
            {"key": "activity_reply_suffix", "value": "【活动名额有限，建议尽快参与】", "description": "活动回复后缀"},
        ],
    },
]


def success(data=None):
    return jsonify({
        "code": 0,
        "message": "success",
        "data": data or {},
    })


def error(message, code=400):
    return jsonify({
        "code": code,
        "message": message,
    }), code


def _resolve_tenant_id():
    if getattr(g, "user_type", None) == "tenant":
        return getattr(g, "tenant_id", None), None

    tenant_id_raw = request.args.get("tenant_id")
    if request.method == "PUT":
        body = request.get_json(silent=True) or {}
        tenant_id_raw = body.get("tenant_id", tenant_id_raw)

    if tenant_id_raw in (None, ""):
        return None, error("tenant_id_required_for_admin", 400)

    try:
        tenant_id = int(tenant_id_raw)
    except (TypeError, ValueError):
        return None, error("invalid_tenant_id", 400)

    return tenant_id, None


def _ensure_tenant_exists(tenant_id):
    tenant = db.session.get(Tenant, tenant_id)
    if not tenant:
        return None, error("tenant_not_found", 404)
    return tenant, None


def _get_config_value(tenant_id, key):
    return tenant_strategy_service.get_config_value(tenant_id, key)


def _normalize_payload(data):
    normalized = {}

    for key in DEFAULT_STRATEGY:
        if key not in data:
            continue

        value = data.get(key)

        if key in INT_KEYS:
            try:
                normalized[key] = int(value)
            except (TypeError, ValueError):
                raise ValueError(f"invalid_value_for_{key}")
            continue

        if key in KEYWORD_KEYS:
            parts = [item.strip() for item in str(value or "").split(",") if item.strip()]
            if not parts:
                raise ValueError(f"invalid_value_for_{key}")
            normalized[key] = ",".join(parts)

    return normalized


def _get_custom_items(tenant_id):
    items = (
        TenantConfig.query
        .filter_by(tenant_id=tenant_id)
        .filter(TenantConfig.config_key.like(f"{CUSTOM_KEY_PREFIX}%"))
        .all()
    )
    result = []
    for item in items:
        key = item.config_key[len(CUSTOM_KEY_PREFIX):]
        if key:
            result.append({"key": key, "value": item.config_value or ""})
    result.sort(key=lambda x: x["key"])
    return result


def _normalize_custom_items(data):
    items = data.get("custom_strategies")
    if items is None:
        return None
    if not isinstance(items, list):
        raise ValueError("invalid_custom_strategies")

    normalized = []
    seen = set()
    for row in items:
        if not isinstance(row, dict):
            raise ValueError("invalid_custom_strategy_item")
        key = str(row.get("key") or "").strip()
        value = str(row.get("value") or "").strip()

        if not key or not value:
            raise ValueError("invalid_custom_strategy_item")
        if not CUSTOM_KEY_PATTERN.match(key):
            raise ValueError("invalid_custom_strategy_key")
        if key in DEFAULT_STRATEGY:
            raise ValueError("custom_strategy_key_conflict")
        if key in seen:
            raise ValueError("duplicate_custom_strategy_key")

        seen.add(key)
        normalized.append({"key": key, "value": value})

    return normalized


def _sync_custom_items(tenant_id, items):
    if items is None:
        return

    existing = (
        TenantConfig.query
        .filter_by(tenant_id=tenant_id)
        .filter(TenantConfig.config_key.like(f"{CUSTOM_KEY_PREFIX}%"))
        .all()
    )
    existing_map = {item.config_key: item for item in existing}
    target_keys = set()

    for row in items:
        full_key = f"{CUSTOM_KEY_PREFIX}{row['key']}"
        target_keys.add(full_key)
        if full_key in existing_map:
            existing_map[full_key].config_value = row["value"]
        else:
            db.session.add(TenantConfig(
                tenant_id=tenant_id,
                config_key=full_key,
                config_value=row["value"],
            ))

    for key, cfg in existing_map.items():
        if key not in target_keys:
            db.session.delete(cfg)


@bp.route("", methods=["GET"])
@require_admin_or_tenant
def get_tenant_strategy():
    tenant_id, err = _resolve_tenant_id()
    if err is not None:
        return err

    _, err = _ensure_tenant_exists(tenant_id)
    if err is not None:
        return err

    data = {}
    for key in DEFAULT_STRATEGY:
        data[key] = _get_config_value(tenant_id, key)

    return success({
        "tenant_id": tenant_id,
        "viewer_type": getattr(g, "user_type", "unknown"),
        "strategy": data,
        "custom_strategies": _get_custom_items(tenant_id),
    })


@bp.route("", methods=["PUT"])
@require_admin_or_tenant
def update_tenant_strategy():
    tenant_id, err = _resolve_tenant_id()
    if err is not None:
        return err

    _, err = _ensure_tenant_exists(tenant_id)
    if err is not None:
        return err

    data = request.get_json(silent=True) or {}

    try:
        updates = _normalize_payload(data)
        custom_items = _normalize_custom_items(data)
    except ValueError as exc:
        return error(str(exc), 400)

    if not updates and custom_items is None:
        return error("no_valid_fields", 400)

    before_fixed = {key: _get_config_value(tenant_id, key) for key in DEFAULT_STRATEGY}
    before_custom_map = {item["key"]: item["value"] for item in _get_custom_items(tenant_id)}

    for key, value in updates.items():
        cfg = TenantConfig.query.filter_by(tenant_id=tenant_id, config_key=key).first()
        if cfg:
            cfg.config_value = str(value)
        else:
            db.session.add(TenantConfig(tenant_id=tenant_id, config_key=key, config_value=str(value)))

    _sync_custom_items(tenant_id, custom_items)

    result = {}
    for key in DEFAULT_STRATEGY:
        result[key] = _get_config_value(tenant_id, key)

    after_custom_items = _get_custom_items(tenant_id)
    after_custom_map = {item["key"]: item["value"] for item in after_custom_items}

    fixed_changed = {}
    for key in updates.keys():
        old_val = before_fixed.get(key)
        new_val = result.get(key)
        if str(old_val) != str(new_val):
            fixed_changed[key] = {"old": old_val, "new": new_val}

    custom_added = []
    custom_updated = []
    custom_deleted = []
    for key, value in after_custom_map.items():
        if key not in before_custom_map:
            custom_added.append({"key": key, "value": value})
        elif str(before_custom_map.get(key)) != str(value):
            custom_updated.append({"key": key, "old": before_custom_map.get(key), "new": value})
    for key, value in before_custom_map.items():
        if key not in after_custom_map:
            custom_deleted.append({"key": key, "old": value})

    operator_type = getattr(g, "user_type", "unknown")
    if operator_type == "admin":
        operator_id = int(getattr(g, "admin_id", 0) or 0)
        operator_name = str(getattr(g, "admin_username", "admin") or "admin")
    else:
        operator_id = int(getattr(g, "tenant_id", 0) or 0)
        operator_name = str((getattr(getattr(g, "tenant", None), "platform_name", None) or "tenant"))

    log = OperationLog(
        operator=operator_name,
        operator_type=operator_type,
        operator_id=operator_id,
        module="tenant_strategy",
        action="update",
        resource_type="tenant",
        resource_id=tenant_id,
        resource_name=f"tenant:{tenant_id}",
        description="更新租户策略配置",
        detail={
            "fixed_changed": fixed_changed,
            "custom_added": custom_added,
            "custom_updated": custom_updated,
            "custom_deleted": custom_deleted,
            "updated_fixed_keys": list(updates.keys()),
            "custom_items_provided": custom_items is not None,
        },
        status="success",
        request_method=request.method,
        request_path=request.path,
        request_id=getattr(g, "request_id", None),
        ip_address=request.remote_addr,
        user_agent=request.headers.get("User-Agent"),
    )
    db.session.add(log)
    db.session.flush()
    db.session.commit()
    tenant_strategy_service.invalidate_tenant(tenant_id)

    return success({
        "tenant_id": tenant_id,
        "viewer_type": getattr(g, "user_type", "unknown"),
        "strategy": result,
        "custom_strategies": after_custom_items,
        "updated_keys": list(updates.keys()),
        "audit_log_id": log.id,
    })


@bp.route("/templates", methods=["GET"])
@require_admin_or_tenant
def get_tenant_strategy_templates():
    return success({
        "viewer_type": getattr(g, "user_type", "unknown"),
        "templates": CUSTOM_STRATEGY_TEMPLATES,
    })
