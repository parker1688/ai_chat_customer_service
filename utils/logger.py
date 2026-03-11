import os
import json
import logging
import traceback
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler
from flask import g, request, has_request_context


# ==========================================
# 日志目录
# ==========================================

LOG_DIR = "logs"

if not os.path.exists(LOG_DIR):
    os.makedirs(LOG_DIR)


# ==========================================
# 敏感信息脱敏
# ==========================================

SENSITIVE_KEYS = [
    "password",
    "token",
    "app_secret",
    "authorization"
]


def mask_sensitive(data):

    if not isinstance(data, dict):
        return data

    masked = {}

    for k, v in data.items():

        if k.lower() in SENSITIVE_KEYS:
            masked[k] = "***"

        else:
            masked[k] = v

    return masked


# ==========================================
# Request Formatter
# ==========================================

class RequestFormatter(logging.Formatter):

    def format(self, record):

        if has_request_context():

            record.request_id = getattr(g, "request_id", "-")
            record.tenant_id = getattr(g, "tenant_id", "-")

            record.ip = request.remote_addr
            record.path = request.path

        else:

            record.request_id = "-"
            record.tenant_id = "-"
            record.ip = "-"
            record.path = "-"

        return super().format(record)


# ==========================================
# JSON Formatter
# ==========================================

class JSONFormatter(logging.Formatter):

    def format(self, record):

        log_record = {

            "timestamp": datetime.utcnow().isoformat(),

            "level": record.levelname,

            "logger": record.name,

            "message": record.getMessage(),

        }

        if has_request_context():

            log_record["request_id"] = getattr(g, "request_id", None)
            log_record["tenant_id"] = getattr(g, "tenant_id", None)

        if record.exc_info:
            log_record["exception"] = traceback.format_exc()

        return json.dumps(mask_sensitive(log_record))


# ==========================================
# 控制台Handler
# ==========================================

def create_console_handler():

    handler = logging.StreamHandler()

    formatter = RequestFormatter(
        "%(asctime)s | %(levelname)s | %(request_id)s | %(message)s"
    )

    handler.setFormatter(formatter)

    return handler


# ==========================================
# 文件Handler
# ==========================================

def create_file_handler(filename):

    handler = TimedRotatingFileHandler(
        os.path.join(LOG_DIR, filename),
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8"
    )

    formatter = RequestFormatter(
        "%(asctime)s | %(levelname)s | %(request_id)s | %(tenant_id)s | %(message)s"
    )

    handler.setFormatter(formatter)

    return handler


# ==========================================
# JSON日志Handler
# ==========================================

def create_json_handler(filename):

    handler = TimedRotatingFileHandler(
        os.path.join(LOG_DIR, filename),
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8"
    )

    formatter = JSONFormatter()

    handler.setFormatter(formatter)

    return handler


# ==========================================
# Logger创建
# ==========================================

def create_logger(name, filename):

    logger = logging.getLogger(name)

    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)

    logger.addHandler(create_console_handler())
    logger.addHandler(create_file_handler(filename))
    logger.addHandler(create_json_handler(f"{filename}.json"))

    logger.propagate = False

    return logger


# ==========================================
# 各类Logger
# ==========================================

app_logger = create_logger(
    "app_logger",
    "app.log"
)

access_logger = create_logger(
    "access_logger",
    "access.log"
)

error_logger = create_logger(
    "error_logger",
    "error.log"
)

task_logger = create_logger(
    "task_logger",
    "tasks.log"
)


# ==========================================
# Logger包装
# ==========================================

class Logger:

    def __init__(self, logger):

        self.logger = logger

    def debug(self, msg, **kwargs):
        self.logger.debug(msg, extra=kwargs)

    def info(self, msg, **kwargs):
        self.logger.info(msg, extra=kwargs)

    def warning(self, msg, **kwargs):
        self.logger.warning(msg, extra=kwargs)

    def error(self, msg, **kwargs):
        self.logger.error(msg, extra=kwargs)

    def exception(self, msg):
        self.logger.exception(msg)


# ==========================================
# 导出实例
# ==========================================

app_log = Logger(app_logger)
access_log = Logger(access_logger)
error_log = Logger(error_logger)
task_log = Logger(task_logger)

# 兼容旧代码
logger = app_log