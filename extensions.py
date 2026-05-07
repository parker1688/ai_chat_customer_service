# extensions.py
import os
import atexit
import redis
from flask_sqlalchemy import SQLAlchemy
from flask_caching import Cache
from celery import Celery

# ================================
# 数据库
# ================================
db = SQLAlchemy()

# ================================
# Cache
# ================================
cache = Cache()

# ================================
# Redis - 直接初始化，不等待 app
# ================================
class RedisClientProxy:
    """A stable proxy object so `from extensions import redis_client` stays valid."""

    def __init__(self):
        self._client = None

    def set_client(self, client):
        self._client = client

    def get_client(self):
        return self._client

    def __bool__(self):
        return self._client is not None

    def __getattr__(self, name):
        client = self._client
        if client is None:
            raise AttributeError(f"Redis client is not initialized: {name}")
        return getattr(client, name)


redis_client = RedisClientProxy()


def _close_redis_client_on_exit():
    client = redis_client.get_client()
    if not client:
        return
    try:
        client.close()
    except Exception:
        pass


atexit.register(_close_redis_client_on_exit)


def init_redis(app):
    """
    初始化 Redis (备用)
    """
    if app.config.get("TESTING") and os.getenv("ENABLE_REDIS_IN_TESTS", "0") != "1":
        redis_client.set_client(None)
        print("ℹ️ Skip Redis init in testing mode")
        return

    # 如果已经有连接，直接返回
    if redis_client:
        try:
            redis_client.ping()
            print("✅ Redis already connected")
            return
        except:
            redis_client.set_client(None)
    
    try:
        redis_url = app.config.get("REDIS_URL")
        print(f"🔍 init_redis called, URL: {redis_url}")
        
        if not redis_url:
            redis_url = os.getenv("REDIS_URL", "redis://172.21.0.3:6379/0")
        
        client = redis.Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
            retry_on_timeout=True,
            health_check_interval=30
        )
        client.ping()
        redis_client.set_client(client)
        print("✅ Redis connected successfully")
    except Exception as e:
        print(f"❌ Redis connection failed: {e}")
        redis_client.set_client(None)


# ================================
# Celery
# ================================
def init_celery(app):
    """
    初始化 Celery
    """
    celery = Celery(
        app.import_name,
        broker=app.config.get("CELERY_BROKER_URL"),
        backend=app.config.get("CELERY_RESULT_BACKEND"),
    )

    celery.conf.update(app.config)

    class ContextTask(celery.Task):
        """
        让 Celery Task 拥有 Flask Context
        """

        def __call__(self, *args, **kwargs):
            with app.app_context():
                return super().__call__(*args, **kwargs)

    celery.Task = ContextTask

    return celery