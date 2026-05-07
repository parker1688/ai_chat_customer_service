"""
租户策略服务
统一处理租户策略读取、类型转换和默认值回退。
"""

import json
import time

from flask import current_app, has_app_context
from sqlalchemy import or_

from extensions import redis_client
from models.tenant import TenantConfig


class TenantStrategyService:
    DEFAULT_STRATEGY = {
        "finance_repeat_inquiry_threshold": 3,
        "finance_identify_max_rounds": 3,
        "finance_multi_order_lookback_minutes": 10,
        "finance_recharge_keywords": "充值,充钱,入金,上分",
        "finance_withdraw_keywords": "提现,提款,出金,下分",
        "finance_pending_keywords": "未到账,没到账,不到账,没到",
        "finance_activity_keywords": "活动,优惠,福利,返利,彩金,促销",
    }

    CUSTOM_KEY_PREFIX = "strategy_custom:"
    CACHE_TTL_SECONDS = 60

    def __init__(self):
        self._local_cache = {}

    def _cache_enabled(self):
        if has_app_context() and current_app.config.get("TESTING"):
            return False
        return True

    def _cache_ttl(self):
        if has_app_context():
            return int(current_app.config.get("TENANT_STRATEGY_CACHE_TTL", self.CACHE_TTL_SECONDS))
        return self.CACHE_TTL_SECONDS

    def _cache_key(self, tenant_id):
        return f"tenant:strategy:{tenant_id}:bundle"

    def _get_cached_bundle(self, tenant_id):
        if not self._cache_enabled() or not tenant_id:
            return None

        key = self._cache_key(tenant_id)
        now = int(time.time())

        try:
            if redis_client:
                raw = redis_client.get(key)
                if raw:
                    return json.loads(raw)
        except Exception:
            pass

        record = self._local_cache.get(key)
        if record and record.get("expire_at", 0) > now:
            return record.get("data")
        if record and record.get("expire_at", 0) <= now:
            self._local_cache.pop(key, None)
        return None

    def _set_cached_bundle(self, tenant_id, bundle):
        if not self._cache_enabled() or not tenant_id:
            return

        key = self._cache_key(tenant_id)
        ttl = self._cache_ttl()
        now = int(time.time())

        try:
            if redis_client:
                redis_client.setex(key, ttl, json.dumps(bundle, ensure_ascii=False))
                return
        except Exception:
            pass

        self._local_cache[key] = {
            "data": bundle,
            "expire_at": now + ttl,
        }

    def invalidate_tenant(self, tenant_id):
        if not tenant_id:
            return

        key = self._cache_key(tenant_id)
        self._local_cache.pop(key, None)

        try:
            if redis_client:
                redis_client.delete(key)
        except Exception:
            pass

    def _load_bundle_from_db(self, tenant_id):
        if not tenant_id:
            return {
                "fixed": {},
                "custom": {},
            }

        rows = (
            TenantConfig.query
            .filter_by(tenant_id=tenant_id)
            .filter(
                or_(
                    TenantConfig.config_key.in_(list(self.DEFAULT_STRATEGY.keys())),
                    TenantConfig.config_key.like(f"{self.CUSTOM_KEY_PREFIX}%"),
                )
            )
            .all()
        )

        fixed = {}
        custom = {}
        for row in rows:
            key = row.config_key or ""
            value = row.config_value
            if key in self.DEFAULT_STRATEGY:
                fixed[key] = value
                continue
            if key.startswith(self.CUSTOM_KEY_PREFIX):
                name = key[len(self.CUSTOM_KEY_PREFIX):]
                if name:
                    custom[name] = (value or "").strip()

        return {
            "fixed": fixed,
            "custom": custom,
        }

    def _get_bundle(self, tenant_id):
        if not tenant_id:
            return {
                "fixed": {},
                "custom": {},
            }

        cached = self._get_cached_bundle(tenant_id)
        if cached is not None:
            return cached

        bundle = self._load_bundle_from_db(tenant_id)
        self._set_cached_bundle(tenant_id, bundle)
        return bundle

    def get_config_value(self, tenant_id, key):
        if not tenant_id:
            return self.DEFAULT_STRATEGY[key]

        bundle = self._get_bundle(tenant_id)
        value = (bundle.get("fixed") or {}).get(key)
        if value is None:
            return self.DEFAULT_STRATEGY[key]
        return value

    def get_int(self, tenant_id, key, default):
        if tenant_id:
            bundle = self._get_bundle(tenant_id)
            raw = (bundle.get("fixed") or {}).get(key)
        else:
            raw = None
        if raw in (None, ""):
            return int(default)
        try:
            return int(raw)
        except (TypeError, ValueError):
            return int(default)

    def get_custom_strategy_map(self, tenant_id):
        if not tenant_id:
            return {}
        bundle = self._get_bundle(tenant_id)
        return dict(bundle.get("custom") or {})

    def _parse_csv_keywords(self, raw, fallback):
        if raw is None:
            return fallback
        parts = [item.strip().lower() for item in str(raw).split(",") if item.strip()]
        return parts or fallback

    def build_intent_keywords(self, tenant_id, app_config):
        defaults = {
            "recharge": self._parse_csv_keywords(
                app_config.get("FINANCE_RECHARGE_KEYWORDS", "充值,充钱,入金,上分"),
                ["充值", "充钱", "入金", "上分"],
            ),
            "withdraw": self._parse_csv_keywords(
                app_config.get("FINANCE_WITHDRAW_KEYWORDS", "提现,提款,出金,下分"),
                ["提现", "提款", "出金", "下分"],
            ),
            "pending": self._parse_csv_keywords(
                app_config.get("FINANCE_PENDING_KEYWORDS", "未到账,没到账,不到账,没到"),
                ["未到账", "没到账", "不到账", "没到"],
            ),
            "activity": self._parse_csv_keywords(
                app_config.get("FINANCE_ACTIVITY_KEYWORDS", "活动,优惠,福利,返利,彩金,促销"),
                ["活动", "优惠", "福利", "返利", "彩金", "促销"],
            ),
        }

        if not tenant_id:
            return defaults

        bundle = self._get_bundle(tenant_id)
        fixed = bundle.get("fixed") or {}
        tenant_overrides = {
            "recharge": fixed.get("finance_recharge_keywords"),
            "withdraw": fixed.get("finance_withdraw_keywords"),
            "pending": fixed.get("finance_pending_keywords"),
            "activity": fixed.get("finance_activity_keywords"),
        }

        result = {}
        for key, fallback in defaults.items():
            result[key] = self._parse_csv_keywords(tenant_overrides.get(key), fallback)
        return result
