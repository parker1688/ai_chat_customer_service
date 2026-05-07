# tasks/cache.py
"""
缓存清理定时任务
"""
import logging
from celery import shared_task
from datetime import datetime

from extensions import redis_client
from core.cache import get_cache

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    name='tasks.cache.cleanup_expired_cache'
)
def cleanup_expired_cache(self):
    """
    清理过期缓存
    """
    try:
        if not redis_client:
            logger.warning("Redis not available, skip cache cleanup")
            return {'status': 'skipped', 'reason': 'redis_not_available'}
        
        # 获取缓存统计
        info = redis_client.info()
        keyspace = redis_client.info('keyspace')
        
        # 清理过期的键（Redis 会自动清理，这里只是记录统计）
        expired_keys = info.get('expired_keys', 0)
        
        logger.info(f"Cache stats: {info.get('keyspace_hits', 0)} hits, "
                   f"{info.get('keyspace_misses', 0)} misses, "
                   f"{expired_keys} expired keys")
        
        return {
            'status': 'ok',
            'hits': info.get('keyspace_hits', 0),
            'misses': info.get('keyspace_misses', 0),
            'expired_keys': expired_keys,
            'keyspace': keyspace
        }
        
    except Exception as e:
        logger.error(f"Cache cleanup failed: {e}")
        return {'status': 'error', 'error': str(e)}