# cache.py
import json
import time
import redis
from flask import current_app

from extensions import redis_client
from utils.logger import logger


class CacheManager:
    """
    缓存管理器 - 增强版
    支持自动降级、错误恢复、监控
    """

    def __init__(self, redis_client_instance: redis.Redis = None):
        """
        初始化缓存管理器
        
        Args:
            redis_client_instance: Redis客户端实例，如果不提供则使用全局redis_client
        """
        # 自动使用 extensions.redis_client
        self.redis = redis_client_instance or redis_client
        
        # 统计信息
        self.hit = 0
        self.miss = 0
        self.error_count = 0
        
        # 内存缓存后备（当Redis不可用时使用）
        self._memory_cache = {}
        
        # 检查Redis是否可用
        self.redis_available = self._check_redis()
        
        if not self.redis_available:
            logger.warning("Redis unavailable, using memory cache fallback")
            
    def _check_redis(self) -> bool:
        """检查Redis是否可用"""
        if self.redis is None:
            return False
            
        try:
            self.redis.ping()
            return True
        except Exception as e:
            logger.error(f"Redis ping failed: {e}")
            return False

    # -------------------------
    # 基础操作
    # -------------------------

    def get(self, key: str):
        """
        获取缓存值
        
        Args:
            key: 缓存键
            
        Returns:
            缓存的值，不存在返回None
        """
        # 先尝试Redis
        if self.redis_available:
            try:
                value = self.redis.get(key)

                if value is None:
                    self.miss += 1
                    # 尝试从内存缓存获取
                    return self._get_from_memory(key)

                self.hit += 1
                
                # 尝试JSON解析，如果不是JSON就原样返回
                try:
                    return json.loads(value)
                except (json.JSONDecodeError, TypeError):
                    return value

            except Exception as e:
                self.error_count += 1
                logger.error(f"Redis get error: {key} - {e}")
                # 出错时标记Redis不可用，下次直接用内存
                self.redis_available = False
                return self._get_from_memory(key)
        
        # Redis不可用，使用内存缓存
        return self._get_from_memory(key)
    
    def _get_from_memory(self, key: str):
        """从内存缓存获取"""
        if key in self._memory_cache:
            item = self._memory_cache[key]
            if item['expire'] == 0 or item['expire'] > time.time():
                self.hit += 1
                return item['value']
            else:
                # 过期删除
                del self._memory_cache[key]
                self.miss += 1
                return None
        self.miss += 1
        return None

    def set(self, key: str, value, ttl: int = 300) -> bool:
        """
        设置缓存
        
        Args:
            key: 缓存键
            value: 缓存值
            ttl: 过期时间（秒）
            
        Returns:
            bool: 是否设置成功
        """
        success = False
        
        # 序列化值
        try:
            if isinstance(value, (dict, list, tuple)):
                value_str = json.dumps(value, ensure_ascii=False)
            else:
                value_str = str(value)
        except Exception as e:
            logger.error(f"Cache serialization error: {e}")
            value_str = str(value)
        
        # 尝试写入Redis
        if self.redis_available:
            try:
                # 使用 setex 方法（标准Redis方法）
                self.redis.setex(key, ttl, value_str)
                success = True
                logger.debug(f"Cache set success: {key}")
            except Exception as e:
                self.error_count += 1
                logger.error(f"Redis set error: {key} - {e}")
                self.redis_available = False
                # 失败后写入内存缓存
                self._set_to_memory(key, value, ttl)
                success = False
        
        # 总是写入内存缓存（作为备份）
        self._set_to_memory(key, value, ttl)
        
        return success
    
    def _set_to_memory(self, key: str, value, ttl: int):
        """写入内存缓存"""
        self._memory_cache[key] = {
            'value': value,
            'expire': time.time() + ttl if ttl > 0 else 0
        }

    def delete(self, key: str) -> bool:
        """
        删除缓存
        
        Args:
            key: 缓存键
            
        Returns:
            bool: 是否删除成功
        """
        # 从内存缓存删除
        if key in self._memory_cache:
            del self._memory_cache[key]
        
        # 从Redis删除
        if self.redis_available:
            try:
                self.redis.delete(key)
                return True
            except Exception as e:
                logger.error(f"Redis delete error: {key} - {e}")
                self.redis_available = False
                return False
        
        return True

    def exists(self, key: str) -> bool:
        """
        检查键是否存在
        
        Args:
            key: 缓存键
            
        Returns:
            bool: 是否存在
        """
        # 检查内存缓存
        if key in self._memory_cache:
            item = self._memory_cache[key]
            if item['expire'] == 0 or item['expire'] > time.time():
                return True
            else:
                del self._memory_cache[key]
        
        # 检查Redis
        if self.redis_available:
            try:
                return bool(self.redis.exists(key))
            except Exception as e:
                logger.error(f"Redis exists error: {key} - {e}")
                self.redis_available = False
        
        return False

    def incr(self, key: str, amount: int = 1) -> int:
        """
        自增
        
        Args:
            key: 缓存键
            amount: 增加数量
            
        Returns:
            int: 自增后的值
        """
        if self.redis_available:
            try:
                return self.redis.incrby(key, amount)
            except Exception as e:
                logger.error(f"Redis incr error: {key} - {e}")
                self.redis_available = False
        
        # Redis不可用，使用内存自增
        current = self._get_from_memory(key)
        if current is None:
            new_value = amount
        else:
            try:
                new_value = int(current) + amount
            except:
                new_value = amount
        
        self._set_to_memory(key, new_value, 86400)  # 默认1天
        return new_value

    def expire(self, key: str, ttl: int):
        """
        设置过期时间
        
        Args:
            key: 缓存键
            ttl: 过期时间（秒）
        """
        # 更新内存缓存过期时间
        if key in self._memory_cache:
            self._memory_cache[key]['expire'] = time.time() + ttl
        
        # 更新Redis过期时间
        if self.redis_available:
            try:
                self.redis.expire(key, ttl)
            except Exception as e:
                logger.error(f"Redis expire error: {key} - {e}")
                self.redis_available = False

    # -------------------------
    # 租户隔离
    # -------------------------

    def get_tenant_key(self, tenant_id: int, key: str) -> str:
        """
        生成租户隔离的缓存键
        
        Args:
            tenant_id: 租户ID
            key: 原始键
            
        Returns:
            str: 租户隔离后的键
        """
        return f"tenant:{tenant_id}:{key}"

    # -------------------------
    # 批量操作
    # -------------------------

    def clear_pattern(self, pattern: str):
        """
        按模式批量删除缓存
        
        Args:
            pattern: 匹配模式，如 "tenant:123:*"
        """
        # 清空内存缓存（简单处理，不清空具体模式）
        self._memory_cache.clear()
        
        # 清空Redis
        if self.redis_available:
            try:
                keys = self.redis.scan_iter(match=pattern)
                for k in keys:
                    self.redis.delete(k)
                logger.info(f"Cleared cache pattern: {pattern}")
            except Exception as e:
                logger.error(f"Redis clear pattern error: {pattern} - {e}")
                self.redis_available = False

    def clear_all(self):
        """清空所有缓存"""
        self._memory_cache.clear()
        
        if self.redis_available:
            try:
                self.redis.flushdb()
                logger.info("Cleared all cache")
            except Exception as e:
                logger.error(f"Redis flush error: {e}")
                self.redis_available = False

    # -------------------------
    # 统计信息
    # -------------------------

    def stats(self) -> dict:
        """
        获取缓存统计信息
        
        Returns:
            dict: 统计信息
        """
        total = self.hit + self.miss
        hit_rate = self.hit / total if total > 0 else 0
        
        # 获取Redis信息
        redis_info = {}
        if self.redis_available:
            try:
                info = self.redis.info()
                redis_info = {
                    'used_memory': info.get('used_memory_human', 'N/A'),
                    'connected_clients': info.get('connected_clients', 0),
                    'total_keys': len(self.redis.keys('*'))
                }
            except:
                redis_info = {'error': 'Failed to get Redis info'}
        
        return {
            'hit': self.hit,
            'miss': self.miss,
            'total': total,
            'hit_rate': round(hit_rate, 4),
            'error_count': self.error_count,
            'redis_available': self.redis_available,
            'memory_cache_size': len(self._memory_cache),
            'redis_info': redis_info
        }

    def reset_stats(self):
        """重置统计信息"""
        self.hit = 0
        self.miss = 0
        self.error_count = 0


# -------------------------
# Flask 获取缓存实例
# -------------------------

def get_cache():
    """获取当前应用的缓存实例"""
    return current_app.extensions.get("cache_manager")


# 创建全局缓存实例（方便直接导入使用）
cache = CacheManager()

_STATS_CACHE_NAMESPACE_KEY = "stats:admin:namespace:version"
_STATS_CACHE_NAMESPACE_TTL = 30 * 24 * 60 * 60


def _stats_tenant_namespace_key(tenant_id: int) -> str:
    return f"stats:admin:tenant:{tenant_id}:namespace:version"


def get_stats_cache_version(tenant_id: int = None) -> int:
    """获取统计缓存命名空间版本。tenant_id 为空时返回全局版本。"""
    key = _STATS_CACHE_NAMESPACE_KEY if tenant_id is None else _stats_tenant_namespace_key(tenant_id)
    current = cache.get(key)
    try:
        version = int(current)
    except (TypeError, ValueError):
        version = 1
        cache.set(key, version, ttl=_STATS_CACHE_NAMESPACE_TTL)
    return max(version, 1)


def bump_stats_cache_version(tenant_id: int = None) -> int:
    """递增统计缓存命名空间版本。tenant_id 不为空时会同时递增全局与租户版本。"""
    next_global_version = cache.incr(_STATS_CACHE_NAMESPACE_KEY, 1)
    try:
        next_global_version = int(next_global_version)
    except (TypeError, ValueError):
        next_global_version = 1
    cache.expire(_STATS_CACHE_NAMESPACE_KEY, _STATS_CACHE_NAMESPACE_TTL)

    if tenant_id is not None:
        tenant_key = _stats_tenant_namespace_key(tenant_id)
        tenant_next_version = cache.incr(tenant_key, 1)
        try:
            tenant_next_version = int(tenant_next_version)
        except (TypeError, ValueError):
            tenant_next_version = 1
        cache.expire(tenant_key, _STATS_CACHE_NAMESPACE_TTL)
        return max(tenant_next_version, 1)

    return max(next_global_version, 1)