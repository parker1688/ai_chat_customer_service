# gunicorn.prod.py - 生产环境配置
import multiprocessing

bind = "0.0.0.0:5000"
workers = multiprocessing.cpu_count() * 2 + 1  # 根据CPU核心数自动计算
threads = 4
worker_class = "gthread"  # 生产环境用线程模式
worker_connections = 1000
timeout = 30
graceful_timeout = 30
keepalive = 2

# 日志配置
accesslog = "logs/gunicorn_access.log"
errorlog = "logs/gunicorn_error.log"
loglevel = "info"

# 进程名
proc_name = "ai_chat_api_prod"

# 生产环境用守护进程
daemon = True
pidfile = "tmp/gunicorn.pid"

# 预加载应用（提高性能）
preload_app = True

# 用户/组（生产环境需要设置）
user = "www-data"
group = "www-data"

def on_starting(server):
    print("🚀 Gunicorn 生产服务器启动中...")

def when_ready(server):
    print("✅ Gunicorn 生产服务器就绪，监听端口 5000")
    print(f"📊 Workers: {server.num_workers}, Threads: 4")

def on_exit(server):
    print("👋 Gunicorn 生产服务器已停止")
