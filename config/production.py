import os
from .base import BaseConfig


class ProductionConfig(BaseConfig):
    """
    生产环境配置
    """

    DEBUG = False

    # PostgreSQL
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")

    # Redis缓存
    CACHE_DEFAULT_TIMEOUT = 300

    # 日志
    LOG_LEVEL = "INFO"

    # 更严格限流
    RATE_LIMIT_PER_MINUTE = 120