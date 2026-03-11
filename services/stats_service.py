from extensions import db
from models.conversation import Conversation
from models.tenant import Tenant
from models.user import User
from models.message import Message
from models.agent import Agent
from datetime import datetime, timedelta
from sqlalchemy import func, extract


class StatsService:

    def __init__(self):
        pass

    # =========================
    # 系统统计
    # =========================

    def system_stats(self):
        tenants = db.session.query(Tenant).count()
        conversations = db.session.query(Conversation).count()
        users = db.session.query(User).count()
        messages = db.session.query(Message).count()

        return {
            "tenants": tenants,
            "conversations": conversations,
            "users": users,
            "messages": messages
        }

    # =========================
    # 租户统计
    # =========================

    def tenant_stats(self, tenant_id):
        conversations = (
            db.session.query(Conversation)
            .filter(Conversation.tenant_id == tenant_id)
            .count()
        )
        
        users = (
            db.session.query(User)
            .filter(User.tenant_id == tenant_id)
            .count()
        )
        
        messages = (
            db.session.query(Message)
            .join(Conversation)
            .filter(Conversation.tenant_id == tenant_id)
            .count()
        )

        return {
            "tenant_id": tenant_id,
            "conversations": conversations,
            "users": users,
            "messages": messages
        }

    # =========================
    # 今日统计
    # =========================

    def today_stats(self, tenant_id=None):
        today = datetime.utcnow().date()
        today_start = datetime.combine(today, datetime.min.time())
        tomorrow_start = today_start + timedelta(days=1)

        query = Conversation.query.filter(
            Conversation.created_at >= today_start,
            Conversation.created_at < tomorrow_start
        )
        
        if tenant_id:
            query = query.filter(Conversation.tenant_id == tenant_id)

        conversations = query.count()
        
        # 今日活跃用户
        users_query = User.query.filter(
            User.last_seen >= today_start
        )
        if tenant_id:
            users_query = users_query.filter(User.tenant_id == tenant_id)
        active_users = users_query.count()
        
        # 今日新增用户
        new_users_query = User.query.filter(
            User.first_seen >= today_start
        )
        if tenant_id:
            new_users_query = new_users_query.filter(User.tenant_id == tenant_id)
        new_users = new_users_query.count()

        return {
            "date": str(today),
            "conversations": conversations,
            "active_users": active_users,
            "new_users": new_users
        }

    # =========================
    # 概览数据
    # =========================

    def get_overview(self, tenant_id=None):
        """获取概览数据"""
        # 总数统计
        total_tenants = Tenant.query.count()
        total_agents = Agent.query.count()
        total_conversations = Conversation.query.count()
        total_users = User.query.count()
        total_messages = Message.query.count()

        # 今日数据
        today = datetime.utcnow().date()
        today_start = datetime.combine(today, datetime.min.time())
        
        today_conversations = Conversation.query.filter(
            Conversation.created_at >= today_start
        ).count()
        
        today_new_users = User.query.filter(
            User.first_seen >= today_start
        ).count()
        
        today_messages = Message.query.filter(
            Message.created_at >= today_start
        ).count()

        # 在线客服 - 修复：使用整数状态值
        # 尝试两种可能的状态值
        online_agents = Agent.query.filter_by(status=1).count()
        if online_agents == 0:
            online_agents = Agent.query.filter_by(status='online').count()
        
        # 活跃租户（今天有对话的租户）
        active_tenants = db.session.query(Conversation.tenant_id)\
            .filter(Conversation.created_at >= today_start)\
            .distinct().count()

        # 平均响应时间（毫秒）
        avg_response = db.session.query(
            func.avg(Conversation.response_time)
        ).scalar() or 0

        # 解决率
        resolved = Conversation.query.filter_by(resolved=True).count()
        resolution_rate = (resolved / total_conversations * 100) if total_conversations > 0 else 0

        # 转人工率
        need_human = Conversation.query.filter_by(need_human=True).count()
        human_rate = (need_human / total_conversations * 100) if total_conversations > 0 else 0

        return {
            "total": {
                "tenants": total_tenants,
                "agents": total_agents,
                "conversations": total_conversations,
                "users": total_users,
                "messages": total_messages
            },
            "today": {
                "conversations": today_conversations,
                "new_users": today_new_users,
                "messages": today_messages
            },
            "status": {
                "online_agents": online_agents,
                "active_tenants": active_tenants,
                "avg_response_time": round(avg_response / 1000, 2) if avg_response else 0,  # 转换为秒
                "resolution_rate": round(resolution_rate, 2),
                "human_rate": round(human_rate, 2)
            }
        }

    # =========================
    # 趋势数据
    # =========================

    def get_trend(self, days=7, tenant_id=None):
        """获取趋势数据"""
        end_date = datetime.utcnow().date()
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
            if tenant_id:
                conv_query = conv_query.filter_by(tenant_id=tenant_id)
            conversations = conv_query.count()

            # 新增用户
            user_query = User.query.filter(
                User.first_seen >= date_start,
                User.first_seen < date_end
            )
            if tenant_id:
                user_query = user_query.filter_by(tenant_id=tenant_id)
            new_users = user_query.count()

            # 消息数
            msg_query = Message.query.filter(
                Message.created_at >= date_start,
                Message.created_at < date_end
            )
            if tenant_id:
                msg_query = msg_query.join(Conversation).filter(Conversation.tenant_id == tenant_id)
            messages = msg_query.count()

            trend_data.append({
                "date": date.isoformat(),
                "conversations": conversations,
                "new_users": new_users,
                "messages": messages
            })

        return {
            "trend": trend_data,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat()
        }

    # =========================
    # 租户排行
    # =========================

    def get_tenant_ranking(self, limit=10):
        """获取租户使用量排行"""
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

        return result

    # =========================
    # 对话分析
    # =========================

    def get_conversation_analysis(self, tenant_id=None):
        """获取对话分析数据"""
        query = Conversation.query
        
        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)

        # 状态分布
        status_dist = {}
        for status in ['active', 'resolved', 'pending', 'closed']:
            count = query.filter_by(status=status).count()
            if count > 0:
                status_dist[status] = count

        # 意图分布
        intent_dist = db.session.query(
            Conversation.intent_type,
            func.count(Conversation.id).label('count')
        )
        if tenant_id:
            intent_dist = intent_dist.filter_by(tenant_id=tenant_id)
        intent_dist = intent_dist.filter(Conversation.intent_type.isnot(None))\
            .group_by(Conversation.intent_type)\
            .order_by(func.count(Conversation.id).desc())\
            .limit(10).all()

        # 小时分布
        hour_dist = db.session.query(
            extract('hour', Conversation.created_at).label('hour'),
            func.count(Conversation.id).label('count')
        )
        if tenant_id:
            hour_dist = hour_dist.filter_by(tenant_id=tenant_id)
        hour_dist = hour_dist.group_by('hour').order_by('hour').all()

        return {
            "status_distribution": status_dist,
            "intent_distribution": [{"intent": i[0] or "未知", "count": i[1]} for i in intent_dist],
            "hour_distribution": [{"hour": int(h[0]), "count": h[1]} for h in hour_dist]
        }

    # =========================
    # 用户分析 - 修复版
    # =========================

    def get_user_analysis(self, tenant_id=None, days=30):
        """获取用户分析数据"""
        since_date = datetime.utcnow() - timedelta(days=days)
        
        query = User.query
        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)

        # 新增用户趋势 - 使用 first_seen 而不是 created_at
        daily_new = db.session.query(
            func.date(User.first_seen).label('date'),
            func.count(User.id).label('count')
        ).filter(User.first_seen >= since_date)
        if tenant_id:
            daily_new = daily_new.filter_by(tenant_id=tenant_id)
        daily_new = daily_new.group_by('date').order_by('date').all()

        # 用户等级分布
        level_dist = query.group_by(User.user_level)\
            .with_entities(User.user_level, func.count(User.id)).all()

        # 在线用户数
        online_users = query.filter_by(is_online=True).count()

        # 活跃用户（最近7天）
        week_ago = datetime.utcnow() - timedelta(days=7)
        active_users = query.filter(User.last_seen >= week_ago).count()

        # 用户来源分布（如果有 source 字段）
        source_dist = []
        if hasattr(User, 'source'):
            source_dist = query.group_by(User.source)\
                .with_entities(User.source, func.count(User.id)).all()

        return {
            "total_users": query.count(),
            "online_users": online_users,
            "active_users": active_users,
            "daily_new_users": [{"date": str(d[0]), "count": d[1]} for d in daily_new],
            "level_distribution": [{"level": l[0] or "normal", "count": l[1]} for l in level_dist],
            "source_distribution": [{"source": s[0] or "unknown", "count": s[1]} for s in source_dist]
        }

    # =========================
    # 消息分析
    # =========================

    def get_message_analysis(self, tenant_id=None):
        """获取消息分析数据"""
        # 构建消息查询
        message_query = db.session.query(Message)
        
        if tenant_id:
            message_query = message_query.join(Conversation).filter(
                Conversation.tenant_id == tenant_id
            )
        
        # 总消息数
        total_messages = message_query.count()
        
        # 消息方向分布
        direction_dist = message_query.with_entities(
            Message.direction,
            func.count(Message.id).label('count')
        ).group_by(Message.direction).all()

        # 内容类型分布
        content_type_dist = message_query.with_entities(
            Message.content_type,
            func.count(Message.id).label('count')
        ).group_by(Message.content_type).all()

        # 平均会话消息数
        avg_messages_query = db.session.query(
            func.avg(Conversation.message_count)
        )
        if tenant_id:
            avg_messages_query = avg_messages_query.filter_by(tenant_id=tenant_id)
        avg_messages = avg_messages_query.scalar() or 0

        return {
            "total_messages": total_messages,
            "direction_distribution": [
                {"direction": d[0] or "unknown", "count": d[1]} 
                for d in direction_dist
            ],
            "content_type_distribution": [
                {"type": t[0] or "text", "count": t[1]} 
                for t in content_type_dist
            ],
            "avg_messages_per_conversation": round(avg_messages, 2)
        }