import os
from dotenv import load_dotenv

# --------------------------------
# 自动加载 .env 文件
# --------------------------------
BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
ENV_PATH = os.path.join(BASE_DIR, ".env")

load_dotenv(ENV_PATH)


def get_config():
    """
    根据 FLASK_ENV 返回对应配置类
    development / testing / production
    """

    env = os.getenv("FLASK_ENV", "development").lower()

    if env == "production":
        from .production import ProductionConfig
        config_class = ProductionConfig

    elif env == "testing":
        from .testing import TestingConfig
        config_class = TestingConfig

    else:
        from .development import DevelopmentConfig
        config_class = DevelopmentConfig

    print(f"[Config] Loaded environment: {env}")
    print(f"[Config] Using config class: {config_class.__name__}")

    return config_class


# --------------------------------
# 对外统一导出
# --------------------------------
Config = get_config()