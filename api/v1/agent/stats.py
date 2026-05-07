# api/v1/agent/stats.py
"""
客服统计API
获取客服个人的统计数据
"""
from flask import Blueprint, request, g, current_app, jsonify
from datetime import datetime, timedelta

from middleware.agent_auth import require_agent
from services.agent_service import AgentService
from models import Conversation, Message
from extensions import db

bp = Blueprint("agent_stats", __name__)
agent_service = AgentService()


def success(data=None):
    return jsonify({
        "code": 0,
        "message": "success",
        "data": data or {}
    })


def error(msg, code=400):
    return jsonify({
        "code": code,
        "message": msg
    }), code


@bp.route("", methods=["GET"])
@require_agent
def get_stats():
    """获取客服个人统计数据"""
    try:
        agent_id = g.agent_id
        tenant_id = g.tenant_id

        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = datetime.utcnow() - timedelta(days=7)

        # 今日会话数（当前租户下该 agent 负责的，或全部租户会话若没有 agent 分配）
        today_count = Conversation.query.filter(
            Conversation.tenant_id == tenant_id,
            Conversation.agent_id == agent_id,
            Conversation.created_at >= today_start
        ).count()

        # 无 agent 分配时，改为统计租户当日全部会话
        if today_count == 0:
            today_count = Conversation.query.filter(
                Conversation.tenant_id == tenant_id,
                Conversation.created_at >= today_start
            ).count()

        # 活跃 / 待处理会话
        active_count = Conversation.query.filter(
            Conversation.tenant_id == tenant_id,
            Conversation.status == 'active'
        ).count()
        pending_count = Conversation.query.filter(
            Conversation.tenant_id == tenant_id,
            Conversation.status == 'pending'
        ).count()

        # 今日消息数（agent 方向，归属 agent 或全部）
        today_messages_q = Message.query.join(Conversation).filter(
            Conversation.tenant_id == tenant_id,
            Message.direction == 'agent',
            Message.created_at >= today_start
        ).count()

        # 总会话数
        total_conversations = Conversation.query.filter(
            Conversation.tenant_id == tenant_id
        ).count()

        # 总消息数
        total_messages = Message.query.join(Conversation).filter(
            Conversation.tenant_id == tenant_id
        ).count()

        # 解决率（resolved / 总）
        resolved_count = Conversation.query.filter(
            Conversation.tenant_id == tenant_id,
            Conversation.resolved == True
        ).count()
        resolution_rate = round(resolved_count / total_conversations * 100, 1) if total_conversations else 0

        # 转人工率（need_human / 总）
        human_count = Conversation.query.filter(
            Conversation.tenant_id == tenant_id,
            Conversation.need_human == True
        ).count()
        human_rate = round(human_count / total_conversations * 100, 1) if total_conversations else 0

        # 平均响应时间
        avg_response = db.session.query(
            db.func.avg(Conversation.response_time)
        ).filter(
            Conversation.tenant_id == tenant_id,
            Conversation.response_time.isnot(None)
        ).scalar() or 0

        # 满意度评分
        avg_rating_val = db.session.query(
            db.func.avg(Conversation.user_rating)
        ).filter(
            Conversation.tenant_id == tenant_id,
            Conversation.user_rating.isnot(None)
        ).scalar() or 0

        return success({
            "today_conversations": today_count,
            "pending_conversations": pending_count,
            "active_conversations": active_count,
            "today_messages": today_messages_q,
            "total_conversations": total_conversations,
            "total_messages": total_messages,
            "resolution_rate": resolution_rate,
            "human_rate": human_rate,
            "avg_response_time": round(avg_response / 1000, 2) if avg_response else 0,
            "avg_rating": round(float(avg_rating_val), 1) if avg_rating_val else 0
        })

    except Exception as e:
        current_app.logger.error(f"获取客服统计失败: {str(e)}")
        return error("get_stats_failed", 500)


@bp.route("/daily", methods=["GET"])
@require_agent
def get_daily_stats():
    """获取近7天每日统计（字段与前端表格对齐）"""
    try:
        tenant_id = g.tenant_id

        result = []
        for i in range(7):
            day = datetime.utcnow() - timedelta(days=i)
            day_start = day.replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = day.replace(hour=23, minute=59, second=59, microsecond=999999)

            conversations = Conversation.query.filter(
                Conversation.tenant_id == tenant_id,
                Conversation.created_at >= day_start,
                Conversation.created_at <= day_end
            ).count()

            messages = Message.query.join(Conversation).filter(
                Conversation.tenant_id == tenant_id,
                Message.created_at >= day_start,
                Message.created_at <= day_end
            ).count()

            avg_sat = db.session.query(
                db.func.avg(Conversation.user_rating)
            ).filter(
                Conversation.tenant_id == tenant_id,
                Conversation.created_at >= day_start,
                Conversation.created_at <= day_end,
                Conversation.user_rating.isnot(None)
            ).scalar()

            result.append({
                "date": day.strftime("%Y-%m-%d"),
                "conversations": conversations,
                "messages": messages,
                "satisfaction": round(float(avg_sat), 1) if avg_sat else None
            })

        return success(result[::-1])  # 按日期正序返回

    except Exception as e:
        current_app.logger.error(f"获取每日统计失败: {str(e)}")
        return error("get_daily_stats_failed", 500)