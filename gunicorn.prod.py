# gunicorn.prod.py - 生产环境配置
import multiprocessing
import os

PORT = int(os.getenv("PORT", "5001"))
CPU = multiprocessing.cpu_count()

bind = f"0.0.0.0:{PORT}"
workers = int(os.getenv("GUNICORN_WORKERS", str(CPU * 2 + 1)))
threads = int(os.getenv("GUNICORN_THREADS", "4"))
worker_class = os.getenv("GUNICORN_WORKER_CLASS", "gthread")
worker_connections = int(os.getenv("GUNICORN_WORKER_CONNECTIONS", "2000"))
backlog = int(os.getenv("GUNICORN_BACKLOG", "4096"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "60"))
graceful_timeout = int(os.getenv("GUNICORN_GRACEFUL_TIMEOUT", "30"))
keepalive = int(os.getenv("GUNICORN_KEEPALIVE", "5"))
max_requests = int(os.getenv("GUNICORN_MAX_REQUESTS", "10000"))
max_requests_jitter = int(os.getenv("GUNICORN_MAX_REQUESTS_JITTER", "1000"))

# 日志配置
accesslog = "logs/gunicorn_access.log"
errorlog = "logs/gunicorn_error.log"
loglevel = "info"

# 进程名
proc_name = "ai_chat_api_prod"

# Docker 容器内必须前台运行（daemon=False）
daemon = False
pidfile = "/tmp/gunicorn.pid"

# 预加载应用（提高性能，减少 worker 内存）
preload_app = True

def on_starting(server):
    print("🚀 Gunicorn 生产服务器启动中...")

def when_ready(server):
    print(f"✅ Gunicorn 生产服务器就绪，监听端口 {PORT}")
    print(f"📊 Workers: {server.num_workers}, Threads: {threads}")

def on_exit(server):
    print("👋 Gunicorn 生产服务器已停止")
