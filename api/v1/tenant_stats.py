# api/v1/tenant_stats.py
"""
租户统计API
租户只能查看自己租户的统计数据
"""
from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from middleware.auth import require_auth
from services.stats_service import StatsService
from services.user_service import UserService
from datetime import datetime, timedelta
from sqlalchemy import func
from models import Conversation, Message, User, Agent
from extensions import db

bp = Blueprint("tenant_stats", __name__, url_prefix="/api/v1/tenant")
stats_service = StatsService()
user_service = UserService()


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


@bp.route("/stats", methods=["GET"])
@require_auth
def get_stats():
    """
    获取租户/客服/管理员的概览统计
    """
    try:
        user_type = g.user_type
        tenant_id = g.tenant_id if hasattr(g, 'tenant_id') else None
        agent_id = g.agent_id if hasattr(g, 'agent_id') else None
        
        # 今日开始时间
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        # 本月开始时间
        month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        
        # 根据用户类型构建查询条件
        if user_type == 'agent':
            # 客服：只看自己的数据
            conv_filter = Conversation.tenant_id == tenant_id
            conv_filter = conv_filter & (Conversation.agent_id == agent_id)
            msg_filter = Conversation.tenant_id == tenant_id
            msg_filter = msg_filter & (Conversation.agent_id == agent_id)
        elif user_type == 'tenant':
            # 租户：看自己租户下所有客服的数据
            conv_filter = Conversation.tenant_id == tenant_id
            msg_filter = Conversation.tenant_id == tenant_id
        elif user_type == 'admin':
            # 管理员：看所有租户的数据
            conv_filter = True
            msg_filter = True
        else:
            conv_filter = Conversation.tenant_id == tenant_id
            msg_filter = Conversation.tenant_id == tenant_id
        
        # 1. 今日咨询用户数（今天有发送消息的用户，去重）
        today_users = db.session.query(
            func.count(func.distinct(Conversation.user_id))
        ).filter(
            conv_filter,
            Conversation.last_message_time >= today_start
        ).scalar() or 0
        
        # 2. 等待人工数（pending状态的会话）
        pending_conversations = Conversation.query.filter(
            conv_filter,
            Conversation.status == 'pending'
        ).count()
        
        # 3. 今日AI回复数（今天的AI消息）
        ai_replies_today = Message.query.join(Conversation).filter(
            msg_filter,
            Message.direction == 'agent',
            Message.sender_id == 'ai',
            Message.created_at >= today_start
        ).count()
        
        # 4. 本月会话数
        month_conversations = Conversation.query.filter(
            conv_filter,
            Conversation.created_at >= month_start
        ).count()
        
        # 5. 总用户数（租户下所有用户）
        if user_type == 'admin':
            total_users = User.query.count()
        else:
            total_users = User.query.filter_by(tenant_id=tenant_id).count()
        
        # 6. 平均响应时间（秒）
        avg_response = db.session.query(
            func.avg(Conversation.response_time)
        ).filter(
            conv_filter,
            Conversation.response_time.isnot(None)
        ).scalar() or 0
        avg_response_seconds = round(avg_response / 1000, 2) if avg_response else 0

        return success({
            "today_users": today_users,
            "pending_conversations": pending_conversations,
            "ai_replies_today": ai_replies_today,
            "month_conversations": month_conversations,
            "total_users": total_users,
            "avg_response_time": avg_response_seconds
        })

    except Exception as e:
        current_app.logger.error(f"获取租户统计失败: {str(e)}")
        return error("get_stats_failed", 500)


@bp.route("/stats/daily", methods=["GET"])
@require_auth
def get_daily_stats():
    """
    获取每日统计数据（支持日期范围）
    """
    try:
        user_type = g.user_type
        tenant_id = g.tenant_id if hasattr(g, 'tenant_id') else None
        agent_id = g.agent_id if hasattr(g, 'agent_id') else None
        
        # 获取日期参数
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        
        if start_date and end_date:
            try:
                start = datetime.strptime(start_date, "%Y-%m-%d")
                end = datetime.strptime(end_date, "%Y-%m-%d")
            except ValueError:
                return error("日期格式错误，应为 YYYY-MM-DD", 400)
        else:
            end = datetime.utcnow()
            start = end - timedelta(days=6)
        
        # 根据用户类型构建查询条件
        if user_type == 'agent':
            conv_filter = Conversation.tenant_id == tenant_id
            conv_filter = conv_filter & (Conversation.agent_id == agent_id)
        elif user_type == 'tenant':
            conv_filter = Conversation.tenant_id == tenant_id
        else:
            conv_filter = True
        
        # 获取每日统计数据
        daily_stats = []
        current_date = start
        while current_date <= end:
            day_start = datetime.combine(current_date, datetime.min.time())
            day_end = datetime.combine(current_date + timedelta(days=1), datetime.min.time())
            
            # 会话数
            conversations = Conversation.query.filter(
                conv_filter,
                Conversation.created_at >= day_start,
                Conversation.created_at < day_end
            ).count()
            
            # 消息数
            messages = Message.query.join(Conversation).filter(
                conv_filter,
                Message.created_at >= day_start,
                Message.created_at < day_end
            ).count()
            
            # 平均响应时间
            avg_response = db.session.query(
                func.avg(Conversation.response_time)
            ).filter(
                conv_filter,
                Conversation.created_at >= day_start,
                Conversation.created_at < day_end,
                Conversation.response_time.isnot(None)
            ).scalar() or 0
            
            # 满意度
            satisfaction = db.session.query(
                func.avg(Conversation.user_rating)
            ).filter(
                conv_filter,
                Conversation.created_at >= day_start,
                Conversation.created_at < day_end,
                Conversation.user_rating.isnot(None)
            ).scalar() or 0
            
            daily_stats.append({
                "date": current_date.strftime("%Y-%m-%d"),
                "conversations": conversations,
                "messages": messages,
                "avgResponseTime": round(avg_response / 1000, 2) if avg_response else 0,
                "satisfaction": round(satisfaction, 2) if satisfaction else 0
            })
            
            current_date += timedelta(days=1)
        
        return success({
            "start_date": start.strftime("%Y-%m-%d"),
            "end_date": end.strftime("%Y-%m-%d"),
            "daily": daily_stats
        })

    except Exception as e:
        current_app.logger.error(f"获取每日统计失败: {str(e)}")
        return error("get_daily_stats_failed", 500)


@bp.route("/performance", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Stats"],
    "summary": "获取租户性能数据"
})
def get_performance():
    """
    获取租户自己的性能数据
    """
    try:
        tenant_id = g.tenant_id
        
        conversation_query = Conversation.query.filter_by(tenant_id=tenant_id)

        # 平均响应时间（毫秒）
        avg_response = conversation_query.with_entities(
            func.avg(Conversation.response_time)
        ).filter(Conversation.response_time.isnot(None)).scalar() or 0

        # 解决率
        total = conversation_query.count()
        resolved = conversation_query.filter_by(resolved=True).count()
        resolution_rate = (resolved / total * 100) if total > 0 else 0

        # 转人工率
        need_human = conversation_query.filter_by(need_human=True).count()
        human_rate = (need_human / total * 100) if total > 0 else 0

        # 用户评分
        avg_rating = conversation_query.with_entities(
            func.avg(Conversation.user_rating)
        ).filter(Conversation.user_rating.isnot(None)).scalar() or 0
        
        # 满意度（评分4-5的比例）
        satisfied = conversation_query.filter(
            Conversation.user_rating >= 4,
            Conversation.user_rating.isnot(None)
        ).count()
        satisfaction_rate = (satisfied / total * 100) if total > 0 else 0

        return success({
            "avg_response_time": round(avg_response / 1000, 2),
            "resolution_rate": round(resolution_rate, 2),
            "human_rate": round(human_rate, 2),
            "avg_rating": round(avg_rating, 2),
            "satisfaction_rate": round(satisfaction_rate, 2)
        })

    except Exception as e:
        current_app.logger.error(f"获取租户性能数据失败: {str(e)}")
        return error("get_performance_failed", 500)


@bp.route("/conversation/analysis", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Stats"],
    "summary": "获取租户对话分析"
})
def get_conversation_analysis():
    """
    获取租户自己的对话分析
    """
    try:
        tenant_id = g.tenant_id
        days = int(request.args.get("days", 7))
        
        # 计算日期范围
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)
        
        # 趋势数据（按天统计）
        trend_data = []
        current_date = start_date.date()
        while current_date <= end_date.date():
            next_date = current_date + timedelta(days=1)
            date_start = datetime.combine(current_date, datetime.min.time())
            date_end = datetime.combine(next_date, datetime.min.time())
            
            conversations = Conversation.query.filter(
                Conversation.tenant_id == tenant_id,
                Conversation.created_at >= date_start,
                Conversation.created_at < date_end
            ).count()
            
            messages = Message.query.join(Conversation).filter(
                Conversation.tenant_id == tenant_id,
                Message.created_at >= date_start,
                Message.created_at < date_end
            ).count()
            
            trend_data.append({
                "date": current_date.isoformat(),
                "conversations": conversations,
                "messages": messages
            })
            current_date = next_date
        
        # 意图分布
        intent_data = db.session.query(
            Conversation.intent_type,
            func.count(Conversation.id).label('count')
        ).filter(
            Conversation.tenant_id == tenant_id,
            Conversation.intent_type.isnot(None),
            Conversation.created_at >= start_date
        ).group_by(Conversation.intent_type)\
         .order_by(func.count(Conversation.id).desc())\
         .limit(10).all()
        
        intent_distribution = [{"intent": i[0] or "其他", "count": i[1]} for i in intent_data]
        
        # 小时分布
        hour_data = db.session.query(
            func.extract('hour', Conversation.created_at).label('hour'),
            func.count(Conversation.id).label('count')
        ).filter(
            Conversation.tenant_id == tenant_id,
            Conversation.created_at >= start_date
        ).group_by('hour').order_by('hour').all()
        
        hour_distribution = [{"hour": int(h[0]), "count": h[1]} for h in hour_data]

        return success({
            "trend": trend_data,
            "intent_distribution": intent_distribution,
            "hour_distribution": hour_distribution
        })

    except Exception as e:
        current_app.logger.error(f"获取租户对话分析失败: {str(e)}")
        return error("get_conversation_analysis_failed", 500)


@bp.route("/user/analysis", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Stats"],
    "summary": "获取租户用户分析"
})
def get_user_analysis():
    """
    获取租户自己的用户分析
    """
    try:
        tenant_id = g.tenant_id
        days = int(request.args.get("days", 30))
        
        result = user_service.get_user_stats(tenant_id, days)
        return success(result)

    except Exception as e:
        current_app.logger.error(f"获取租户用户分析失败: {str(e)}")
        return error("get_user_analysis_failed", 500)


@bp.route("/message/analysis", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Stats"],
    "summary": "获取租户消息分析"
})
def get_message_analysis():
    """
    获取租户自己的消息分析
    """
    try:
        tenant_id = g.tenant_id
        
        # 消息方向分布
        direction_data = db.session.query(
            Message.direction,
            func.count(Message.id).label('count')
        ).join(Conversation).filter(
            Conversation.tenant_id == tenant_id
        ).group_by(Message.direction).all()
        
        direction_distribution = [
            {"direction": d[0] or "unknown", "count": d[1]} 
            for d in direction_data
        ]
        
        # 内容类型分布
        content_type_data = db.session.query(
            Message.content_type,
            func.count(Message.id).label('count')
        ).join(Conversation).filter(
            Conversation.tenant_id == tenant_id
        ).group_by(Message.content_type).all()
        
        content_type_distribution = [
            {"type": t[0] or "text", "count": t[1]} 
            for t in content_type_data
        ]
        
        # 平均会话消息数
        avg_messages = db.session.query(
            func.avg(Conversation.message_count)
        ).filter_by(tenant_id=tenant_id).scalar() or 0

        return success({
            "direction_distribution": direction_distribution,
            "content_type_distribution": content_type_distribution,
            "avg_messages_per_conversation": round(avg_messages, 2)
        })

    except Exception as e:
        current_app.logger.error(f"获取租户消息分析失败: {str(e)}")
        return error("get_message_analysis_failed", 500)