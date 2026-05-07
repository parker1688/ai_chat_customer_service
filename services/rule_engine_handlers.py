"""
规则引擎处理器
将不同意图拆分为可注册的处理器，便于后续扩展插件化执行链。
"""

from datetime import datetime, timedelta
import time

from core.metrics import (
    record_rule_handler_duration,
    record_rule_handler_fallback,
    record_rule_handler_hit,
)


class BaseRuleHandler:
    def can_handle(self, intent):
        raise NotImplementedError

    def handle(self, context):
        raise NotImplementedError


class ActivityQueryHandler(BaseRuleHandler):
    def can_handle(self, intent):
        return intent == "activity_query"

    def handle(self, context):
        runtime = context["runtime"]
        if not runtime["activity_recommendation_enabled"]:
            return None

        user = context["user"]
        build_activity_recommendation = context["deps"]["build_activity_recommendation"]

        reply = build_activity_recommendation(user)
        reply_suffix = runtime["activity_reply_suffix"]
        if reply_suffix:
            reply = f"{reply}\n{reply_suffix}"
        return reply, "rule_engine", {"intent": "activity_query", "need_human": False}


class HumanTransferHandler(BaseRuleHandler):
    def can_handle(self, intent):
        return intent == "human_transfer"

    def handle(self, context):
        runtime = context["runtime"]
        suffix = runtime["finance_escalate_reply_suffix"]
        text = "已为您转接人工客服，请稍候，客服会尽快接入处理。"
        if suffix:
            text = f"{text}{suffix}"

        return text, "rule_engine_escalated", {
            "intent": "human_transfer",
            "need_human": True,
            "escalate_reason": "manual_request",
        }


class FinancePendingHandler(BaseRuleHandler):
    def can_handle(self, intent):
        return intent in {"recharge_pending", "withdraw_pending"}

    def handle(self, context):
        intent = context["intent"]
        tenant_id = context["tenant_id"]
        user = context["user"]
        content = context["content"]
        runtime = context["runtime"]
        app_config = context["app_config"]
        deps = context["deps"]

        cache_incr_with_ttl = deps["cache_incr_with_ttl"]
        collect_unresolved_records = deps["collect_unresolved_records"]
        extract_order_id = deps["extract_order_id"]

        extra = user.extra_info or {}
        if intent == "recharge_pending":
            records = extra.get("recharge_records") or []
            escalate_minutes = int(app_config.get("FINANCE_RECHARGE_ESCALATE_MINUTES", 10))
        else:
            records = extra.get("withdraw_records") or []
            escalate_minutes = int(app_config.get("FINANCE_WITHDRAW_ESCALATE_MINUTES", 10))

        lookback_minutes = runtime["lookback_minutes"]
        repeat_threshold = runtime["repeat_threshold"]
        identify_max_rounds = runtime["identify_max_rounds"]

        unresolved = collect_unresolved_records(records, lookback_minutes)
        if not unresolved:
            text = (
                f"我暂未查询到最近{lookback_minutes}分钟内未成功的相关订单。"
                "请提供订单号，我可以继续为您核对；如仍有异常我会立即转人工。"
            )
            return text, "rule_engine", {"intent": intent, "need_human": False}

        target_order_id = extract_order_id(content, unresolved)

        if len(unresolved) > 1 and not target_order_id:
            identify_key = f"finance:identify:{tenant_id}:{user.user_id}:{intent}"
            rounds = cache_incr_with_ttl(identify_key, lookback_minutes * 60)
            summary = []
            for idx, item in enumerate(unresolved[:5], 1):
                created_text = item["created_at"].strftime("%H:%M:%S") if item.get("created_at") else "未知时间"
                summary.append(f"{idx}. 订单{item.get('order_id') or '-'} 金额{item.get('amount') or '-'} 状态{item.get('status')} 时间{created_text}")

            if rounds >= identify_max_rounds:
                text = (
                    "检测到近10分钟内有多笔未成功订单，且尚未定位到具体订单。"
                    "我已为您创建工单并转人工客服加急处理，请稍候。"
                )
                escalate_suffix = runtime["finance_escalate_reply_suffix"]
                if escalate_suffix:
                    text = f"{text}{escalate_suffix}"
                return text, "rule_engine_escalated", {
                    "intent": intent,
                    "need_human": True,
                    "escalate_reason": "order_unidentified",
                    "candidate_orders": unresolved[:5],
                }

            ask = "\n".join(summary)
            text = (
                "近10分钟内检测到多笔未成功订单，请您提供订单号（或回复序号）以便我准确核对：\n"
                f"{ask}"
            )
            return text, "rule_engine", {"intent": intent, "need_human": False, "identify_round": rounds}

        if target_order_id:
            target = next((item for item in unresolved if str(item.get("order_id")) == str(target_order_id)), None)
            if target is None:
                text = "您提供的订单号未在最近异常订单中命中，请确认订单号后再发我一次。"
                return text, "rule_engine", {"intent": intent, "need_human": False}
        else:
            target = unresolved[0]
            target_order_id = target.get("order_id")

        repeat_key = f"finance:repeat:{tenant_id}:{user.user_id}:{intent}:{target_order_id or 'unknown'}"
        repeat_count = cache_incr_with_ttl(repeat_key, lookback_minutes * 60)
        if repeat_count >= repeat_threshold:
            text = (
                f"订单{target_order_id or ''} 已连续咨询 {repeat_count} 次未解决。"
                "我已创建工单并转人工客服跟进，请稍候。"
            )
            escalate_suffix = runtime["finance_escalate_reply_suffix"]
            if escalate_suffix:
                text = f"{text}{escalate_suffix}"
            return text, "rule_engine_escalated", {
                "intent": intent,
                "need_human": True,
                "escalate_reason": "repeat_threshold",
                "order": target,
                "repeat_count": repeat_count,
            }

        created_at = target.get("created_at")
        elapsed_minutes = int((datetime.utcnow() - created_at).total_seconds() / 60) if created_at else 0
        eta = (created_at + timedelta(minutes=escalate_minutes)).strftime("%H:%M:%S") if created_at else "-"

        if target.get("status") in {"failed", "error", "rejected", "cancelled"}:
            text = (
                f"订单{target_order_id or ''} 当前状态为 {target.get('status')}。"
                "我已为您创建工单并转人工客服核查失败原因与后续处理。"
            )
            escalate_suffix = runtime["finance_escalate_reply_suffix"]
            if escalate_suffix:
                text = f"{text}{escalate_suffix}"
            return text, "rule_engine_escalated", {
                "intent": intent,
                "need_human": True,
                "escalate_reason": "failed_status",
                "order": target,
            }

        if elapsed_minutes >= escalate_minutes:
            text = (
                f"订单{target_order_id or ''} 已等待 {elapsed_minutes} 分钟，超过 {escalate_minutes} 分钟阈值。"
                "我已为您创建工单并转人工客服加急处理。"
            )
            escalate_suffix = runtime["finance_escalate_reply_suffix"]
            if escalate_suffix:
                text = f"{text}{escalate_suffix}"
            return text, "rule_engine_escalated", {
                "intent": intent,
                "need_human": True,
                "escalate_reason": "timeout",
                "order": target,
            }

        text = (
            f"订单{target_order_id or ''} 当前状态为 {target.get('status')}，尚在处理窗口内。"
            f"预计最晚 {eta} 前完成，请您稍后查看。"
            "若超过该时间仍未到账，我会立即为您升级人工处理。"
        )
        in_progress_suffix = runtime["finance_in_progress_reply_suffix"]
        if in_progress_suffix:
            text = f"{text}{in_progress_suffix}"
        return text, "rule_engine", {
            "intent": intent,
            "need_human": False,
            "order": target,
        }


def run_rule_handlers(intent, context, handlers):
    tenant_id = context.get("tenant_id")
    for handler in handlers:
        if handler.can_handle(intent):
            start = time.time()
            result = handler.handle(context)
            duration = time.time() - start
            record_rule_handler_duration(tenant_id, handler.__class__.__name__, intent, duration)
            result_source = result[1] if result else "none"
            record_rule_handler_hit(tenant_id, handler.__class__.__name__, intent, result_source)
            if result and isinstance(result, tuple) and len(result) == 3:
                text, source, meta = result
                meta = meta or {}
                meta.setdefault("handler_name", handler.__class__.__name__)
                result = (text, source, meta)
            return result
    return None


HANDLER_REGISTRY = {
    "human_transfer": HumanTransferHandler,
    "activity_query": ActivityQueryHandler,
    "finance_pending": FinancePendingHandler,
}

DEFAULT_HANDLER_ORDER = ["human_transfer", "activity_query", "finance_pending"]


def sanitize_handler_order(handler_names=None, tenant_id=None):
    names = handler_names or DEFAULT_HANDLER_ORDER
    resolved = []
    invalid = []
    fallback_reasons = []
    seen = set()

    for raw in names:
        name = str(raw or "").strip().lower()
        if not name:
            continue
        if name in seen:
            continue
        seen.add(name)
        if name in HANDLER_REGISTRY:
            resolved.append(name)
        else:
            invalid.append(name)

    if not resolved:
        resolved = list(DEFAULT_HANDLER_ORDER)
        record_rule_handler_fallback(tenant_id, "all_invalid")
        fallback_reasons.append("all_invalid")

    if invalid:
        record_rule_handler_fallback(tenant_id, "invalid_handler_names")
        fallback_reasons.append("invalid_handler_names")

    # 资金问题是核心能力，确保处理器始终在链路中。
    if "finance_pending" not in resolved:
        resolved.append("finance_pending")
        record_rule_handler_fallback(tenant_id, "force_finance_pending")
        fallback_reasons.append("force_finance_pending")

    return resolved, invalid, fallback_reasons


def build_handler_chain(handler_names=None, tenant_id=None):
    names, invalid, fallback_reasons = sanitize_handler_order(handler_names, tenant_id=tenant_id)
    chain = []
    for name in names:
        handler_cls = HANDLER_REGISTRY.get(name)
        if handler_cls is not None:
            chain.append(handler_cls())
    if not chain:
        chain = [HumanTransferHandler(), ActivityQueryHandler(), FinancePendingHandler()]
        names = list(DEFAULT_HANDLER_ORDER)
        invalid = []
        fallback_reasons = ["fallback_default_chain"]
    return chain, names, invalid, fallback_reasons
