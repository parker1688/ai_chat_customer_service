# api/admin/stats.py

from flask import Blueprint, request, g, current_app, make_response, Response
from flasgger import swag_from
from middleware.auth import require_admin
from services.stats_service import StatsService
from core.cache import cache, get_stats_cache_version
from datetime import datetime, timedelta
from sqlalchemy import func
from models import Conversation, Tenant, Agent, KnowledgeBase, Message, User
from models.operation_log import OperationLog
from extensions import db
import csv
import random
from io import StringIO
import traceback

bp = Blueprint("admin_stats", __name__, url_prefix="/api/admin/stats")
stats_service = StatsService()
cache_manager = cache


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


def _safe_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clamp(value, lower, upper):
    if value < lower:
        return lower
    if value > upper:
        return upper
    return value


def _with_cache(cache_key, ttl, producer, tenant_id=None):
    cached = _cache_get(cache_key, tenant_id=tenant_id)
    if isinstance(cached, dict) and "code" in cached and "data" in cached:
        return cached

    payload = producer()
    _cache_set(cache_key, payload, ttl=ttl, tenant_id=tenant_id)
    return payload


def _versioned_cache_key(cache_key, tenant_id=None):
    version = get_stats_cache_version(tenant_id=tenant_id)
    return f"stats:admin:v{version}:{cache_key}"


def _cache_observe_sample_rate():
    rate = _safe_float(current_app.config.get("STATS_CACHE_OBSERVE_SAMPLE_RATE", 0.05), 0.05)
    return _clamp(rate, 0.0, 1.0)


def _should_observe_cache():
    return random.random() <= _cache_observe_sample_rate()


def _observe_cache_event(event, cache_key, tenant_id=None):
    if not _should_observe_cache():
        return
    request_id = getattr(g, "request_id", None)
    current_app.logger.info(
        "stats_cache_observe event=%s tenant_id=%s key=%s path=%s request_id=%s",
        event,
        tenant_id,
        cache_key,
        request.path,
        request_id,
    )


def _cache_get(cache_key, tenant_id=None):
    value = cache_manager.get(_versioned_cache_key(cache_key, tenant_id=tenant_id))
    _observe_cache_event("hit" if value is not None else "miss", cache_key, tenant_id=tenant_id)
    return value


def _cache_set(cache_key, payload, ttl, tenant_id=None):
    cache_manager.set(_versioned_cache_key(cache_key, tenant_id=tenant_id), payload, ttl=ttl)
    _observe_cache_event("set", cache_key, tenant_id=tenant_id)


def _cache_ttl_short():
    return _safe_int(current_app.config.get("STATS_CACHE_TTL_SHORT", 30), 30)


def _cache_ttl_medium():
    return _safe_int(current_app.config.get("STATS_CACHE_TTL_MEDIUM", 120), 120)


def _cache_ttl_realtime():
    return _safe_int(current_app.config.get("STATS_CACHE_TTL_REALTIME", 5), 5)


def _max_days():
    return _safe_int(current_app.config.get("STATS_QUERY_MAX_DAYS", 90), 90)


def _max_limit():
    return _safe_int(current_app.config.get("STATS_QUERY_MAX_LIMIT", 100), 100)


def _max_ranking_limit():
    return _safe_int(current_app.config.get("STATS_QUERY_MAX_RANKING_LIMIT", 50), 50)


@bp.route("/overview", methods=["GET"])
@require_admin
def get_overview():
    """
    获取系统概览数据
    """
    try:
        cache_key = "stats:admin:overview"
        cached = _cache_get(cache_key)
        if isinstance(cached, dict) and "code" in cached and "data" in cached:
            return cached

        # 获取基础统计数据
        total_tenants = Tenant.query.count()
        total_agents = Agent.query.count()
        total_conversations = Conversation.query.count()
        total_users = User.query.count()
        total_messages = Message.query.count()
        
        # 今日数据
        today = datetime.now().date()
        today_start = datetime.combine(today, datetime.min.time())
        
        today_conversations = Conversation.query.filter(
            Conversation.created_at >= today_start
        ).count()
        
        today_users = User.query.filter(
            User.first_seen >= today_start
        ).count()
        
        today_messages = Message.query.filter(
            Message.created_at >= today_start
        ).count()
        
        # 活跃租户
        active_tenants = db.session.query(Conversation.tenant_id)\
            .filter(Conversation.created_at >= today_start)\
            .distinct().count()
        
        # 在线客服
        online_agents = Agent.query.filter_by(status=1).count()
        
        # 平均响应时间
        avg_response = db.session.query(
            func.avg(Conversation.response_time)
        ).scalar() or 0
        
        # 解决率
        resolved = Conversation.query.filter_by(resolved=True).count()
        resolution_rate = (resolved / total_conversations * 100) if total_conversations > 0 else 0
        
        # 转人工率
        need_human = Conversation.query.filter_by(need_human=True).count()
        human_rate = (need_human / total_conversations * 100) if total_conversations > 0 else 0
        
        # 知识库总数
        total_knowledge = KnowledgeBase.query.count()

        payload = success({
            "total": {
                "tenants": total_tenants,
                "agents": total_agents,
                "conversations": total_conversations,
                "users": total_users,
                "messages": total_messages,
                "knowledge": total_knowledge
            },
            "today": {
                "conversations": today_conversations,
                "users": today_users,
                "messages": today_messages
            },
            "status": {
                "online_agents": online_agents,
                "active_tenants": active_tenants,
                "avg_response_time": round(avg_response / 1000, 2) if avg_response else 0,
                "resolution_rate": round(resolution_rate, 2),
                "human_rate": round(human_rate, 2)
            },
            "timestamp": datetime.now().isoformat()
        })
        _cache_set(cache_key, payload, ttl=_cache_ttl_short())
        return payload

    except Exception as e:
        current_app.logger.error(f"获取概览数据失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_overview_failed", 500)


@bp.route("/trend", methods=["GET"])
@require_admin
def get_trend():
    """
    获取趋势数据（按天统计）
    """
    try:
        days = _clamp(_safe_int(request.args.get("days", 7), 7), 1, _max_days())
        tenant_id = request.args.get("tenant_id", type=int)
        cache_key = f"stats:admin:trend:tenant:{tenant_id or 'all'}:days:{days}"
        cached = _cache_get(cache_key)
        if isinstance(cached, dict) and "code" in cached and "data" in cached:
            return cached

        # 计算日期范围
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days - 1)

        trend_data = []
        
        for i in range(days):
            date = start_date + timedelta(days=i)
            next_date = date + timedelta(days=1)
            date_start = datetime.combine(date, datetime.min.time())
            date_end = datetime.combine(next_date, datetime.min.time())
            
            # 会话数
            conv_query = Conversation.query.filter(
                Conversation.created_at >= date_start,
                Conversation.created_at < date_end
            )
            
            # 用户数
            user_query = User.query.filter(
                User.first_seen >= date_start,
                User.first_seen < date_end
            )
            
            # 消息数
            msg_query = Message.query.filter(
                Message.created_at >= date_start,
                Message.created_at < date_end
            )
            
            if tenant_id:
                conv_query = conv_query.filter_by(tenant_id=tenant_id)
                user_query = user_query.filter_by(tenant_id=tenant_id)
                msg_query = msg_query.join(Conversation).filter(Conversation.tenant_id == tenant_id)
            
            conversations = conv_query.count()
            new_users = user_query.count()
            messages = msg_query.count()
            
            trend_data.append({
                "date": date.isoformat(),
                "conversations": conversations,
                "new_users": new_users,
                "messages": messages
            })

        payload = success({
            "trend": trend_data,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat()
        })
        _cache_set(cache_key, payload, ttl=_cache_ttl_medium(), tenant_id=tenant_id)
        return payload

    except Exception as e:
        current_app.logger.error(f"获取趋势数据失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_trend_failed", 500)


@bp.route("/tenant-ranking", methods=["GET"])
@require_admin
def get_tenant_ranking():
    """
    获取租户使用量排行
    """
    try:
        limit = _clamp(_safe_int(request.args.get("limit", 10), 10), 1, _max_ranking_limit())
        cache_key = f"stats:admin:tenant-ranking:limit:{limit}"
        cached = _cache_get(cache_key)
        if isinstance(cached, dict) and "code" in cached and "data" in cached:
            return cached
        
        ranking = db.session.query(
            Tenant.id,
            Tenant.platform_name,
            func.count(Conversation.id).label('conversation_count'),
            func.count(func.distinct(User.id)).label('user_count')
        ).outerjoin(Conversation, Tenant.id == Conversation.tenant_id)\
         .outerjoin(User, Tenant.id == User.tenant_id)\
         .group_by(Tenant.id)\
         .order_by(func.count(Conversation.id).desc())\
         .limit(limit).all()

        result = []
        for tenant_id, name, conv_count, user_count in ranking:
            result.append({
                "tenant_id": tenant_id,
                "name": name,
                "conversation_count": conv_count,
                "user_count": user_count
            })

        payload = success(result)
        _cache_set(cache_key, payload, ttl=_cache_ttl_medium())
        return payload

    except Exception as e:
        current_app.logger.error(f"获取租户排行失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_tenant_ranking_failed", 500)


@bp.route("/conversation-analysis", methods=["GET"])
@require_admin
def get_conversation_analysis():
    """
    获取对话分析数据
    """
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        cache_key = f"stats:admin:conversation-analysis:tenant:{tenant_id or 'all'}"
        cached = _cache_get(cache_key)
        if isinstance(cached, dict) and "code" in cached and "data" in cached:
            return cached
        
        query = Conversation.query
        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)

        # 获取各状态对话数量
        status_counts = {}
        for status in ['active', 'resolved', 'pending', 'closed']:
            count = query.filter_by(status=status).count()
            if count > 0:
                status_counts[status] = count
        
        # 获取意图分布
        intent_data = db.session.query(
            Conversation.intent_type,
            func.count(Conversation.id).label('count')
        )
        if tenant_id:
            intent_data = intent_data.filter_by(tenant_id=tenant_id)
        intent_data = intent_data.filter(Conversation.intent_type.isnot(None))\
            .group_by(Conversation.intent_type)\
            .order_by(func.count(Conversation.id).desc())\
            .limit(10).all()
        
        intent_distribution = [{"intent": i[0] or "未知", "count": i[1]} for i in intent_data]

        payload = success({
            "status_distribution": status_counts,
            "intent_distribution": intent_distribution
        })
        _cache_set(cache_key, payload, ttl=_cache_ttl_medium())
        return payload

    except Exception as e:
        current_app.logger.error(f"获取对话分析失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_conversation_analysis_failed", 500)


@bp.route("/export", methods=["GET"])
@require_admin
def export_stats():
    """
    导出统计报表（CSV格式）
    """
    try:
        output = StringIO()
        writer = csv.writer(output)
        
        writer.writerow(['日期', '对话数', '新增用户', '消息数', '平均响应时间(秒)'])
        
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=29)
        
        current_date = start_date
        while current_date <= end_date:
            next_date = current_date + timedelta(days=1)
            date_start = datetime.combine(current_date, datetime.min.time())
            date_end = datetime.combine(next_date, datetime.min.time())
            
            conversations = Conversation.query.filter(
                Conversation.created_at >= date_start,
                Conversation.created_at < date_end
            ).count()
            
            new_users = User.query.filter(
                User.first_seen >= date_start,
                User.first_seen < date_end
            ).count()
            
            messages = Message.query.filter(
                Message.created_at >= date_start,
                Message.created_at < date_end
            ).count()
            
            avg_response = db.session.query(
                func.avg(Conversation.response_time)
            ).filter(
                Conversation.created_at >= date_start,
                Conversation.created_at < date_end
            ).scalar() or 0
            
            writer.writerow([
                current_date.isoformat(),
                conversations,
                new_users,
                messages,
                round(avg_response / 1000, 2) if avg_response else 0
            ])
            
            current_date = next_date

        response = make_response(output.getvalue())
        response.headers["Content-Disposition"] = f"attachment; filename=stats_export_{datetime.now().strftime('%Y%m%d')}.csv"
        response.headers["Content-type"] = "text/csv; charset=utf-8"
        
        return response

    except Exception as e:
        current_app.logger.error(f"导出统计报表失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("export_stats_failed", 500)


# ===================================
# 用户分析
# ===================================


@bp.route("/user-analysis", methods=["GET"])
@require_admin
def get_user_analysis():
    """获取用户分析数据"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        days = _clamp(_safe_int(request.args.get("days", 30), 30), 1, _max_days())

        def _produce():
            result = stats_service.get_user_analysis(tenant_id, days)
            return success(result)

        cache_key = f"stats:admin:user-analysis:tenant:{tenant_id or 'all'}:days:{days}"
        return _with_cache(cache_key, _cache_ttl_medium(), _produce, tenant_id=tenant_id)

    except Exception as e:
        current_app.logger.error(f"获取用户分析失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_user_analysis_failed", 500)


@bp.route("/message-analysis", methods=["GET"])
@require_admin
def get_message_analysis():
    """获取消息分析数据"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)

        def _produce():
            result = stats_service.get_message_analysis(tenant_id)
            return success(result)

        cache_key = f"stats:admin:message-analysis:tenant:{tenant_id or 'all'}"
        return _with_cache(cache_key, _cache_ttl_medium(), _produce, tenant_id=tenant_id)

    except Exception as e:
        current_app.logger.error(f"获取消息分析失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_message_analysis_failed", 500)


@bp.route("/performance", methods=["GET"])
@require_admin
def get_performance():
    """获取性能分析数据"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        cache_key = f"stats:admin:performance:tenant:{tenant_id or 'all'}"
        cached = _cache_get(cache_key, tenant_id=tenant_id)
        if isinstance(cached, dict) and "code" in cached and "data" in cached:
            return cached
        
        conversation_query = Conversation.query
        if tenant_id:
            conversation_query = conversation_query.filter_by(tenant_id=tenant_id)

        avg_response = conversation_query.with_entities(
            func.avg(Conversation.response_time)
        ).filter(Conversation.response_time.isnot(None)).scalar() or 0

        total = conversation_query.count()
        resolved = conversation_query.filter_by(resolved=True).count()
        resolution_rate = (resolved / total * 100) if total > 0 else 0

        need_human = conversation_query.filter_by(need_human=True).count()
        human_rate = (need_human / total * 100) if total > 0 else 0

        avg_rating = conversation_query.with_entities(
            func.avg(Conversation.user_rating)
        ).filter(Conversation.user_rating.isnot(None)).scalar() or 0

        payload = success({
            "avg_response_time": round(avg_response / 1000, 2),
            "resolution_rate": round(resolution_rate, 2),
            "human_rate": round(human_rate, 2),
            "avg_rating": round(avg_rating, 2)
        })
        _cache_set(cache_key, payload, ttl=_cache_ttl_short(), tenant_id=tenant_id)
        return payload

    except Exception as e:
        current_app.logger.error(f"获取性能分析失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_performance_failed", 500)


@bp.route("/hot-keywords", methods=["GET"])
@require_admin
def get_hot_keywords():
    """获取热门关键词统计"""
    try:
        # 获取请求参数
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        days = request.args.get("days", type=int)
        if days is not None:
            days = _clamp(days, 1, _max_days())
        limit = _clamp(_safe_int(request.args.get("limit", 20), 20), 1, _max_limit())
        tenant_id = request.args.get("tenant_id", type=int)
        
        # 构建时间条件
        if start_date and end_date:
            try:
                start = datetime.strptime(start_date, '%Y-%m-%d')
                end = datetime.strptime(end_date, '%Y-%m-%d') + timedelta(days=1)
                if (end - start).days > _max_days():
                    start = end - timedelta(days=_max_days())
            except ValueError:
                return error("日期格式错误，应为 YYYY-MM-DD", 400)
        elif days:
            start = datetime.utcnow() - timedelta(days=days)
            end = datetime.utcnow()
        else:
            start = datetime.utcnow() - timedelta(days=30)
            end = datetime.utcnow()
        
        cache_key = (
            f"stats:admin:hot-keywords:tenant:{tenant_id or 'all'}:"
            f"start:{start.strftime('%Y-%m-%d')}:end:{end.strftime('%Y-%m-%d')}:limit:{limit}"
        )
        cached = _cache_get(cache_key, tenant_id=tenant_id)
        if isinstance(cached, dict) and "code" in cached and "data" in cached:
            return cached

        # 构建消息查询
        query = db.session.query(
            Message.content,
            func.count(Message.id).label('count')
        ).filter(
            Message.direction == 'user',
            Message.created_at >= start
        )
        
        if start_date and end_date:
            query = query.filter(Message.created_at < end)
        
        if tenant_id:
            query = query.join(Conversation).filter(Conversation.tenant_id == tenant_id)
        
        # 获取消息内容
        results = query.group_by(Message.content).order_by(func.count(Message.id).desc()).limit(limit).all()
        
        # 格式化结果
        hot_keywords = []
        for content, count in results:
            if content and len(content) > 1:
                # 简单处理，取前50个字符作为关键词
                keyword = content[:50] if len(content) > 50 else content
                hot_keywords.append({
                    "keyword": keyword,
                    "count": count
                })
        
        payload = success(hot_keywords)
        _cache_set(cache_key, payload, ttl=_cache_ttl_medium(), tenant_id=tenant_id)
        return payload
        
    except Exception as e:
        current_app.logger.error(f"获取热门关键词失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return success([])  # 出错时返回空列表


@bp.route("/quality", methods=["GET"])
@require_admin
def get_quality_analysis():
    """获取服务质量分析数据"""
    try:
        days = _clamp(_safe_int(request.args.get("days", 30), 30), 1, _max_days())
        tenant_id = request.args.get("tenant_id", type=int)
        cache_key = f"stats:admin:quality:tenant:{tenant_id or 'all'}:days:{days}"
        cached = _cache_get(cache_key, tenant_id=tenant_id)
        if isinstance(cached, dict) and "code" in cached and "data" in cached:
            return cached
        
        since_date = datetime.utcnow() - timedelta(days=days)
        
        conv_query = Conversation.query.filter(Conversation.created_at >= since_date)
        if tenant_id:
            conv_query = conv_query.filter_by(tenant_id=tenant_id)
        
        total_conversations = conv_query.count()
        
        # 满意度分布
        satisfaction_dist = {
            'high': conv_query.filter(Conversation.user_rating >= 4).count(),
            'medium': conv_query.filter(Conversation.user_rating >= 3, Conversation.user_rating < 4).count(),
            'low': conv_query.filter(Conversation.user_rating < 3).count(),
            'unrated': conv_query.filter(Conversation.user_rating.is_(None)).count()
        }
        
        # 平均满意度
        avg_satisfaction = db.session.query(
            func.avg(Conversation.user_rating)
        ).filter(
            Conversation.created_at >= since_date,
            Conversation.user_rating.isnot(None)
        )
        if tenant_id:
            avg_satisfaction = avg_satisfaction.filter_by(tenant_id=tenant_id)
        avg_satisfaction = avg_satisfaction.scalar() or 0
        
        # 解决率
        resolved = conv_query.filter_by(resolved=True).count()
        resolution_rate = (resolved / total_conversations * 100) if total_conversations > 0 else 0
        
        # 转人工率
        need_human = conv_query.filter_by(need_human=True).count()
        human_rate = (need_human / total_conversations * 100) if total_conversations > 0 else 0
        
        # 平均响应时间
        avg_response = db.session.query(
            func.avg(Conversation.response_time)
        ).filter(
            Conversation.created_at >= since_date,
            Conversation.response_time.isnot(None)
        )
        if tenant_id:
            avg_response = avg_response.filter_by(tenant_id=tenant_id)
        avg_response = avg_response.scalar() or 0
        
        payload = success({
            'period_days': days,
            'total_conversations': total_conversations,
            'avg_satisfaction': round(avg_satisfaction, 2),
            'satisfaction_distribution': satisfaction_dist,
            'resolution_rate': round(resolution_rate, 2),
            'human_rate': round(human_rate, 2),
            'avg_response_time': round(avg_response / 1000, 2) if avg_response else 0
        })
        _cache_set(cache_key, payload, ttl=_cache_ttl_medium(), tenant_id=tenant_id)
        return payload
    except Exception as e:
        current_app.logger.error(f"获取质量分析失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_quality_analysis_failed", 500)


@bp.route("/rule-engine-health", methods=["GET"])
@require_admin
def get_rule_engine_health():
    """获取规则引擎链路健康概览"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        hours = _clamp(_safe_int(request.args.get("hours", 24), 24), 1, 168)
        top_n = _clamp(_safe_int(request.args.get("top_n", 5), 5), 1, 20)
        since = datetime.utcnow() - timedelta(hours=hours)

        cache_key = (
            f"stats:admin:rule-engine-health:tenant:{tenant_id or 'all'}:hours:{hours}:topn:{top_n}"
        )
        cached = _cache_get(cache_key, tenant_id=tenant_id)
        if isinstance(cached, dict) and "code" in cached and "data" in cached:
            return cached

        conv_query = Conversation.query.filter(Conversation.created_at >= since)
        if tenant_id:
            conv_query = conv_query.filter(Conversation.tenant_id == tenant_id)

        total_conversations = conv_query.count()
        escalated_conversations = conv_query.filter(Conversation.need_human.is_(True)).count()
        escalation_rate = (escalated_conversations / total_conversations * 100.0) if total_conversations > 0 else 0.0

        strategy_log_query = OperationLog.query.filter(
            OperationLog.module == "tenant_strategy",
            OperationLog.operation_time >= since,
        )
        if tenant_id:
            strategy_log_query = strategy_log_query.filter(OperationLog.resource_id == tenant_id)

        strategy_updates = strategy_log_query.count()
        admin_updates = strategy_log_query.filter(OperationLog.operator_type == "admin").count()
        tenant_updates = strategy_log_query.filter(OperationLog.operator_type == "tenant").count()

        ticket_query = OperationLog.query.filter(
            OperationLog.module == "finance_ticket",
            OperationLog.operation_time >= since,
        )

        rule_dispatch_top = db.session.query(
            OperationLog.resource_name,
            func.count(OperationLog.id).label("count"),
        ).filter(
            OperationLog.module == "rule_engine",
            OperationLog.action == "dispatch",
            OperationLog.operation_time >= since,
        )
        if tenant_id:
            rule_dispatch_top = rule_dispatch_top.filter(OperationLog.resource_id == tenant_id)
        rule_dispatch_top = rule_dispatch_top.group_by(OperationLog.resource_name).order_by(
            func.count(OperationLog.id).desc()
        ).limit(top_n).all()

        rule_fallback_top = db.session.query(
            OperationLog.resource_name,
            func.count(OperationLog.id).label("count"),
        ).filter(
            OperationLog.module == "rule_engine",
            OperationLog.action == "fallback",
            OperationLog.operation_time >= since,
        )
        if tenant_id:
            rule_fallback_top = rule_fallback_top.filter(OperationLog.resource_id == tenant_id)
        rule_fallback_top = rule_fallback_top.group_by(OperationLog.resource_name).order_by(
            func.count(OperationLog.id).desc()
        ).limit(top_n).all()

        payload = success({
            "period_hours": hours,
            "top_n": top_n,
            "tenant_id": tenant_id,
            "conversation": {
                "total": total_conversations,
                "escalated": escalated_conversations,
                "escalation_rate": round(escalation_rate, 2),
            },
            "strategy_updates": {
                "total": strategy_updates,
                "by_admin": admin_updates,
                "by_tenant": tenant_updates,
            },
            "tickets": {
                "total": ticket_query.count(),
                "tenant_filter_supported": False,
            },
            "handlers": {
                "dispatch_top": [
                    {"handler": name or "unknown", "count": int(count or 0)}
                    for name, count in rule_dispatch_top
                ],
                "fallback_reason_top": [
                    {"reason": name or "unknown", "count": int(count or 0)}
                    for name, count in rule_fallback_top
                ],
            },
            "timestamp": datetime.utcnow().isoformat(),
        })
        _cache_set(cache_key, payload, ttl=_cache_ttl_short(), tenant_id=tenant_id)
        return payload
    except Exception as e:
        current_app.logger.error(f"获取规则引擎健康概览失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("get_rule_engine_health_failed", 500)




@bp.route("/satisfaction-trend", methods=["GET"])
@require_admin
def get_satisfaction_trend():
    """获取满意度趋势数据（按天统计）"""
    try:
        days = _clamp(_safe_int(request.args.get("days", 30), 30), 1, _max_days())
        tenant_id = request.args.get("tenant_id", type=int)
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")

        if start_date and end_date:
            since_date = datetime.strptime(start_date, "%Y-%m-%d")
            until_date = datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1)
            if (until_date - since_date).days > _max_days():
                since_date = until_date - timedelta(days=_max_days())
        else:
            until_date = datetime.utcnow()
            since_date = until_date - timedelta(days=days)

        cache_key = (
            f"stats:admin:satisfaction-trend:tenant:{tenant_id or 'all'}:"
            f"since:{since_date.strftime('%Y-%m-%d')}:until:{until_date.strftime('%Y-%m-%d')}"
        )
        cached = _cache_get(cache_key, tenant_id=tenant_id)
        if isinstance(cached, dict) and "code" in cached and "data" in cached:
            return cached

        trend = []
        current = since_date
        while current < until_date:
            day_end = current + timedelta(days=1)
            q = Conversation.query.filter(
                Conversation.created_at >= current,
                Conversation.created_at < day_end,
                Conversation.user_rating.isnot(None)
            )
            if tenant_id:
                q = q.filter_by(tenant_id=tenant_id)
            avg = db.session.query(func.avg(Conversation.user_rating)).filter(
                Conversation.created_at >= current,
                Conversation.created_at < day_end,
                Conversation.user_rating.isnot(None)
            )
            if tenant_id:
                avg = avg.filter(Conversation.tenant_id == tenant_id)
            avg_val = avg.scalar() or 0
            trend.append({
                'date': current.strftime("%Y-%m-%d"),
                'avg_satisfaction': round(avg_val, 2),
                'count': q.count()
            })
            current = day_end

        payload = success({'trend': trend, 'days': days})
        _cache_set(cache_key, payload, ttl=_cache_ttl_medium(), tenant_id=tenant_id)
        return payload
    except Exception as e:
        current_app.logger.error(f"获取满意度趋势失败: {str(e)}")
        return error("get_satisfaction_trend_failed", 500)


@bp.route("/retention", methods=["GET"])
@require_admin
def get_user_retention():
    """获取用户留存率分析"""
    try:
        days = _clamp(_safe_int(request.args.get("days", 30), 30), 1, _max_days())
        tenant_id = request.args.get("tenant_id", type=int)
        cache_key = f"stats:admin:retention:tenant:{tenant_id or 'all'}:days:{days}"
        cached = _cache_get(cache_key)
        if isinstance(cached, dict) and "code" in cached and "data" in cached:
            return cached
        
        # 计算留存率
        from sqlalchemy import and_
        
        # 获取新增用户
        new_users_query = User.query
        if tenant_id:
            new_users_query = new_users_query.filter_by(tenant_id=tenant_id)
        
        # 按天统计留存
        retention_data = []
        
        for i in range(7):
            # 第i天留存
            day = i + 1
            
            # 计算第day天的留存用户数
            retained = db.session.query(func.count(func.distinct(User.id))).filter(
                and_(
                    User.first_seen >= datetime.utcnow() - timedelta(days=days),
                    User.last_seen >= datetime.utcnow() - timedelta(days=day),
                    User.last_seen < datetime.utcnow() - timedelta(days=day-1)
                )
            )
            if tenant_id:
                retained = retained.filter_by(tenant_id=tenant_id)
            retained_count = retained.scalar() or 0
            
            # 计算总新增用户
            total_new = db.session.query(func.count(User.id)).filter(
                User.first_seen >= datetime.utcnow() - timedelta(days=days)
            )
            if tenant_id:
                total_new = total_new.filter_by(tenant_id=tenant_id)
            total_new_count = total_new.scalar() or 1
            
            retention_rate = (retained_count / total_new_count * 100) if total_new_count > 0 else 0
            
            retention_data.append({
                'day': day,
                'rate': round(retention_rate, 2)
            })
        
        payload = success({
            'retention': retention_data
        })
        _cache_set(cache_key, payload, ttl=_cache_ttl_medium(), tenant_id=tenant_id)
        return payload
    except Exception as e:
        current_app.logger.error(f"获取用户留存失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_user_retention_failed", 500)


@bp.route("/realtime", methods=["GET"])
@require_admin
def get_realtime_stats():
    """获取实时在线统计数据"""
    try:
        cache_key = "stats:admin:realtime"
        cached = _cache_get(cache_key)
        if isinstance(cached, dict) and "code" in cached and "data" in cached:
            return cached

        # 最近5分钟活跃用户
        five_min_ago = datetime.utcnow() - timedelta(minutes=5)
        active_users = User.query.filter(User.last_seen >= five_min_ago).count()
        
        # 在线客服
        online_agents = Agent.query.filter_by(status=1).count()
        
        # 最近5分钟会话
        recent_conversations = Conversation.query.filter(
            Conversation.last_message_time >= five_min_ago
        ).count()
        
        # 最近5分钟消息
        recent_messages = Message.query.filter(
            Message.created_at >= five_min_ago
        ).count()
        
        # 系统负载
        try:
            import psutil
            cpu_percent = psutil.cpu_percent(interval=0.1)
            memory_percent = psutil.virtual_memory().percent
        except ImportError:
            cpu_percent = 0
            memory_percent = 0
        
        payload = success({
            'timestamp': datetime.utcnow().isoformat(),
            'active_users': active_users,
            'online_agents': online_agents,
            'recent_conversations': recent_conversations,
            'recent_messages': recent_messages,
            'system_load': {
                'cpu': cpu_percent,
                'memory': memory_percent
            }
        })
        _cache_set(cache_key, payload, ttl=_cache_ttl_realtime())
        return payload
    except Exception as e:
        current_app.logger.error(f"获取实时数据失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_realtime_stats_failed", 500)