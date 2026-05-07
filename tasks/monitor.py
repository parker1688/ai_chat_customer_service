# tasks/monitor.py
"""
健康检查定时任务
"""
import logging
import platform
from celery import shared_task
from datetime import datetime

from extensions import db, redis_client
from services.chat_service import chat_service

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    name='tasks.monitor.health_check'
)
def health_check(self):
    """
    系统健康检查
    
    Returns:
        健康状态
    """
    try:
        status = {
            'timestamp': datetime.utcnow().isoformat(),
            'hostname': platform.node(),
            'checks': {}
        }
        
        # 检查数据库
        try:
            db.session.execute("SELECT 1").scalar()
            status['checks']['database'] = {'status': 'ok'}
        except Exception as e:
            status['checks']['database'] = {'status': 'error', 'error': str(e)}
        
        # 检查 Redis
        try:
            if redis_client:
                redis_client.ping()
                status['checks']['redis'] = {'status': 'ok'}
            else:
                status['checks']['redis'] = {'status': 'not_configured'}
        except Exception as e:
            status['checks']['redis'] = {'status': 'error', 'error': str(e)}
        
        # 检查 Chat Service
        try:
            chat_health = chat_service.health_check() if chat_service else None
            status['checks']['chat_service'] = {'status': 'ok', 'details': chat_health}
        except Exception as e:
            status['checks']['chat_service'] = {'status': 'error', 'error': str(e)}
        
        # 整体状态
        errors = [k for k, v in status['checks'].items() if v.get('status') == 'error']
        status['status'] = 'error' if errors else 'ok'
        
        if errors:
            logger.warning(f"Health check failed: {errors}")
        else:
            logger.info("Health check passed")
        
        return status
        
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return {'status': 'error', 'error': str(e)}