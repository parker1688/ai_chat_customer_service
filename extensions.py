# extensions.py
import os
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
# Redis
# ================================
redis_client = None


def init_redis(app):
    """
    初始化 Redis
    """
    global redis_client

    try:
        redis_url = app.config.get("REDIS_URL")
        
        # 添加更多配置参数，确保连接稳定
        redis_client = redis.Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=5,  # 连接超时
            socket_timeout=5,           # 读写超时
            retry_on_timeout=True,       # 超时重试
            health_check_interval=30     # 健康检查间隔
        )

        # 测试连接
        redis_client.ping()
        print("✅ Redis connected successfully")
        
        # 测试 setex 方法是否存在
        if hasattr(redis_client, 'setex'):
            print("✅ Redis setex method available")
        else:
            print("⚠️  Redis setex method not found, will use fallback")

    except Exception as e:
        print(f"❌ Redis connection failed: {e}")
        redis_client = None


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