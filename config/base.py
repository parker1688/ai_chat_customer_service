#ai_chat_customer_service/config/base.py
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
        "dev-secret-key-change-in-production"  # 修改：与 .env 保持一致
    )

    JWT_ACCESS_TOKEN_EXPIRES = int(
        os.getenv("JWT_EXPIRE", 3600)
    )

    # JWT 分角色过期时间（秒）
    JWT_TENANT_EXPIRE = int(os.getenv("JWT_TENANT_EXPIRE", 7200))   # 租户 token 2h
    JWT_ADMIN_EXPIRE  = int(os.getenv("JWT_ADMIN_EXPIRE",  28800))  # 管理员 token 8h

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

    RATE_LIMIT_ENDPOINT_PER_MINUTE = int(
        os.getenv("RATE_LIMIT_ENDPOINT_PER_MINUTE", 30)
    )

    # ===============================
    # 统计接口缓存与查询预算
    # ===============================
    STATS_CACHE_TTL_SHORT = int(
        os.getenv("STATS_CACHE_TTL_SHORT", 30)
    )

    STATS_CACHE_TTL_MEDIUM = int(
        os.getenv("STATS_CACHE_TTL_MEDIUM", 120)
    )

    STATS_CACHE_TTL_REALTIME = int(
        os.getenv("STATS_CACHE_TTL_REALTIME", 5)
    )

    STATS_QUERY_MAX_DAYS = int(
        os.getenv("STATS_QUERY_MAX_DAYS", 90)
    )

    STATS_QUERY_MAX_LIMIT = int(
        os.getenv("STATS_QUERY_MAX_LIMIT", 100)
    )

    STATS_QUERY_MAX_RANKING_LIMIT = int(
        os.getenv("STATS_QUERY_MAX_RANKING_LIMIT", 50)
    )

    STATS_CACHE_OBSERVE_SAMPLE_RATE = float(
        os.getenv("STATS_CACHE_OBSERVE_SAMPLE_RATE", 0.05)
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
    

    # ===============================
    # AI 客服配置
    # ===============================
    # 知识库匹配阈值（分数高于此值直接返回知识库答案）
    KNOWLEDGE_MATCH_THRESHOLD = float(os.getenv("KNOWLEDGE_MATCH_THRESHOLD", "0.8"))
    
    # 知识库搜索最低分数阈值
    KNOWLEDGE_MIN_SCORE = float(os.getenv("KNOWLEDGE_MIN_SCORE", "0.6"))
    
    # AI 置信度阈值（低于此值考虑转人工）
    AI_CONFIDENCE_THRESHOLD = float(os.getenv("AI_CONFIDENCE_THRESHOLD", "0.7"))
    
    # 转人工置信度阈值（低于此值强制转人工）
    LOW_CONFIDENCE_THRESHOLD = float(os.getenv("LOW_CONFIDENCE_THRESHOLD", "0.5"))
    
    # 转人工关键词（逗号分隔）
    HUMAN_TRANSFER_KEYWORDS = os.getenv("HUMAN_TRANSFER_KEYWORDS", "人工,客服,投诉,转接,真人,人工服务")
    
    # 每次对话消耗的配额
    QUOTA_TOKENS_PER_CHAT = int(os.getenv("QUOTA_TOKENS_PER_CHAT", "50"))
    QUOTA_COST_PER_CHAT = int(os.getenv("QUOTA_COST_PER_CHAT", "1"))
    
    # AI 回复缓存时间（秒）
    AI_CACHE_TTL = int(os.getenv("AI_CACHE_TTL", "300"))

    # ===============================
    # 租户用户同步接口安全配置
    # ===============================
    TENANT_SYNC_REQUIRE_SIGNATURE = os.getenv("TENANT_SYNC_REQUIRE_SIGNATURE", "false").lower() == "true"
    TENANT_SYNC_SIGN_SECRET = os.getenv("TENANT_SYNC_SIGN_SECRET", "")
    TENANT_SYNC_TIMESTAMP_MAX_SKEW = int(os.getenv("TENANT_SYNC_TIMESTAMP_MAX_SKEW", "300"))
    TENANT_SYNC_NONCE_TTL = int(os.getenv("TENANT_SYNC_NONCE_TTL", "300"))

    # ===============================
    # 资金问题规则引擎配置
    # ===============================
    FINANCE_RECHARGE_ESCALATE_MINUTES = int(os.getenv("FINANCE_RECHARGE_ESCALATE_MINUTES", "10"))
    FINANCE_WITHDRAW_ESCALATE_MINUTES = int(os.getenv("FINANCE_WITHDRAW_ESCALATE_MINUTES", "10"))
    FINANCE_REPEAT_INQUIRY_THRESHOLD = int(os.getenv("FINANCE_REPEAT_INQUIRY_THRESHOLD", "3"))
    FINANCE_IDENTIFY_MAX_ROUNDS = int(os.getenv("FINANCE_IDENTIFY_MAX_ROUNDS", "3"))
    FINANCE_MULTI_ORDER_LOOKBACK_MINUTES = int(os.getenv("FINANCE_MULTI_ORDER_LOOKBACK_MINUTES", "10"))
    FINANCE_RECHARGE_KEYWORDS = os.getenv("FINANCE_RECHARGE_KEYWORDS", "充值,充钱,入金,上分")
    FINANCE_WITHDRAW_KEYWORDS = os.getenv("FINANCE_WITHDRAW_KEYWORDS", "提现,提款,出金,下分")
    FINANCE_PENDING_KEYWORDS = os.getenv("FINANCE_PENDING_KEYWORDS", "未到账,没到账,不到账,没到")
    FINANCE_ACTIVITY_KEYWORDS = os.getenv("FINANCE_ACTIVITY_KEYWORDS", "活动,优惠,福利,返利,彩金,促销")
    TENANT_STRATEGY_CACHE_TTL = int(os.getenv("TENANT_STRATEGY_CACHE_TTL", "60"))