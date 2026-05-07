"""
用户聊天API
重构版本：添加用户认证层，支持API Key和Token
"""
from flask import Blueprint, request, jsonify, g, current_app
from datetime import datetime, timedelta
import hashlib
import json
import re
import time
import uuid

from middleware.auth import require_auth
from middleware.user_auth import verify_conversation_token, verify_user_api, optional_user_auth
from services.chat_admin_service import ChatAdminService
from services.ai_router import chat as ai_chat
from services.knowledge_service import KnowledgeService
from services.llm_service import LLMService
from services.agent_service import AgentService
from services.tenant_strategy_service import TenantStrategyService
from services.strategy_orchestrator import StrategyOrchestrator
from services.rule_engine_handlers import (
    build_handler_chain,
    run_rule_handlers,
)
from core.metrics import record_chat_source
from extensions import db, redis_client
from models import Conversation, Message, UserToken

bp = Blueprint("user_chat_v1", __name__, url_prefix="/api/v1/chat")
chat_admin_service = ChatAdminService()
knowledge_service = KnowledgeService()
llm_service = LLMService()
tenant_strategy_service = TenantStrategyService()
strategy_orchestrator = StrategyOrchestrator(tenant_strategy_service)
_LOCAL_COUNTER_CACHE = {}


def success(data=None):
    return jsonify({
        "code": 0,
        "message": "success",
        "data": data or {}
    })


def error(message, code=400):
    return jsonify({
        "code": code,
        "message": message
    }), code


def _write_welcome_messages(conversation_id, tenant_id, agent):
    """把欢迎语合并为一条 combined 消息写入消息表。"""
    import json
    from models.message import WelcomeMessage
    welcomes = WelcomeMessage.query.filter_by(
        tenant_id=tenant_id,
        is_active=True
    ).order_by(WelcomeMessage.sort_order.asc()).all()
    if not welcomes:
        return []
    # 固定展示顺序：图片 → 文字 → 链接
    _order = {'image': 0, 'text': 1, 'url': 2}
    welcomes_sorted = sorted(welcomes, key=lambda w: _order.get(w.message_type or 'text', 1))
    items = [{'type': w.message_type or 'text', 'content': w.content} for w in welcomes_sorted]
    msg = Message(
        conversation_id=conversation_id,
        direction='agent',
        sender_id='system',
        sender_name=(agent.nickname if agent else None) or '客服',
        sender_avatar=agent.avatar if agent else None,
        content=json.dumps(items, ensure_ascii=False),
        content_type='combined'
    )
    db.session.add(msg)
    return welcomes


def _maybe_send_welcome_for_token(user_token, tenant_id, agent):
    """按 token 去重发送欢迎语：每个 token 最多发送一次。"""
    if not user_token or not user_token.should_send_welcome():
        return False
    welcomes = _write_welcome_messages(user_token.conversation_id, tenant_id, agent)
    user_token.mark_welcome_sent()
    if welcomes:
        db.session.commit()
    return bool(welcomes)


def _cleanup_user_messages_older_than(tenant_id, user_openid, days=10):
    """仅保留用户最近 N 天消息，删除更早历史。"""
    cutoff = datetime.utcnow() - timedelta(days=days)
    conv_ids = [
        c.id for c in Conversation.query.filter(
            Conversation.tenant_id == tenant_id,
            Conversation.user_id == user_openid
        ).all()
    ]
    if not conv_ids:
        return 0
    deleted = Message.query.filter(
        Message.conversation_id.in_(conv_ids),
        Message.created_at < cutoff
    ).delete(synchronize_session=False)
    if deleted:
        db.session.commit()
    return deleted


def _consolidate_user_conversations(tenant_id, user_openid):
    """将同租户同用户的多会话归并到最新会话，保持单一会话ID。"""
    conversations = Conversation.query.filter(
        Conversation.tenant_id == tenant_id,
        Conversation.user_id == user_openid
    ).order_by(Conversation.id.desc()).all()

    if len(conversations) <= 1:
        return conversations[0] if conversations else None

    latest = conversations[0]
    old_ids = [c.id for c in conversations[1:]]

    # 迁移消息和 token 到最新会话
    Message.query.filter(Message.conversation_id.in_(old_ids)).update(
        {Message.conversation_id: latest.id},
        synchronize_session=False
    )
    UserToken.query.filter(UserToken.conversation_id.in_(old_ids)).update(
        {UserToken.conversation_id: latest.id},
        synchronize_session=False
    )

    # 尝试迁移学习样本（该模块在部分环境可能未启用）
    try:
        from models.learning_sample import LearningSample
        LearningSample.query.filter(LearningSample.conversation_id.in_(old_ids)).update(
            {LearningSample.conversation_id: latest.id},
            synchronize_session=False
        )
    except Exception:
        pass

    # 重算聚合字段
    latest.last_message_time = db.session.query(db.func.max(Message.created_at)).filter(
        Message.conversation_id == latest.id
    ).scalar()
    latest.message_count = Message.query.filter_by(conversation_id=latest.id).count()
    latest.status = 'active' if latest.status in ('active', 'offline', 'pending') else latest.status

    last_msg = Message.query.filter_by(conversation_id=latest.id).order_by(Message.created_at.desc(), Message.id.desc()).first()
    if last_msg:
        latest.last_message = last_msg.content

    # 删除旧会话记录（消息/token 已迁移）
    Conversation.query.filter(Conversation.id.in_(old_ids)).delete(synchronize_session=False)
    db.session.commit()
    return latest


def _generate_session_id(tenant_id, user_id):
    raw = f"{tenant_id}:{user_id}:{uuid.uuid4()}"
    return hashlib.md5(raw.encode()).hexdigest()


def _generate_conversation_id():
    return int(time.time() * 1000000)


def _build_external_context(user):
    """构建租户侧同步过来的业务上下文，供AI回答参考。"""
    extra = user.extra_info or {}
    return {
        "user_id": user.user_id,
        "total_recharge": float(user.total_recharge or 0),
        "total_withdraw": float(user.total_withdraw or 0),
        "game_level": user.game_level,
        "game_server": user.game_server,
        "activities": extra.get("activities") or extra.get("activity_configs") or [],
        "recharge_records": extra.get("recharge_records") or [],
        "withdraw_records": extra.get("withdraw_records") or [],
        "game_records": extra.get("game_records") or [],
    }


def _cache_incr_with_ttl(key, ttl_seconds):
    now = int(time.time())

    try:
        if redis_client:
            value = redis_client.incr(key)
            if value == 1:
                redis_client.expire(key, ttl_seconds)
            return int(value)
    except Exception:
        pass

    record = _LOCAL_COUNTER_CACHE.get(key)
    if not record or record.get("expires_at", 0) <= now:
        record = {"value": 0, "expires_at": now + ttl_seconds}
    record["value"] += 1
    _LOCAL_COUNTER_CACHE[key] = record
    return record["value"]


def _parse_dt(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00").replace(" ", "T"))
        if parsed.tzinfo is not None:
            return parsed.astimezone().replace(tzinfo=None)
        return parsed
    except Exception:
        return None


def _detect_intent(content, runtime=None):
    text = (content or "").lower()
    tenant_id = getattr(g, "tenant_id", None)
    runtime = runtime or strategy_orchestrator.build_runtime(tenant_id, current_app.config)
    keyword_sets = strategy_orchestrator.get_intent_keywords(tenant_id, current_app.config)
    recharge_keywords = keyword_sets["recharge"]
    withdraw_keywords = keyword_sets["withdraw"]
    pending_keywords = keyword_sets["pending"]
    activity_keywords = keyword_sets["activity"]
    human_transfer_keywords = runtime["human_transfer_keywords"]

    has_pending = any(k in text for k in pending_keywords)
    has_recharge = any(k in text for k in recharge_keywords)
    has_withdraw = any(k in text for k in withdraw_keywords)
    has_activity = any(k in text for k in activity_keywords)
    has_human_transfer = any(k in text for k in human_transfer_keywords)

    if has_human_transfer:
        return "human_transfer"

    if has_recharge and has_pending:
        return "recharge_pending"
    if has_withdraw and has_pending:
        return "withdraw_pending"
    if has_activity:
        return "activity_query"
    return None


def _extract_order_id(content, records):
    text = content or ""
    patterns = [
        r"(?:订单号|订单|单号|order[_\s-]?id)[:：\s#-]*([A-Za-z0-9_-]{4,64})",
        r"\b([A-Za-z]{1,4}\d{4,32})\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(1)

    for item in records:
        oid = str(item.get("order_id") or "").strip()
        if oid and oid in text:
            return oid
    return None


def _collect_unresolved_records(records, lookback_minutes):
    now = datetime.utcnow()
    unresolved = []
    success_status = {"success", "succeeded", "paid", "completed", "done"}

    for item in records or []:
        status = str(item.get("status") or "pending").strip().lower()
        if status in success_status:
            continue

        order_id = str(item.get("order_id") or item.get("id") or item.get("trade_no") or "").strip()
        created_at = _parse_dt(item.get("created_at") or item.get("create_time") or item.get("time") or item.get("apply_time"))
        if created_at and (now - created_at) > timedelta(minutes=lookback_minutes):
            continue

        unresolved.append({
            "order_id": order_id,
            "status": status or "pending",
            "amount": item.get("amount") or item.get("money") or item.get("value"),
            "created_at": created_at,
            "raw": item,
        })

    unresolved.sort(key=lambda x: x.get("created_at") or datetime.min, reverse=True)
    return unresolved


def _build_activity_recommendation(user):
    now = datetime.utcnow()
    extra = user.extra_info or {}
    activities = extra.get("activities") or extra.get("activity_configs") or []
    if not activities:
        return "当前未查询到可推荐的活动，您可以稍后再试，或让我为您转人工客服查看最新活动。"

    user_tags = set((user.tags or []) + (user.profile or {}).get("tags", []))
    recommendations = []

    for activity in activities:
        name = activity.get("name") or activity.get("title") or "未命名活动"
        start_time = _parse_dt(activity.get("start_time"))
        end_time = _parse_dt(activity.get("end_time"))
        if start_time and now < start_time:
            continue
        if end_time and now > end_time:
            continue

        score = 0
        reasons = []

        min_level = activity.get("min_level")
        if min_level is not None and user.game_level is not None and user.game_level >= int(min_level):
            score += 2
            reasons.append("满足等级要求")

        required_tags = set(activity.get("required_tags") or activity.get("tags") or [])
        if required_tags:
            matched = user_tags & required_tags
            if matched:
                score += len(matched)
                reasons.append(f"匹配标签: {', '.join(sorted(matched))}")

        if not reasons:
            reasons.append("与当前账户画像相关")

        recommendations.append({
            "name": name,
            "score": score,
            "reason": "；".join(reasons),
            "deadline": activity.get("end_time") or "以活动页为准",
        })

    if not recommendations:
        return "当前没有命中可参与的活动，您可以提供近期目标（例如充值返利或新手活动），我可以进一步推荐。"

    recommendations.sort(key=lambda x: x["score"], reverse=True)
    top = recommendations[:3]
    lines = ["基于您的画像，推荐以下活动："]
    for idx, item in enumerate(top, 1):
        lines.append(f"{idx}. {item['name']}（推荐原因：{item['reason']}，截止：{item['deadline']}）")
    return "\n".join(lines)


def _run_rule_engine(tenant_id, user, content):
    from models.operation_log import OperationLog

    def _write_rule_engine_event(action, resource_name, detail=None):
        try:
            log = OperationLog(
                operator="system",
                operator_type="system",
                operator_id=0,
                module="rule_engine",
                action=action,
                resource_type="handler",
                resource_id=int(tenant_id or 0),
                resource_name=str(resource_name or "unknown")[:200],
                description="规则引擎链路事件",
                detail={
                    "tenant_id": tenant_id,
                    "user_id": user.user_id,
                    "content_preview": (content or "")[:120],
                    **(detail or {}),
                },
                status="success",
                request_method=request.method,
                request_path=request.path,
                request_id=getattr(g, "request_id", None),
            )
            db.session.add(log)
        except Exception:
            pass

    runtime = strategy_orchestrator.build_runtime(tenant_id, current_app.config)

    if not runtime["finance_rule_engine_enabled"]:
        return None

    intent = _detect_intent(content, runtime=runtime)
    if not intent:
        return None

    handlers, handler_order_resolved, handler_order_invalid, fallback_reasons = build_handler_chain(
        runtime.get("handler_order"),
        tenant_id=tenant_id,
    )
    for reason in fallback_reasons:
        _write_rule_engine_event(
            "fallback",
            reason,
            detail={
                "intent": intent,
                "handler_order_resolved": handler_order_resolved,
                "handler_order_invalid": handler_order_invalid,
            },
        )
    context = {
        "intent": intent,
        "tenant_id": tenant_id,
        "user": user,
        "content": content,
        "runtime": runtime,
        "app_config": current_app.config,
        "deps": {
            "build_activity_recommendation": _build_activity_recommendation,
            "collect_unresolved_records": _collect_unresolved_records,
            "extract_order_id": _extract_order_id,
            "cache_incr_with_ttl": _cache_incr_with_ttl,
        },
    }

    result = run_rule_handlers(intent, context, handlers)
    if result is None:
        return None

    text, source, meta = result
    meta = meta or {}
    meta["handler_order_resolved"] = handler_order_resolved
    if handler_order_invalid:
        meta["handler_order_invalid"] = handler_order_invalid
    handler_name = meta.get("handler_name") or "unknown"
    _write_rule_engine_event(
        "dispatch",
        handler_name,
        detail={
            "intent": intent,
            "source": source,
            "need_human": bool(meta.get("need_human")),
            "fallback_reasons": fallback_reasons,
        },
    )

    current_app.logger.info(
        "rule_engine_dispatch",
        extra={
            "intent": intent,
            "tenant_id": tenant_id,
            "handler_order_resolved": handler_order_resolved,
            "handler_order_invalid": handler_order_invalid,
            "source": source,
            "need_human": bool(meta.get("need_human")),
        },
    )
    return text, source, meta


def _create_finance_ticket(tenant_id, user, conversation, content, meta):
    from models.operation_log import OperationLog

    def _json_safe(value):
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, dict):
            return {k: _json_safe(v) for k, v in value.items()}
        if isinstance(value, list):
            return [_json_safe(v) for v in value]
        return value

    assigned_agent_id = None
    try:
        agent = AgentService().select_agent(
            tenant_id=tenant_id,
            session_id=conversation.session_id or f"ticket-{conversation.id}",
            user_id=user.user_id,
            question=content,
        )
        if agent:
            conversation.agent_id = agent.id
            assigned_agent_id = agent.id
    except Exception:
        assigned_agent_id = conversation.agent_id

    log = OperationLog(
        operator="system",
        operator_type="system",
        operator_id=0,
        module="finance_ticket",
        action="create",
        resource_type="work_order",
        resource_id=int(conversation.id),
        resource_name=f"{meta.get('intent') or 'finance'}:{meta.get('escalate_reason') or 'unknown'}",
        description="资金问题自动升级创建工单",
        detail=_json_safe({
            "intent": meta.get("intent"),
            "reason": meta.get("escalate_reason"),
            "order": meta.get("order"),
            "candidate_orders": meta.get("candidate_orders"),
            "repeat_count": meta.get("repeat_count"),
            "tenant_id": tenant_id,
            "conversation_id": int(conversation.id),
            "user_id": user.user_id,
            "assigned_agent_id": assigned_agent_id,
        }),
        status="success",
        request_method=request.method,
        request_path=request.path,
        request_id=getattr(g, "request_id", None),
    )
    db.session.add(log)
    db.session.flush()

    conversation.need_human = True
    conversation.status = "pending"
    conversation.resolved = False

    return {
        "ticket_id": log.id,
        "assigned_agent_id": assigned_agent_id,
    }


def _generate_ai_reply(tenant_id, user, content):
    """规则引擎优先；非资金问题走本地知识->豆包->DeepSeek。"""
    rule_result = _run_rule_engine(tenant_id, user, content)
    if rule_result is not None:
        return rule_result

    knowledge_results = knowledge_service.search_knowledge(
        tenant_id=tenant_id,
        query=content,
        top_k=3,
        use_vector=True,
        min_score=0.55,
    )

    if knowledge_results and knowledge_results[0].get("score", 0) >= 0.75:
        return knowledge_results[0].get("response") or knowledge_results[0].get("content") or "", "knowledge", {}

    context_blocks = []
    external_context = _build_external_context(user)
    context_blocks.append(f"【用户业务信息】\n{json.dumps(external_context, ensure_ascii=False)}")

    if knowledge_results:
        knowledge_text = "\n".join(
            f"{idx}. {item.get('response') or item.get('content') or ''}"
            for idx, item in enumerate(knowledge_results, 1)
        )
        context_blocks.append(f"【本地知识】\n{knowledge_text}")

    prompt = "\n\n".join(context_blocks + [f"【用户问题】\n{content}"])
    doubao_reply = llm_service.chat(prompt)
    if doubao_reply:
        return doubao_reply, "doubao", {}

    return ai_chat(content), "deepseek", {}


# ==========================================
# 1. 初始化会话
# ==========================================
@bp.route("/init", methods=["POST"])
@require_auth
def init_conversation_legacy():
    """
    初始化会话
    - 需要租户认证（Bearer Token）
    - 返回会话信息和临时token
    """
    try:
        data = request.json or {}
        tenant = g.tenant

        user_id = data.get("user_id")
        user_info = data.get("user_info", {})

        if not user_id:
            return error("user_id is required", 400)

        # 调用认证服务获取用户
        from services.user_auth_service import UserAuthService
        auth_service = UserAuthService()
        
        user = auth_service.get_or_create_user(
            tenant_id=tenant.id,
            openid=user_id,
            user_info=user_info
        )

        # 清理该用户 10 天前历史，避免历史无限累积
        _cleanup_user_messages_older_than(tenant.id, user.user_id, days=10)

        # 归并历史脏数据：同用户只保留一个会话ID
        consolidated = _consolidate_user_conversations(tenant.id, user.user_id)

        # ========== 检查是否存在历史会话（同租户同用户始终复用同一会话） ==========
        existing_conversation = consolidated or Conversation.query.filter(
            Conversation.tenant_id == tenant.id,
            Conversation.user_id == user.user_id
        ).order_by(Conversation.id.desc()).first()
        
        if existing_conversation:
            # 使用已有会话，更新活动时间
            existing_conversation.last_user_activity = datetime.utcnow()
            existing_conversation.status = 'active'
            
            # 若会话还没有分配客服，现在补分配
            if not existing_conversation.agent_id:
                if not existing_conversation.session_id:
                    existing_conversation.session_id = _generate_session_id(tenant.id, user.user_id)
                _agent_svc = AgentService()
                _agent = _agent_svc.select_agent(
                    tenant_id=tenant.id,
                    session_id=existing_conversation.session_id,
                    user_id=user.user_id, question=None
                )
                if _agent:
                    existing_conversation.agent_id = _agent.id

            # 检查是否有有效 token
            existing_token = UserToken.query.filter_by(
                conversation_id=existing_conversation.id
            ).order_by(UserToken.created_at.desc()).first()
            
            if existing_token and existing_token.is_valid():
                db.session.commit()
                return success({
                    "conversation_id": existing_conversation.id,
                    "session_id": existing_conversation.session_id,
                    "user_id": user.user_id,
                    "api_key": user.api_key,
                    "token": existing_token.token,
                    "token_expires_at": existing_token.expires_at.isoformat(),
                })
            else:
                # token 已过期，创建新 token → 视为新一次会话，补发欢迎语
                if existing_token:
                    db.session.delete(existing_token)
                
                new_token = UserToken(
                    user_id=user.id,
                    conversation_id=existing_conversation.id
                )
                db.session.add(new_token)
                db.session.commit()

                # 获取会话关联客服（用于欢迎语发送者名称）
                from models.agent import Agent as AgentModel
                conv_agent = db.session.get(AgentModel, existing_conversation.agent_id) if existing_conversation.agent_id else None
                _maybe_send_welcome_for_token(new_token, tenant.id, conv_agent)
                
                return success({
                    "conversation_id": existing_conversation.id,
                    "session_id": existing_conversation.session_id,
                    "user_id": user.user_id,
                    "api_key": user.api_key,
                    "token": new_token.token,
                    "token_expires_at": new_token.expires_at.isoformat(),
                })

        # ========== 分配客服 ==========
        new_session_id = _generate_session_id(tenant.id, user.user_id)
        agent_service = AgentService()
        agent = agent_service.select_agent(
            tenant_id=tenant.id,
            session_id=new_session_id,
            user_id=user.user_id,
            question=None
        )
        # ==============================

        # 创建新会话（带客服ID）
        conversation = Conversation(
            id=_generate_conversation_id(),
            tenant_id=tenant.id,
            agent_id=agent.id if agent else None,
            user_id=user.user_id,
            session_id=new_session_id,
            status='active',
            user_info=user_info,
            last_user_activity=datetime.utcnow()
        )
        db.session.add(conversation)
        db.session.flush()

        # 生成API Key和Token
        api_key = user.generate_api_key()
        
        user_token = UserToken(
            user_id=user.id,
            conversation_id=conversation.id
        )
        db.session.add(user_token)
        
        user.total_conversations += 1
        db.session.commit()

        # 新 token 首次启用时发送欢迎语（按 token 去重）
        _maybe_send_welcome_for_token(user_token, tenant.id, agent)

        return success({
            "conversation_id": conversation.id,
            "session_id": conversation.session_id,
            "user_id": user.user_id,
            "api_key": api_key,
            "token": user_token.token,
            "token_expires_at": user_token.expires_at.isoformat(),
        })

    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


# ==========================================
# 2. 用户发送消息（需要对话Token）
# ==========================================
@bp.route("/send", methods=["POST"])
@verify_conversation_token
def send_message():
    """
    用户发送消息
    - 需要对话Token
    - 自动调用AI回复
    """
    try:
        data = request.json or {}
        user = g.user
        conversation_id = g.conversation_id

        content = data.get("content")
        content_type = data.get("content_type", "text")

        if not content:
            return error("content is required", 400)

        # 获取会话
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return error("conversation not found", 404)

        # 验证会话属于该用户
        if conversation.user_id != user.user_id:
            return error("conversation does not belong to user", 403)

        # 保存用户消息
        user_message = Message(
            conversation_id=conversation_id,
            direction='user',
            sender_id=user.user_id,
            sender_name=user.nickname or '用户',
            content=content,
            content_type=content_type,
            status='sent',
            created_at=datetime.utcnow()
        )
        db.session.add(user_message)

        # 更新会话
        conversation.last_message = content
        conversation.last_message_time = datetime.utcnow()
        conversation.last_user_activity = datetime.utcnow()
        conversation.message_count += 1
        
        # 如果会话状态是offline，变回active
        if conversation.status == 'offline':
            conversation.status = 'active'

        # 更新用户统计
        user.total_messages += 1
        user.last_message_time = datetime.utcnow()

        db.session.flush()

        # 调用AI服务：规则引擎优先，其余走本地知识->豆包->DeepSeek
        ai_result = _generate_ai_reply(conversation.tenant_id, user, content)
        ai_meta = {}
        if isinstance(ai_result, tuple) and len(ai_result) == 3:
            ai_response_text, ai_source, ai_meta = ai_result
        else:
            ai_response_text, ai_source = ai_result
            ai_meta = {}

        escalation = None
        if ai_meta.get("need_human"):
            escalation = _create_finance_ticket(
                tenant_id=conversation.tenant_id,
                user=user,
                conversation=conversation,
                content=content,
                meta=ai_meta,
            )

        try:
            record_chat_source(ai_source)
        except Exception:
            pass
        
        # 保存AI回复
        ai_message = Message(
            conversation_id=conversation_id,
            direction='agent',
            sender_id='ai',
            sender_name='AI客服',
            content=ai_response_text,
            content_type='text',
            status='sent',
            created_at=datetime.utcnow()
        )
        db.session.add(ai_message)

        # 更新会话最后消息
        conversation.last_message = ai_response_text
        conversation.last_message_time = datetime.utcnow()
        conversation.message_count += 1

        db.session.commit()

        # 获取当前token的剩余时间
        user_token = g.user_token
        token_expires_in = int((user_token.expires_at - datetime.utcnow()).total_seconds())

        return success({
            "user_message": user_message.to_dict(),
            "response": {
                "content": ai_response_text,
                "sender": "AI客服",
                "source": ai_source,
                "message_id": ai_message.id,
                "created_at": ai_message.created_at.isoformat()
            },
            "escalation": escalation,
            "token_expires_in": token_expires_in,
            "need_refresh": token_expires_in < 300
        })

    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


# ==========================================
# 3. 获取会话历史（需要对话Token）
# ==========================================
@bp.route("/history", methods=["GET"])
@verify_conversation_token
def get_history():
    """
    获取会话历史消息
    - 需要对话Token
    """
    try:
        conversation_id = g.conversation_id
        tenant_id = g.tenant_id
        user = g.user
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 50))
        per_page = min(per_page, 200)  # 硬上限：单次最多 200 条
        cutoff = datetime.utcnow() - timedelta(days=10)

        # 每次拉取前，清理当前用户 10 天前历史
        _cleanup_user_messages_older_than(tenant_id, user.user_id, days=10)

        conv_ids_subquery = db.session.query(Conversation.id).filter(
            Conversation.tenant_id == tenant_id,
            Conversation.user_id == user.user_id
        ).subquery()

        # 获取该用户近 10 天全部会话消息（token 更新后仍可看到历史）
        messages = Message.query.filter(
            Message.conversation_id.in_(db.session.query(conv_ids_subquery.c.id)),
            Message.created_at >= cutoff
        ).order_by(
            Message.created_at.asc()
        ).paginate(page=page, per_page=per_page, error_out=False)

        # 返回会话关联客服信息，供用户端显示头像
        from models.agent import Agent as AgentModel
        from models import Conversation as Conv
        conv = db.session.get(Conv, conversation_id)
        agent_info = None
        if conv and conv.agent_id:
            ag = db.session.get(AgentModel, conv.agent_id)
        else:
            # agent_id 未分配时，从租户找第一个在线客服作为头像来源
            ag = AgentModel.query.filter_by(
                tenant_id=tenant_id, status=1
            ).order_by(AgentModel.id.asc()).first()
        if ag:
            agent_info = {
                "id": ag.id,
                "nickname": ag.nickname,
                "avatar": ag.avatar,
                "username": ag.username,
            }

        return success({
            "items": [msg.to_dict() for msg in messages.items],
            "total": messages.total,
            "page": page,
            "per_page": per_page,
            "pages": messages.pages,
            "conversation_id": conversation_id,
            "agent_info": agent_info,
        })

    except Exception as e:
        return error(str(e), 500)


# ==========================================
# 4. 获取常用语（需要租户认证）
# ==========================================
@bp.route("/quick-replies", methods=["GET"])
@verify_conversation_token
def get_quick_replies():
    """
    获取常用语
    - 需要对话Token
    """
    try:
        tenant_id = g.tenant_id
        agent_id = request.args.get("agent_id", type=int)
        category = request.args.get("category", "common")

        replies = chat_admin_service.get_user_quick_replies(
            tenant_id=tenant_id,
            agent_id=agent_id,
            category=category
        )

        return success(replies)

    except Exception as e:
        return error(str(e), 500)


# ==========================================
# 5. 用户反馈（需要对话Token）
# ==========================================
@bp.route("/feedback", methods=["POST"])
@verify_conversation_token
def feedback():
    """
    用户反馈
    - 需要对话Token
    """
    try:
        user = g.user
        conversation_id = g.conversation_id
        data = request.json or {}

        rating = data.get("rating")
        feedback_text = data.get("feedback")
        resolved = data.get("resolved")

        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return error("conversation_not_found", 404)

        conversation.user_rating = rating
        conversation.user_feedback = feedback_text
        if resolved is not None:
            conversation.resolved = resolved

        db.session.commit()

        return success({"received": True})

    except Exception as e:
        return error(str(e), 500)


# ==========================================
# 6. 上传文件（需要对话Token）
# ==========================================
@bp.route("/upload", methods=["POST"])
@verify_conversation_token
def upload_file():
    """
    上传文件
    - 需要对话Token
    """
    try:
        if 'file' not in request.files:
            return error("No file uploaded", 400)

        file = request.files['file']
        conversation_id = request.form.get('conversation_id')
        file_type = request.form.get('type', 'file')

        if not file:
            return error("File is required", 400)

        # 验证文件类型和大小
        allowed_images = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
        allowed_files = {'pdf', 'doc', 'docx', 'xls', 'xlsx', 'txt', 'zip'}

        ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
        
        if file_type == 'image' and ext not in allowed_images:
            return error("Invalid image format", 400)
        elif file_type == 'file' and ext not in allowed_files:
            return error("Invalid file format", 400)

        file_bytes = file.read()
        file_size = len(file_bytes)
        max_size = 5 * 1024 * 1024 if file_type == 'image' else 10 * 1024 * 1024
        if file_size > max_size:
            return error(f"File too large. Max size: {max_size/1024/1024}MB", 400)
        file.seek(0)

        # TODO: 实现文件上传到OSS或本地存储
        file_url = f"/uploads/{conversation_id}/{file.filename}"

        return success({
            "url": file_url,
            "filename": file.filename,
            "size": file_size,
            "type": file_type
        })

    except Exception as e:
        return error(str(e), 500)


# ==========================================
# 7. 获取Token状态（需要对话Token）
# ==========================================
@bp.route("/token-status", methods=["GET"])
@verify_conversation_token
def token_status():
    """
    获取当前Token状态
    - 需要对话Token
    """
    try:
        user_token = g.user_token
        user = g.user
        conversation_id = user_token.conversation_id
        
        expires_in = int((user_token.expires_at - datetime.utcnow()).total_seconds())
        api_key_expires_in = int((user.api_key_expires_at - datetime.utcnow()).total_seconds()) if user.api_key_expires_at else 0

        # token-status 作为补偿触发点：如果欢迎语尚未发送，按 token 去重补发
        conversation = db.session.get(Conversation, conversation_id)
        if conversation:
            from models.agent import Agent as AgentModel
            conv_agent = db.session.get(AgentModel, conversation.agent_id) if conversation.agent_id else None
            _maybe_send_welcome_for_token(user_token, user.tenant_id, conv_agent)

        return success({
            "valid": True,
            "conversation_id": conversation_id,
            "tenant_id": user.tenant_id,
            "user_id": user.user_id,
            "token_expires_in": expires_in,
            "api_key_expires_in": api_key_expires_in,
            "need_refresh": expires_in < 300,
            "need_reinit": api_key_expires_in < 300 if api_key_expires_in else False
        })

    except Exception as e:
        return error(str(e), 500)