from .base import BaseConfig


class TestingConfig(BaseConfig):
    """
    测试环境
    """

    TESTING = True
    DEBUG = True

    SQLALCHEMY_DATABASE_URI = "sqlite:///test.db"

    CACHE_DEFAULT_TIMEOUT = 10

    JWT_ACCESS_TOKEN_EXPIRES = 300