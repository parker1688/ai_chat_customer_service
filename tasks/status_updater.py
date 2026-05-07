# tasks/status_updater.py
"""
会话状态更新定时任务
"""
import logging
from celery import shared_task
from datetime import datetime, timedelta

from extensions import db
from models import Conversation

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
    name='tasks.status_updater.update_offline_conversations'
)
def update_offline_conversations(self, timeout_minutes: int = 2):
    """
    批量更新超时会话状态
    
    Args:
        timeout_minutes: 超时时间（分钟）
        
    Returns:
        更新的会话数量
    """
    try:
        timeout = datetime.utcnow() - timedelta(minutes=timeout_minutes)
        
        # 批量更新
        updated = Conversation.query.filter(
            Conversation.status == 'active',
            Conversation.last_user_activity < timeout
        ).update(
            {'status': 'offline'},
            synchronize_session=False
        )
        
        if updated:
            db.session.commit()
            logger.info(f"Updated {updated} conversations to offline (timeout: {timeout_minutes} min)")
        
        return updated
        
    except Exception as e:
        logger.error(f"Update offline conversations failed: {e}")
        db.session.rollback()
        raise


@shared_task(
    bind=True,
    name='tasks.status_updater.cleanup_old_conversations'
)
def cleanup_old_conversations(self, days: int = 30):
    """
    清理旧会话（软删除或归档）
    
    Args:
        days: 保留天数
        
    Returns:
        清理的会话数量
    """
    try:
        cutoff = datetime.utcnow() - timedelta(days=days)
        
        # 将旧会话标记为已关闭
        updated = Conversation.query.filter(
            Conversation.status.in_(['resolved', 'closed']),
            Conversation.created_at < cutoff,
            Conversation.resolved == True
        ).update(
            {'status': 'archived'},
            synchronize_session=False
        )
        
        if updated:
            db.session.commit()
            logger.info(f"Archived {updated} old conversations (older than {days} days)")
        
        return updated
        
    except Exception as e:
        logger.error(f"Cleanup old conversations failed: {e}")
        db.session.rollback()
        raise