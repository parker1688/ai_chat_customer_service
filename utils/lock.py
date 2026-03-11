# -*- coding: utf-8 -*-
"""
分布式锁工具
基于 Redis 实现的分布式锁装饰器
"""
import functools
import hashlib
import time
import logging
from typing import Optional, Callable

from extensions import redis_client

logger = logging.getLogger(__name__)


class RedisLock:
    """Redis 分布式锁"""

    def __init__(self, lock_key: str, timeout: int = 60, blocking: bool = True):
        """
        初始化锁
        
        Args:
            lock_key: 锁的键名
            timeout: 锁的超时时间（秒）
            blocking: 是否阻塞等待（如果为False，获取不到锁立即返回）
        """
        self.lock_key = f"lock:{lock_key}"
        self.timeout = timeout
        self.blocking = blocking
        self.acquired = False

    def __enter__(self):
        """获取锁"""
        if not redis_client:
            logger.warning("Redis not available, lock disabled")
            self.acquired = True
            return self

        try:
            # 使用 setnx 命令尝试获取锁
            if redis_client.setnx(self.lock_key, 1):
                # 设置过期时间
                redis_client.expire(self.lock_key, self.timeout)
                self.acquired = True
                logger.debug(f"Lock acquired: {self.lock_key}")
            else:
                if self.blocking:
                    # 阻塞等待，最多等待 timeout 秒
                    start_time = time.time()
                    while time.time() - start_time < self.timeout:
                        if redis_client.setnx(self.lock_key, 1):
                            redis_client.expire(self.lock_key, self.timeout)
                            self.acquired = True
                            logger.debug(f"Lock acquired after waiting: {self.lock_key}")
                            break
                        time.sleep(0.1)
                else:
                    logger.debug(f"Lock not acquired (non-blocking): {self.lock_key}")
        except Exception as e:
            logger.error(f"Error acquiring lock {self.lock_key}: {e}")

        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """释放锁"""
        if not redis_client or not self.acquired:
            return

        try:
            redis_client.delete(self.lock_key)
            logger.debug(f"Lock released: {self.lock_key}")
        except Exception as e:
            logger.error(f"Error releasing lock {self.lock_key}: {e}")

    def __bool__(self):
        """判断是否成功获取锁"""
        return self.acquired


def redis_lock(key_func: Optional[Callable] = None, 
               timeout: int = 60, 
               blocking: bool = True):
    """
    分布式锁装饰器
    
    Args:
        key_func: 生成锁键名的函数，接收被装饰函数的参数
        timeout: 锁超时时间（秒）
        blocking: 是否阻塞等待
    
    Usage:
        @redis_lock(key_func=lambda tenant_id: f"learn:tenant:{tenant_id}")
        def run_learning(self, tenant_id):
            pass
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            # 生成锁键名
            if key_func:
                lock_key = key_func(*args, **kwargs)
            else:
                # 默认使用函数名和参数生成键名
                func_name = func.__name__
                args_str = str(args) + str(sorted(kwargs.items()))
                lock_key = f"{func_name}:{hashlib.md5(args_str.encode()).hexdigest()[:16]}"
            
            # 获取锁并执行函数
            with RedisLock(lock_key, timeout, blocking) as lock:
                if lock:
                    return func(*args, **kwargs)
                else:
                    logger.warning(f"Failed to acquire lock for {func_name}")
                    raise Exception(f"无法获取锁 {lock_key}，请稍后重试")
        
        return wrapper
    
    # 如果直接使用 @redis_lock 而不带参数
    if callable(key_func):
        func = key_func
        key_func = None
        return decorator(func)
    
    return decorator


class LockManager:
    """锁管理器 - 提供上下文管理器方式的锁"""
    
    def __init__(self, name: str, timeout: int = 60):
        self.name = name
        self.timeout = timeout
        self.lock_key = f"lock:{name}"
    
    def __enter__(self):
        """获取锁"""
        if not redis_client:
            logger.warning("Redis not available, lock disabled")
            self.acquired = True
            return self
        
        self.acquired = False
        try:
            if redis_client.setnx(self.lock_key, 1):
                redis_client.expire(self.lock_key, self.timeout)
                self.acquired = True
        except Exception as e:
            logger.error(f"Error acquiring lock {self.lock_key}: {e}")
        
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """释放锁"""
        if not redis_client or not self.acquired:
            return
        
        try:
            redis_client.delete(self.lock_key)
        except Exception as e:
            logger.error(f"Error releasing lock {self.lock_key}: {e}")
    
    def __bool__(self):
        return self.acquired