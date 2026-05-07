# celery_app.py
"""
Celery 应用配置
支持异步任务、定时任务、任务路由
"""
import os
import sys
from celery import Celery
from datetime import timedelta

from config import get_config
from app import create_app

# ================================
# 确保 tasks 可以被 import
# ================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

# 获取配置
config = get_config()

# ================================
# 创建 Celery 实例
# ================================
celery = Celery(
    "ai_chat_customer_service",
    broker=config.RABBITMQ_URL,
    backend=config.REDIS_URL
)

# 为所有 Celery 任务注入 Flask 应用上下文，避免 "Working outside of application context"
flask_app = create_app(os.getenv("FLASK_ENV", "production"))


class ContextTask(celery.Task):
    def __call__(self, *args, **kwargs):
        with flask_app.app_context():
            return super().__call__(*args, **kwargs)


celery.Task = ContextTask

# ================================
# Celery 基础配置
# ================================
celery.conf.update(
    # 序列化配置
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=True,
    
    # 任务路由 - 不同任务使用不同队列
    task_routes={
        "tasks.learning.*": {"queue": "learning"},
        "tasks.billing.*": {"queue": "billing"},
        "tasks.email.*": {"queue": "email"},
        "tasks.status_updater.*": {"queue": "schedule"},
        "tasks.chat_ai.*": {"queue": "default"},
    },
    
    # 任务重试配置
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    
    # 任务结果过期时间（秒）
    result_expires=3600,
    
    # 任务超时时间（秒）
    task_time_limit=300,
    task_soft_time_limit=240,
    
    # 任务队列
    task_queues={
        "learning": {
            "exchange": "learning",
            "routing_key": "learning",
        },
        "billing": {
            "exchange": "billing",
            "routing_key": "billing",
        },
        "email": {
            "exchange": "email",
            "routing_key": "email",
        },
        "schedule": {
            "exchange": "schedule",
            "routing_key": "schedule",
        },
        "default": {
            "exchange": "default",
            "routing_key": "default",
        }
    },
    
    # 默认队列
    task_default_queue = "default",
    task_default_exchange = "default",
    task_default_routing_key = "default",
    
    # 日志配置
    worker_hijack_root_logger = False,
    worker_log_format = "[%(asctime)s: %(levelname)s/%(processName)s] %(message)s",
    worker_task_log_format = "[%(asctime)s: %(levelname)s/%(processName)s] %(task_name)s[%(task_id)s]: %(message)s",
)

# ================================
# Beat 定时任务配置
# ================================
celery.conf.beat_schedule = {
    # =====================================
    # 学习相关任务
    # =====================================
    "batch-learn-daily": {
        "task": "tasks.learning.scheduled_learning",
        "schedule": timedelta(days=1),
        "options": {
            "queue": "learning",
            "expires": 3600
        }
    },
    
    "update-model-weekly": {
        "task": "tasks.learning.update_model",
        "schedule": timedelta(days=7),
        "options": {"queue": "learning"}
    },
    
    "analyze-feedback": {
        "task": "tasks.learning.analyze_feedback",
        "schedule": timedelta(hours=6),
        "options": {"queue": "learning"}
    },
    
    # =====================================
    # 计费相关任务
    # =====================================
    "check-quota-hourly": {
        "task": "tasks.billing.check_quota",
        "schedule": timedelta(hours=1),
        "options": {"queue": "billing"}
    },
    
    "generate-invoice-monthly": {
        "task": "tasks.billing.generate_invoice",
        "schedule": timedelta(days=30),
        "options": {"queue": "billing"}
    },
    
    # =====================================
    # 会话状态更新任务
    # =====================================
    "update-conversation-status": {
        "task": "tasks.status_updater.update_offline_conversations",
        "schedule": timedelta(minutes=5),
        "args": [2],
        "options": {"queue": "schedule"}
    },
    
    "cleanup-old-conversations": {
        "task": "tasks.status_updater.cleanup_old_conversations",
        "schedule": timedelta(days=1),
        "args": [30],
        "options": {"queue": "schedule"}
    },
    
    # =====================================
    # 日志清理任务
    # =====================================
    "cleanup-old-logs": {
        "task": "tasks.logs.cleanup_old_logs",
        "schedule": timedelta(days=7),
        "args": [90],
        "options": {"queue": "schedule"}
    },
    
    # =====================================
    # 统计报表任务
    # =====================================
    "generate-daily-report": {
        "task": "tasks.report.generate_daily_report",
        "schedule": timedelta(days=1),
        "kwargs": {"report_type": "daily"},
        "options": {"queue": "schedule"}
    },
    
    "generate-weekly-report": {
        "task": "tasks.report.generate_weekly_report",
        "schedule": timedelta(days=7),
        "kwargs": {"report_type": "weekly"},
        "options": {"queue": "schedule"}
    },
    
    # =====================================
    # 健康检查任务
    # =====================================
    "health-check": {
        "task": "tasks.monitor.health_check",
        "schedule": timedelta(minutes=30),
        "options": {"queue": "schedule"}
    },
    
    # =====================================
    # 缓存清理任务
    # =====================================
    "cleanup-expired-cache": {
        "task": "tasks.cache.cleanup_expired_cache",
        "schedule": timedelta(hours=6),
        "options": {"queue": "schedule"}
    },
}

# ================================
# 自动发现任务模块
# ================================
celery.autodiscover_tasks([
    "tasks",
    "tasks.learning",
    "tasks.billing",
    "tasks.email",
    "tasks.status_updater",
    "tasks.logs",
    "tasks.report",
    "tasks.monitor",
    "tasks.cache",
    "tasks.chat_ai",  # 添加 chat_ai 任务模块
])

# ================================
# 强制导入任务模块（确保注册）
# ================================
import tasks.billing
import tasks.learning
import tasks.email
import tasks.status_updater
import tasks.chat_ai  # 添加 chat_ai 强制导入


# ================================
# 任务监控回调
# ================================

@celery.task(bind=True)
def debug_task(self):
    """
    调试任务 - 用于测试 Celery 是否正常运行
    """
    print(f'Request: {self.request!r}')
    return {'status': 'ok', 'task_id': self.request.id}


@celery.on_after_configure.connect
def setup_periodic_tasks(sender, **kwargs):
    """
    在配置完成后设置周期性任务
    """
    pass


@celery.on_after_finalize.connect
def setup_worker_monitoring(sender, **kwargs):
    """
    设置 Worker 监控
    """
    from celery.signals import (
        task_prerun, task_postrun, task_failure,
        worker_ready, worker_shutdown
    )
    
    @task_prerun.connect
    def task_prerun_handler(sender=None, task_id=None, task=None, args=None, kwargs=None, **kw):
        """任务开始前"""
        print(f"[Celery] Task {task.name} started (id: {task_id})")
    
    @task_postrun.connect
    def task_postrun_handler(sender=None, task_id=None, task=None, args=None, kwargs=None, retval=None, **kw):
        """任务完成后"""
        print(f"[Celery] Task {task.name} completed (id: {task_id})")
    
    @task_failure.connect
    def task_failure_handler(sender=None, task_id=None, exception=None, args=None, kwargs=None, traceback=None, **kw):
        """任务失败时"""
        print(f"[Celery] Task {sender.name} failed (id: {task_id}): {exception}")
    
    @worker_ready.connect
    def worker_ready_handler(sender=None, **kw):
        """Worker 就绪"""
        print("[Celery] Worker is ready")
    
    @worker_shutdown.connect
    def worker_shutdown_handler(sender=None, **kw):
        """Worker 关闭"""
        print("[Celery] Worker is shutting down")


# ================================
# 自定义任务基类（带重试和日志）
# ================================

class BaseTask(celery.Task):
    """
    基础任务类，提供通用的重试和错误处理
    """
    autoretry_for = (Exception,)
    retry_kwargs = {'max_retries': 3}
    retry_backoff = True
    retry_backoff_max = 300
    retry_jitter = True
    
    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """任务失败时的回调"""
        print(f"[Celery] Task {self.name} failed: {exc}")
        super().on_failure(exc, task_id, args, kwargs, einfo)
    
    def on_success(self, retval, task_id, args, kwargs):
        """任务成功时的回调"""
        print(f"[Celery] Task {self.name} succeeded")
        super().on_success(retval, task_id, args, kwargs)


# ================================
# 辅助函数
# ================================

def get_task_status(task_id):
    """
    获取任务状态
    
    Args:
        task_id: 任务ID
        
    Returns:
        dict: 任务状态信息
    """
    from celery.result import AsyncResult
    
    task = AsyncResult(task_id, app=celery)
    
    status_map = {
        'PENDING': 'pending',
        'STARTED': 'running',
        'SUCCESS': 'success',
        'FAILURE': 'failed',
        'RETRY': 'retry',
        'REVOKED': 'revoked'
    }
    
    result = {
        'task_id': task_id,
        'status': status_map.get(task.state, task.state),
        'ready': task.ready(),
        'successful': task.successful() if task.ready() else None,
        'result': task.result if task.ready() else None,
        'traceback': task.traceback if task.failed() else None,
    }
    
    return result


def revoke_task(task_id, terminate=False):
    """
    撤销任务
    
    Args:
        task_id: 任务ID
        terminate: 是否强制终止
    """
    celery.control.revoke(task_id, terminate=terminate)
    print(f"[Celery] Task {task_id} revoked (terminate={terminate})")


def inspect_workers():
    """
    查看 Worker 状态
    
    Returns:
        dict: Worker 信息
    """
    inspect = celery.control.inspect()
    
    return {
        'active': inspect.active(),
        'scheduled': inspect.scheduled(),
        'reserved': inspect.reserved(),
        'stats': inspect.stats(),
        'registered': inspect.registered(),
    }


def flush_queues():
    """
    清空所有队列（危险操作，谨慎使用）
    """
    from kombu import Connection
    
    with Connection(celery.broker_connection) as conn:
        queues = [
            'learning', 'billing', 'email', 'schedule', 'default'
        ]
        
        for queue_name in queues:
            try:
                conn.default_channel.queue_delete(queue_name)
                print(f"[Celery] Queue {queue_name} flushed")
            except Exception as e:
                print(f"[Celery] Failed to flush queue {queue_name}: {e}")


# ================================
# 导出
# ================================
__all__ = [
    'celery',
    'BaseTask',
    'get_task_status',
    'revoke_task',
    'inspect_workers',
    'flush_queues',
]