# api/admin/stats.py

from flask import Blueprint, request, g, current_app, make_response, Response
from flasgger import swag_from
from middleware.auth import require_admin
from services.stats_service import StatsService
from datetime import datetime, timedelta
from sqlalchemy import func
from models import Conversation, Tenant, Agent, KnowledgeBase, Message, User
from extensions import db
import csv
from io import StringIO
import traceback

bp = Blueprint("admin_stats", __name__, url_prefix="/api/admin/stats")
stats_service = StatsService()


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


@bp.route("/overview", methods=["GET"])
@require_admin
def get_overview():
    """
    获取系统概览数据
    """
    try:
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

        return success({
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
        days = int(request.args.get("days", 7))
        tenant_id = request.args.get("tenant_id", type=int)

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

        return success({
            "trend": trend_data,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat()
        })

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
        limit = int(request.args.get("limit", 10))
        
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

        return success(result)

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

        return success({
            "status_distribution": status_counts,
            "intent_distribution": intent_distribution
        })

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
        days = int(request.args.get("days", 30))
        
        result = stats_service.get_user_analysis(tenant_id, days)
        return success(result)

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
        
        result = stats_service.get_message_analysis(tenant_id)
        return success(result)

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

        return success({
            "avg_response_time": round(avg_response / 1000, 2),
            "resolution_rate": round(resolution_rate, 2),
            "human_rate": round(human_rate, 2),
            "avg_rating": round(avg_rating, 2)
        })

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
        limit = int(request.args.get("limit", 20))
        tenant_id = request.args.get("tenant_id", type=int)
        
        # 构建时间条件
        if start_date and end_date:
            try:
                start = datetime.strptime(start_date, '%Y-%m-%d')
                end = datetime.strptime(end_date, '%Y-%m-%d') + timedelta(days=1)
            except ValueError:
                return error("日期格式错误，应为 YYYY-MM-DD", 400)
        elif days:
            start = datetime.utcnow() - timedelta(days=days)
            end = datetime.utcnow()
        else:
            start = datetime.utcnow() - timedelta(days=30)
            end = datetime.utcnow()
        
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
        
        return success(hot_keywords)
        
    except Exception as e:
        current_app.logger.error(f"获取热门关键词失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return success([])  # 出错时返回空列表


@bp.route("/quality", methods=["GET"])
@require_admin
def get_quality_analysis():
    """获取服务质量分析数据"""
    try:
        days = int(request.args.get("days", 30))
        tenant_id = request.args.get("tenant_id", type=int)
        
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
        
        return success({
            'period_days': days,
            'total_conversations': total_conversations,
            'avg_satisfaction': round(avg_satisfaction, 2),
            'satisfaction_distribution': satisfaction_dist,
            'resolution_rate': round(resolution_rate, 2),
            'human_rate': round(human_rate, 2),
            'avg_response_time': round(avg_response / 1000, 2) if avg_response else 0
        })
    except Exception as e:
        current_app.logger.error(f"获取质量分析失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_quality_analysis_failed", 500)


@bp.route("/retention", methods=["GET"])
@require_admin
def get_user_retention():
    """获取用户留存率分析"""
    try:
        days = int(request.args.get("days", 30))
        tenant_id = request.args.get("tenant_id", type=int)
        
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
        
        return success({
            'retention': retention_data
        })
    except Exception as e:
        current_app.logger.error(f"获取用户留存失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_user_retention_failed", 500)


@bp.route("/realtime", methods=["GET"])
@require_admin
def get_realtime_stats():
    """获取实时在线统计数据"""
    try:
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
        
        return success({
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
    except Exception as e:
        current_app.logger.error(f"获取实时数据失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())  # 添加详细堆栈
        return error("get_realtime_stats_failed", 500)