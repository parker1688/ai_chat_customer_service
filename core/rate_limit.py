# core/rate_limit.py
import redis
import time
from flask import current_app

# 进程内回退桶（Redis 不可用时）
_local_bucket = {}

# 全局变量，延迟初始化
_redis_client = None


def get_redis_client():
    """延迟获取Redis客户端，从Flask配置读取"""
    global _redis_client
    if _redis_client is None:
        try:
            from flask import current_app
            
            redis_url = current_app.config.get("REDIS_URL", "redis://localhost:6379/1")
            # 支持 Redis URL 格式
            _redis_client = redis.Redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5,
                retry_on_timeout=True
            )
            # 测试连接
            _redis_client.ping()
        except Exception as e:
            print(f"⚠️ Redis connection failed for rate limit: {e}")
            _redis_client = None
    return _redis_client


DEFAULT_LIMIT = 20  # 每秒20次


def _incr_with_expire(key, ttl_seconds):
    """
    统一计数入口：优先 Redis，失败时降级到进程内计数。
    返回 (count, backend) backend in {'redis', 'local'}
    """
    now = int(time.time())
    redis_client = get_redis_client()

    if redis_client:
        try:
            count = redis_client.incr(key)
            if count == 1:
                redis_client.expire(key, ttl_seconds)
            return int(count), "redis"
        except Exception:
            pass

    # local fallback
    item = _local_bucket.get(key)
    if not item or item["expire_at"] <= now:
        _local_bucket[key] = {
            "count": 1,
            "expire_at": now + ttl_seconds,
        }
        return 1, "local"

    item["count"] += 1
    return item["count"], "local"


def check_rate_limit(tenant_id, limit=None):
    """
    检查租户是否超过频率限制
    
    Args:
        tenant_id: 租户ID
        limit: 限制次数（每秒），默认使用 DEFAULT_LIMIT
        
    Returns:
        bool: True 表示未超限，False 表示已超限
    """
    if limit is None:
        limit = DEFAULT_LIMIT
    
    # 尝试从配置获取限流值
    try:
        from flask import current_app
        config_limit = current_app.config.get("RATE_LIMIT_PER_MINUTE")
        if config_limit:
            # 转换为每秒
            limit = config_limit // 60
    except (ImportError, RuntimeError):
        pass
    
    try:
        key = f"ai_rate:{tenant_id}:{int(time.time())}"
        count, _ = _incr_with_expire(key, 1)
        return count <= limit
    except Exception as e:
        print(f"⚠️ Rate limit check failed: {e}")
        return True


def check_layered_rate_limit(
    tenant_id,
    endpoint,
    total_limit_per_minute=None,
    endpoint_limit_per_minute=None,
):
    """
    分层限流：租户总量 + 租户-端点。

    Returns:
        (allowed: bool, retry_after_seconds: int)
    """
    try:
        if total_limit_per_minute is None:
            total_limit_per_minute = int(current_app.config.get("RATE_LIMIT_PER_MINUTE", 60))
        if endpoint_limit_per_minute is None:
            endpoint_limit_per_minute = int(
                current_app.config.get("RATE_LIMIT_ENDPOINT_PER_MINUTE", max(1, total_limit_per_minute // 2))
            )

        # <=0 视为关闭
        if total_limit_per_minute <= 0 or endpoint_limit_per_minute <= 0:
            return True, 0

        now = int(time.time())
        minute_slot = now // 60
        safe_endpoint = str(endpoint or "unknown").replace(" ", "_")

        total_key = f"ai_rate:minute:{tenant_id}:{minute_slot}"
        endpoint_key = f"ai_rate:minute:{tenant_id}:{safe_endpoint}:{minute_slot}"

        total_count, _ = _incr_with_expire(total_key, 60)
        if total_count > total_limit_per_minute:
            return False, 60 - (now % 60)

        endpoint_count, _ = _incr_with_expire(endpoint_key, 60)
        if endpoint_count > endpoint_limit_per_minute:
            return False, 60 - (now % 60)

        return True, 0
    except Exception:
        return True, 0


def get_remaining_quota(tenant_id):
    """
    获取剩余请求次数
    
    Args:
        tenant_id: 租户ID
        
    Returns:
        int: 剩余次数
    """
    redis_client = get_redis_client()
    
    if not redis_client:
        return DEFAULT_LIMIT
    
    try:
        key = f"ai_rate:{tenant_id}:{int(time.time())}"
        count = redis_client.get(key)
        count = int(count) if count else 0
        
        limit = DEFAULT_LIMIT
        try:
            from flask import current_app
            config_limit = current_app.config.get("RATE_LIMIT_PER_MINUTE")
            if config_limit:
                limit = config_limit // 60
        except:
            pass
        
        return max(0, limit - count)
        
    except Exception as e:
        print(f"⚠️ Get remaining quota failed: {e}")
        return DEFAULT_LIMIT


def reset_rate_limit(tenant_id):
    """
    重置租户的频率限制
    
    Args:
        tenant_id: 租户ID
        
    Returns:
        bool: 是否成功
    """
    redis_client = get_redis_client()
    
    if not redis_client:
        return False
    
    try:
        key = f"ai_rate:{tenant_id}:{int(time.time())}"
        redis_client.delete(key)
        return True
    except Exception as e:
        print(f"⚠️ Reset rate limit failed: {e}")
        return False