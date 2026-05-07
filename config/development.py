# config/development.py
import os
from .base import BaseConfig

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class DevelopmentConfig(BaseConfig):
    """
    开发环境配置（生产级）
    """

    DEBUG = True

    # ------------------------------------------------
    # PostgreSQL
    # ------------------------------------------------
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", 
        "postgresql://chatuser:chatpass@172.21.0.3:5432/chatdb"
    )

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # ------------------------------------------------
    # 日志
    # ------------------------------------------------
    LOG_LEVEL = os.getenv("LOG_LEVEL", "DEBUG")

    # ------------------------------------------------
    # Redis - 修复：优先使用 REDIS_URL 环境变量
    # ------------------------------------------------
    # 如果环境变量中有 REDIS_URL，直接使用
    REDIS_URL = os.getenv("REDIS_URL")
    
    if REDIS_URL:
        # 使用环境变量中的 REDIS_URL
        pass
    else:
        # 否则从各组件构建
        REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
        REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
        REDIS_DB = int(os.getenv("REDIS_DB", 0))
        REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "")
        
        if REDIS_PASSWORD:
            REDIS_URL = f"redis://:{REDIS_PASSWORD}@{REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}"
        else:
            REDIS_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}"

    # ------------------------------------------------
    # RabbitMQ (Celery Broker)
    # ------------------------------------------------
    RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
    RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", 5672))
    RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
    RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")

    RABBITMQ_URL = (
        f"amqp://{RABBITMQ_USER}:{RABBITMQ_PASSWORD}@{RABBITMQ_HOST}:{RABBITMQ_PORT}//"
    )

    # ------------------------------------------------
    # Celery
    # ------------------------------------------------
    CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", RABBITMQ_URL)
    CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", REDIS_URL)

    # ------------------------------------------------
    # JWT - 继承 base.py 的配置
    # ------------------------------------------------
    # JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-secret-key-change-in-production")

    # ------------------------------------------------
    # OpenAI / LLM
    # ------------------------------------------------
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "")

    # ------------------------------------------------
    # 文件上传
    # ------------------------------------------------
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", os.path.join(BASE_DIR, "uploads"))
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024