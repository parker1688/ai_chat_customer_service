import os
import sys
from celery import Celery
from datetime import timedelta

from config import get_config

# ================================
# 确保 tasks 可以被 import
# ================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

config = get_config()

celery = Celery(
    "ai_chat_customer_service",
    broker=config.RABBITMQ_URL,
    backend=config.REDIS_URL
)

# ================================
# Celery配置
# ================================

celery.conf.update(

    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=True,

    # 任务路由
    task_routes={
        "tasks.learning.*": {"queue": "learning"},
        "tasks.billing.*": {"queue": "billing"},
        "tasks.email.*": {"queue": "email"}
    },

    # 重试配置
    task_acks_late=True,
    worker_prefetch_multiplier=1,

    # Beat定时任务
    beat_schedule={

        "batch-learn-daily": {
            "task": "tasks.learning.batch_learn",
            "schedule": timedelta(days=1)
        },

        "update-model-weekly": {
            "task": "tasks.learning.update_model",
            "schedule": timedelta(days=7)
        },

        "check-quota-hourly": {
            "task": "tasks.billing.check_quota",
            "schedule": timedelta(hours=1)
        },

        "generate-invoice-monthly": {
            "task": "tasks.billing.generate_invoice",
            "schedule": timedelta(days=30)
        },

        "analyze-feedback": {
            "task": "tasks.learning.analyze_feedback",
            "schedule": timedelta(hours=6)
        }

    }
)

# ================================
# 自动发现任务
# ================================

celery.autodiscover_tasks(["tasks"])

# 强制导入任务模块（Docker环境非常关键）
import tasks.billing
import tasks.learning
import tasks.email