# tasks/report.py
"""
报表生成定时任务
"""
import logging
from celery import shared_task
from datetime import datetime, timedelta

from extensions import db
from models.conversation import Conversation
from models.message import Message
from models.tenant import Tenant

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    name='tasks.report.generate_daily_report'
)
def generate_daily_report(self, report_type: str = "daily"):
    """
    生成日报
    
    Args:
        report_type: 报表类型
        
    Returns:
        报表数据
    """
    try:
        today = datetime.utcnow().date()
        yesterday = today - timedelta(days=1)
        yesterday_start = datetime.combine(yesterday, datetime.min.time())
        yesterday_end = datetime.combine(yesterday, datetime.max.time())
        
        # 统计昨日数据
        total_conversations = Conversation.query.filter(
            Conversation.created_at >= yesterday_start,
            Conversation.created_at <= yesterday_end
        ).count()
        
        total_messages = Message.query.filter(
            Message.created_at >= yesterday_start,
            Message.created_at <= yesterday_end
        ).count()
        
        active_tenants = db.session.query(Conversation.tenant_id).filter(
            Conversation.created_at >= yesterday_start,
            Conversation.created_at <= yesterday_end
        ).distinct().count()
        
        report = {
            'date': yesterday.isoformat(),
            'report_type': report_type,
            'total_conversations': total_conversations,
            'total_messages': total_messages,
            'active_tenants': active_tenants,
            'generated_at': datetime.utcnow().isoformat()
        }
        
        logger.info(f"Generated {report_type} report: {report}")
        
        # TODO: 发送报告邮件或保存到数据库
        
        return report
        
    except Exception as e:
        logger.error(f"Generate report failed: {e}")
        raise


@shared_task(
    bind=True,
    name='tasks.report.generate_weekly_report'
)
def generate_weekly_report(self, report_type: str = "weekly"):
    """
    生成周报
    """
    try:
        end_date = datetime.utcnow().date()
        start_date = end_date - timedelta(days=7)
        start_datetime = datetime.combine(start_date, datetime.min.time())
        end_datetime = datetime.combine(end_date, datetime.max.time())
        
        # 统计近7天数据
        daily_stats = []
        for i in range(7):
            day = start_date + timedelta(days=i)
            day_start = datetime.combine(day, datetime.min.time())
            day_end = datetime.combine(day, datetime.max.time())
            
            conversations = Conversation.query.filter(
                Conversation.created_at >= day_start,
                Conversation.created_at <= day_end
            ).count()
            
            messages = Message.query.filter(
                Message.created_at >= day_start,
                Message.created_at <= day_end
            ).count()
            
            daily_stats.append({
                'date': day.isoformat(),
                'conversations': conversations,
                'messages': messages
            })
        
        # 各租户统计
        tenants = Tenant.query.filter_by(status=1).all()
        tenant_stats = []
        for tenant in tenants[:10]:  # 取前10
            conv_count = Conversation.query.filter(
                Conversation.tenant_id == tenant.id,
                Conversation.created_at >= start_datetime,
                Conversation.created_at <= end_datetime
            ).count()
            
            if conv_count > 0:
                tenant_stats.append({
                    'tenant_id': tenant.id,
                    'tenant_name': tenant.platform_name,
                    'conversations': conv_count
                })
        
        tenant_stats.sort(key=lambda x: x['conversations'], reverse=True)
        
        report = {
            'report_type': report_type,
            'period': {
                'start': start_date.isoformat(),
                'end': end_date.isoformat()
            },
            'daily_stats': daily_stats,
            'top_tenants': tenant_stats[:5],
            'generated_at': datetime.utcnow().isoformat()
        }
        
        logger.info(f"Generated weekly report: {len(daily_stats)} days, {len(tenant_stats)} active tenants")
        
        return report
        
    except Exception as e:
        logger.error(f"Generate weekly report failed: {e}")
        raise