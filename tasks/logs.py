# tasks/logs.py
"""
日志清理定时任务
"""
import logging
from celery import shared_task
from datetime import datetime, timedelta

from extensions import db
from models.operation_log import OperationLog, LoginLog

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    name='tasks.logs.cleanup_old_logs'
)
def cleanup_old_logs(self, days: int = 90):
    """
    清理旧日志
    
    Args:
        days: 保留天数
        
    Returns:
        清理结果
    """
    try:
        cutoff = datetime.utcnow() - timedelta(days=days)
        
        # 清理操作日志
        op_deleted = OperationLog.query.filter(
            OperationLog.operation_time < cutoff
        ).delete(synchronize_session=False)
        
        # 清理登录日志
        login_deleted = LoginLog.query.filter(
            LoginLog.login_time < cutoff
        ).delete(synchronize_session=False)
        
        db.session.commit()
        
        logger.info(f"Cleaned up logs: operation={op_deleted}, login={login_deleted}")
        
        return {
            'operation_logs_deleted': op_deleted,
            'login_logs_deleted': login_deleted
        }
        
    except Exception as e:
        logger.error(f"Cleanup old logs failed: {e}")
        db.session.rollback()
        raise