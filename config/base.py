import os


class BaseConfig:
    """
    基础配置
    所有环境共用
    """

    # ===============================
    # Flask
    # ===============================
    SECRET_KEY = os.getenv("SECRET_KEY", "change-this-secret-key")
    DEBUG = False
    TESTING = False

    # ===============================
    # 数据库配置
    # ===============================

    # 数据库 URI 由各环境配置
    SQLALCHEMY_DATABASE_URI = None

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # 连接池
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_size": int(os.getenv("DB_POOL_SIZE", 10)),
        "max_overflow": int(os.getenv("DB_MAX_OVERFLOW", 20)),
        "pool_timeout": 30,
        "pool_recycle": 1800,
    }

    # ===============================
    # Redis - 修改点：移除密码
    # ===============================
    REDIS_URL = os.getenv(
        "REDIS_URL",
        "redis://chat_redis:6379/0"  # 修改：移除密码
    )

    REDIS_HOST = os.getenv("REDIS_HOST", "chat_redis")
    REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
    REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "")  # 修改：默认为空字符串

    # ===============================
    # RabbitMQ
    # ===============================
    RABBITMQ_URL = os.getenv(
        "RABBITMQ_URL",
        "amqp://guest:guest@localhost:5672//"
    )

    # ===============================
    # Celery
    # ===============================
    CELERY_BROKER_URL = RABBITMQ_URL
    CELERY_RESULT_BACKEND = REDIS_URL

    # ===============================
    # 豆包 AI
    # ===============================
    DOUBAO_API_KEY = os.getenv("DOUBAO_API_KEY", "")
    DOUBAO_API_URL = os.getenv(
        "DOUBAO_API_URL",
        "https://ark.cn-beijing.volces.com/api/v3"
    )

    DOUBAO_MODEL_PRO = os.getenv(
        "DOUBAO_MODEL_PRO",
        "doubao-pro"
    )

    DOUBAO_MODEL_LITE = os.getenv(
        "DOUBAO_MODEL_LITE",
        "doubao-lite"
    )

    DEFAULT_MODEL = os.getenv(
        "DEFAULT_MODEL",
        "doubao-lite"
    )

    # ===============================
    # JWT认证
    # ===============================
    JWT_SECRET_KEY = os.getenv(
        "JWT_SECRET_KEY",
        "jwt-secret-key"
    )

    JWT_ACCESS_TOKEN_EXPIRES = int(
        os.getenv("JWT_EXPIRE", 3600)
    )

    # ===============================
    # 日志配置
    # ===============================
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

    LOG_PATH = os.getenv(
        "LOG_PATH",
        "logs/app.log"
    )

    LOG_MAX_SIZE = 10 * 1024 * 1024
    LOG_BACKUP_COUNT = 5

    # ===============================
    # 缓存
    # ===============================
    CACHE_DEFAULT_TIMEOUT = int(
        os.getenv("CACHE_DEFAULT_TIMEOUT", 300)
    )

    CACHE_CHAT_TIMEOUT = int(
        os.getenv("CACHE_CHAT_TIMEOUT", 600)
    )

    # ===============================
    # 租户默认配置
    # ===============================
    DEFAULT_PLAN_TYPE = os.getenv(
        "DEFAULT_PLAN_TYPE",
        "free"
    )

    DEFAULT_DAILY_QUOTA = int(
        os.getenv("DEFAULT_DAILY_QUOTA", 1000)
    )

    DEFAULT_MONTHLY_QUOTA = int(
        os.getenv("DEFAULT_MONTHLY_QUOTA", 30000)
    )

    DEFAULT_UNIT_PRICE = float(
        os.getenv("DEFAULT_UNIT_PRICE", 0.008)
    )

    # ===============================
    # API限流
    # ===============================
    RATE_LIMIT_PER_MINUTE = int(
        os.getenv("RATE_LIMIT_PER_MINUTE", 60)
    )

    # ===============================
    # AI参数
    # ===============================
    AI_MAX_TOKENS = int(
        os.getenv("AI_MAX_TOKENS", 512)
    )

    AI_TEMPERATURE = float(
        os.getenv("AI_TEMPERATURE", 0.7)
    )

    AI_TIMEOUT = int(
        os.getenv("AI_TIMEOUT", 10)
    )