"""
策略执行编排服务
统一处理规则引擎运行时所需的开关、阈值和话术后缀决策。
"""


class StrategyOrchestrator:
    def __init__(self, tenant_strategy_service):
        self.tenant_strategy_service = tenant_strategy_service

    @staticmethod
    def _parse_bool(value, default=False):
        if value is None:
            return default
        return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}

    def get_intent_keywords(self, tenant_id, app_config):
        return self.tenant_strategy_service.build_intent_keywords(tenant_id, app_config)

    @staticmethod
    def _parse_csv(raw, fallback):
        if raw is None:
            return fallback
        parts = [item.strip().lower() for item in str(raw).split(",") if item.strip()]
        return parts or fallback

    def build_runtime(self, tenant_id, app_config):
        custom = self.tenant_strategy_service.get_custom_strategy_map(tenant_id)
        human_transfer_keywords = self._parse_csv(
            custom.get("human_transfer_keywords") or app_config.get("HUMAN_TRANSFER_KEYWORDS", "人工,客服,投诉,转接,真人,人工服务"),
            ["人工", "客服", "投诉", "转接", "真人", "人工服务"],
        )
        handler_order = self._parse_csv(
            custom.get("rule_handler_order") or app_config.get("RULE_ENGINE_HANDLER_ORDER", "human_transfer,activity_query,finance_pending"),
            ["human_transfer", "activity_query", "finance_pending"],
        )

        return {
            "custom": custom,
            "finance_rule_engine_enabled": self._parse_bool(
                custom.get("finance_rule_engine_enabled", "true"),
                default=True,
            ),
            "activity_recommendation_enabled": self._parse_bool(
                custom.get("activity_recommendation_enabled", "true"),
                default=True,
            ),
            "lookback_minutes": self.tenant_strategy_service.get_int(
                tenant_id,
                "finance_multi_order_lookback_minutes",
                app_config.get("FINANCE_MULTI_ORDER_LOOKBACK_MINUTES", 10),
            ),
            "repeat_threshold": self.tenant_strategy_service.get_int(
                tenant_id,
                "finance_repeat_inquiry_threshold",
                app_config.get("FINANCE_REPEAT_INQUIRY_THRESHOLD", 3),
            ),
            "identify_max_rounds": self.tenant_strategy_service.get_int(
                tenant_id,
                "finance_identify_max_rounds",
                app_config.get("FINANCE_IDENTIFY_MAX_ROUNDS", 3),
            ),
            "activity_reply_suffix": custom.get("activity_reply_suffix") or "",
            "finance_escalate_reply_suffix": custom.get("finance_escalate_reply_suffix") or "",
            "finance_in_progress_reply_suffix": custom.get("finance_in_progress_reply_suffix") or "",
            "human_transfer_keywords": human_transfer_keywords,
            "handler_order": handler_order,
        }
