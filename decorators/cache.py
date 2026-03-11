import functools
import hashlib
import json

from flask import current_app

from core.cache import get_cache
from utils.logger import logger


# -------------------------
# 缓存函数
# -------------------------

def cached(ttl=300, key_prefix="cache"):

    def decorator(func):

        @functools.wraps(func)
        def wrapper(*args, **kwargs):

            cache = get_cache()

            raw_key = f"{func.__name__}:{args}:{kwargs}"

            key_hash = hashlib.md5(raw_key.encode()).hexdigest()

            cache_key = f"{key_prefix}:{key_hash}"

            cached_value = cache.get(cache_key)

            if cached_value is not None:

                return cached_value

            result = func(*args, **kwargs)

            cache.set(cache_key, result, ttl)

            return result

        return wrapper

    return decorator


# -------------------------
# 失效缓存
# -------------------------

def cache_invalidate(key_pattern):

    def decorator(func):

        @functools.wraps(func)
        def wrapper(*args, **kwargs):

            result = func(*args, **kwargs)

            try:

                cache = get_cache()

                cache.clear_pattern(key_pattern)

            except Exception as e:

                logger.error(f"Cache invalidate error: {e}")

            return result

        return wrapper

    return decorator