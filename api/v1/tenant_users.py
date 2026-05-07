"""
租户用户管理API
租户只能管理自己租户下的用户
"""
from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from middleware.auth import require_auth
from services.user_service import UserService
from extensions import db, redis_client
from datetime import datetime
import json
import time
import hmac
import hashlib
from models.message import Message
from models.conversation import Conversation
from models.user import User
from models.tenant import Tenant

bp = Blueprint("tenant_users", __name__, url_prefix="/api/v1/tenant/users")
user_service = UserService()
_SYNC_RESULT_CACHE = {}
_SYNC_RESULT_TTL_SECONDS = 1800
_SYNC_NONCE_CACHE = {}


def success(data=None):
    return {
        "code": 0,
        "message": "success",
        "data": data or {}
    }


def error(message, code=400):
    return {
        "code": code,
        "message": message
    }


def _sync_cache_key(tenant_id, idempotency_key):
    return f"tenant_user_sync:result:{tenant_id}:{idempotency_key}"


def _get_cached_sync_result(tenant_id, idempotency_key):
    if not idempotency_key:
        return None

    cache_key = _sync_cache_key(tenant_id, idempotency_key)
    now = int(time.time())

    local_hit = _SYNC_RESULT_CACHE.get(cache_key)
    if local_hit and local_hit.get("expires_at", 0) > now:
        return local_hit.get("data")

    try:
        if redis_client:
            cached = redis_client.get(cache_key)
            if cached:
                return json.loads(cached)
    except Exception:
        pass

    return None


def _set_cached_sync_result(tenant_id, idempotency_key, data):
    if not idempotency_key:
        return

    cache_key = _sync_cache_key(tenant_id, idempotency_key)
    expires_at = int(time.time()) + _SYNC_RESULT_TTL_SECONDS
    _SYNC_RESULT_CACHE[cache_key] = {
        "data": data,
        "expires_at": expires_at,
    }

    try:
        if redis_client:
            redis_client.setex(cache_key, _SYNC_RESULT_TTL_SECONDS, json.dumps(data, ensure_ascii=False))
    except Exception:
        pass


def _nonce_cache_key(tenant_id, nonce):
    return f"tenant_user_sync:nonce:{tenant_id}:{nonce}"


def _check_and_reserve_nonce_or_raise(tenant_id, nonce):
    if not nonce:
        raise PermissionError("missing_sync_nonce")

    ttl = int(current_app.config.get("TENANT_SYNC_NONCE_TTL", 300))
    cache_key = _nonce_cache_key(tenant_id, nonce)
    now = int(time.time())

    local_expire = _SYNC_NONCE_CACHE.get(cache_key, 0)
    if local_expire > now:
        raise PermissionError("replayed_sync_nonce")

    try:
        if redis_client:
            created = redis_client.set(cache_key, "1", nx=True, ex=ttl)
            if not created:
                raise PermissionError("replayed_sync_nonce")
            _SYNC_NONCE_CACHE[cache_key] = now + ttl
            return
    except PermissionError:
        raise
    except Exception:
        pass

    _SYNC_NONCE_CACHE[cache_key] = now + ttl


def _verify_sync_signature_or_raise(tenant_id):
    require_signature = bool(current_app.config.get("TENANT_SYNC_REQUIRE_SIGNATURE", False))
    timestamp = (request.headers.get("X-Timestamp") or "").strip()
    signature = (request.headers.get("X-Signature") or "").strip().lower()
    nonce = (request.headers.get("X-Nonce") or "").strip()

    if not require_signature and not (timestamp or signature):
        return

    sync_secret = (current_app.config.get("TENANT_SYNC_SIGN_SECRET") or "").strip()
    if not sync_secret:
        tenant = db.session.get(Tenant, tenant_id)
        sync_secret = (tenant.api_key or "").strip() if tenant else ""
    if not sync_secret:
        raise ValueError("sync_signature_not_configured")

    if not timestamp or not signature:
        raise PermissionError("missing_sync_signature")

    try:
        ts = int(timestamp)
    except ValueError:
        raise PermissionError("invalid_sync_timestamp")

    now = int(time.time())
    max_skew = int(current_app.config.get("TENANT_SYNC_TIMESTAMP_MAX_SKEW", 300))
    if abs(now - ts) > max_skew:
        raise PermissionError("expired_sync_timestamp")

    _check_and_reserve_nonce_or_raise(tenant_id, nonce)

    body = request.get_data(cache=True, as_text=False) or b""
    sign_payload = f"{tenant_id}\n{timestamp}\n".encode("utf-8") + body
    expected = hmac.new(sync_secret.encode("utf-8"), sign_payload, hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected, signature):
        raise PermissionError("invalid_sync_signature")


@bp.route("", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "获取租户自己的用户列表"
})
def list_users():
    """
    获取租户自己的用户列表
    租户只能看到自己租户下的用户
    """
    try:
        tenant_id = g.tenant_id  # 从token获取租户ID
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        search = request.args.get("search")
        status = request.args.get("status")
        level = request.args.get("level")
        tags = request.args.get("tags")
        sort_by = request.args.get("sort_by", "last_seen")
        sort_order = request.args.get("sort_order", "desc")

        # 参数验证
        if page < 1:
            return error("page must be greater than 0", 400)
        if per_page < 1 or per_page > 100:
            return error("per_page must be between 1 and 100", 400)

        result = user_service.get_users(
            tenant_id=tenant_id,
            search=search,
            status=status,
            level=level,
            tags=tags,
            page=page,
            per_page=per_page,
            sort_by=sort_by,
            sort_order=sort_order
        )

        return success(result)

    except Exception as e:
        current_app.logger.error(f"获取租户用户列表失败: {str(e)}")
        return error("get_users_failed", 500)


@bp.route("/<int:user_id>", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "获取租户用户详情"
})
def get_user(user_id):
    """
    获取租户用户详情
    只能查看自己租户下的用户
    """
    try:
        tenant_id = g.tenant_id
        user = user_service.get_user(user_id)

        if not user or user.tenant_id != tenant_id:
            return error("user_not_found", 404)

        return success(user.to_dict())

    except Exception as e:
        current_app.logger.error(f"获取租户用户详情失败: {str(e)}")
        return error("get_user_failed", 500)


@bp.route("/<int:user_id>/profile", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "获取用户画像"
})
def get_user_profile(user_id):
    """
    获取用户画像
    包含活跃时间分布、意图分布、关键词等
    """
    try:
        tenant_id = g.tenant_id
        
        # 获取用户
        user = User.query.filter_by(
            tenant_id=tenant_id,
            id=user_id
        ).first()
        
        if not user:
            return error("user_not_found", 404)
        
        # 获取用户最近的会话（最近50条）
        conversations = Conversation.query.filter_by(
            tenant_id=tenant_id,
            user_id=user.user_id
        ).order_by(Conversation.created_at.desc()).limit(50).all()
        
        # 分析活跃时间分布
        active_hours = {}
        for conv in conversations:
            if conv.created_at:
                hour = conv.created_at.hour
                active_hours[hour] = active_hours.get(hour, 0) + 1
        
        active_hours_list = [{"hour": h, "count": active_hours.get(h, 0)} for h in range(24)]
        
        # 分析意图分布
        intent_stats = {}
        for conv in conversations:
            if conv.intent_type:
                intent_stats[conv.intent_type] = intent_stats.get(conv.intent_type, 0) + 1
        
        intent_distribution = [{"intent": k, "count": v} for k, v in intent_stats.items()]
        
        # 分析常用关键词（从消息中提取）
        messages = Message.query.join(Conversation).filter(
            Conversation.tenant_id == tenant_id,
            Conversation.user_id == user.user_id
        ).order_by(Message.created_at.desc()).limit(100).all()
        
        keywords = {}
        for msg in messages:
            if msg.content:
                # 简单分词，取前10个词
                words = msg.content.split()[:10]
                for word in words:
                    if len(word) > 1:
                        keywords[word] = keywords.get(word, 0) + 1
        
        top_keywords = sorted(keywords.items(), key=lambda x: x[1], reverse=True)[:10]
        
        # 偏好意图（按使用频率排序）
        preferred_intents = sorted(intent_stats.items(), key=lambda x: x[1], reverse=True)[:5]
        
        # 日均消息数
        if user.first_seen:
            days = max(1, (datetime.utcnow() - user.first_seen).days)
            activity_level = user.total_messages / days
        else:
            activity_level = 0
        
        # 活跃高峰期
        if active_hours:
            peak_hour = max(active_hours, key=active_hours.get)
        else:
            peak_hour = None
        
        return success({
            "active_hours": active_hours_list,
            "intent_distribution": [{"intent": i, "count": c} for i, c in intent_distribution],
            "top_keywords": [{"word": w, "count": c} for w, c in top_keywords],
            "preferred_intents": [{"intent": i, "count": c} for i, c in preferred_intents],
            "activity_level": round(activity_level, 2),
            "peak_hour": peak_hour
        })
        
    except Exception as e:
        current_app.logger.error(f"获取用户画像失败: {str(e)}")
        return error("get_user_profile_failed", 500)


@bp.route("/<int:user_id>", methods=["PUT"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "更新租户用户信息"
})
def update_user(user_id):
    """
    更新租户用户信息
    只能更新自己租户下的用户
    """
    try:
        tenant_id = g.tenant_id
        data = request.json or {}
        
        # 检查用户是否存在且属于该租户
        user = user_service.get_user(user_id)
        if not user or user.tenant_id != tenant_id:
            return error("user_not_found", 404)
        
        # 只允许更新部分字段
        allowed_fields = ['nickname', 'email', 'phone', 'game_id', 'game_level', 'game_server', 'user_level', 'status']
        filtered_data = {k: v for k, v in data.items() if k in allowed_fields}
        
        updated_user = user_service.update_user(user_id, filtered_data)

        return success(updated_user.to_dict())

    except Exception as e:
        current_app.logger.error(f"更新租户用户失败: {str(e)}")
        return error("update_user_failed", 500)


@bp.route("/<int:user_id>/tags", methods=["POST"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "添加用户标签"
})
def add_user_tag(user_id):
    """
    给租户自己的用户添加标签
    """
    try:
        tenant_id = g.tenant_id
        data = request.json or {}
        tag = data.get("tag")

        if not tag:
            return error("tag is required", 400)

        # 检查用户是否存在且属于该租户
        user = user_service.get_user(user_id)
        if not user or user.tenant_id != tenant_id:
            return error("user_not_found", 404)

        success = user_service.add_tag(user_id, tag)

        if not success:
            return error("add_tag_failed", 500)

        user = user_service.get_user(user_id)
        return success({"tags": user.tags})

    except Exception as e:
        current_app.logger.error(f"添加标签失败: {str(e)}")
        return error("add_tag_failed", 500)


@bp.route("/<int:user_id>/tags/<tag>", methods=["DELETE"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "移除用户标签"
})
def remove_user_tag(user_id, tag):
    """
    移除租户自己的用户标签
    """
    try:
        tenant_id = g.tenant_id
        
        # 检查用户是否存在且属于该租户
        user = user_service.get_user(user_id)
        if not user or user.tenant_id != tenant_id:
            return error("user_not_found", 404)

        success = user_service.remove_tag(user_id, tag)

        if not success:
            return error("remove_tag_failed", 500)

        user = user_service.get_user(user_id)
        return success({"tags": user.tags})

    except Exception as e:
        current_app.logger.error(f"移除标签失败: {str(e)}")
        return error("remove_tag_failed", 500)


@bp.route("/stats", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "获取租户用户统计"
})
def get_user_stats():
    """
    获取租户自己的用户统计信息
    """
    try:
        tenant_id = g.tenant_id
        days = int(request.args.get("days", 30))

        stats = user_service.get_user_stats(tenant_id, days)

        return success(stats)

    except Exception as e:
        current_app.logger.error(f"获取租户用户统计失败: {str(e)}")
        return error("get_user_stats_failed", 500)


@bp.route("/sync", methods=["POST"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "同步租户三方用户数据"
})
def sync_users():
    """
    同步租户三方用户数据（支持充值/提款/游戏/活动等字段）。
    请求体:
    {
        "users": [
            {
                "user_id": "u1001",
                "nickname": "张三",
                "total_recharge": 1200.5,
                "total_withdraw": 300,
                "game_level": 15,
                "recharge_records": [...],
                "withdraw_records": [...],
                "game_records": [...],
                "activities": [...]
            }
        ]
    }
    """
    try:
        tenant_id = g.tenant_id
        _verify_sync_signature_or_raise(tenant_id)

        idempotency_key = (request.headers.get("X-Idempotency-Key") or "").strip()
        cached = _get_cached_sync_result(tenant_id, idempotency_key)
        if cached is not None:
            return success(cached)

        data = request.json or {}
        user_data_list = data.get("users")

        if not isinstance(user_data_list, list) or not user_data_list:
            return error("users must be a non-empty array", 400)

        result = user_service.sync_tenant_users(tenant_id, user_data_list)
        _set_cached_sync_result(tenant_id, idempotency_key, result)
        return success(result)

    except PermissionError as e:
        return error(str(e), 401)
    except ValueError as e:
        return error(str(e), 500)
    except Exception as e:
        current_app.logger.error(f"同步租户用户数据失败: {str(e)}")
        return error("sync_users_failed", 500)


@bp.route("/tags/stats", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "获取租户标签统计"
})
def get_tags_stats():
    """
    获取租户自己所有标签的统计
    """
    try:
        tenant_id = g.tenant_id

        stats = user_service.get_tags_stats(tenant_id)

        return success(stats)

    except Exception as e:
        current_app.logger.error(f"获取租户标签统计失败: {str(e)}")
        return error("get_tags_stats_failed", 500)


@bp.route("/search", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "搜索租户用户"
})
def search_users():
    """
    搜索租户自己的用户（用于下拉选择器）
    """
    try:
        tenant_id = g.tenant_id
        keyword = request.args.get("keyword", "")

        from models.user import User
        from sqlalchemy import or_

        users = User.query.filter(
            User.tenant_id == tenant_id,
            or_(
                User.user_id.ilike(f"%{keyword}%"),
                User.nickname.ilike(f"%{keyword}%"),
                User.email.ilike(f"%{keyword}%"),
                User.phone.ilike(f"%{keyword}%")
            )
        ).limit(20).all()

        return success([{
            "id": u.id,
            "user_id": u.user_id,
            "nickname": u.nickname,
            "avatar": u.avatar
        } for u in users])

    except Exception as e:
        current_app.logger.error(f"搜索租户用户失败: {str(e)}")
        return error("search_users_failed", 500)