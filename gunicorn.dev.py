# gunicorn.dev.py - 开发环境配置
import multiprocessing

bind = "0.0.0.0:5001"
workers = 2  # 开发环境用2个worker就够了
threads = 2
worker_class = "sync"
worker_connections = 1000
timeout = 30
graceful_timeout = 30
keepalive = 2

# 日志配置
accesslog = "logs/gunicorn_access.log"
errorlog = "logs/gunicorn_error.log"
loglevel = "debug"  # 开发环境用debug级别

# 进程名
proc_name = "ai_chat_api_dev"

# 开发环境不用守护进程，方便看日志
daemon = False

# 开发环境可以自动重载代码
reload = True  # 代码修改后自动重载，开发神器！

def on_starting(server):
    print("🚀 Gunicorn 开发服务器启动中...")

def when_ready(server):
    print("✅ Gunicorn 开发服务器就绪，监听端口 5000")
    print("📝 日志文件: logs/gunicorn_*.log")
    print("🔄 热重载已开启，修改代码后自动生效")

def on_reload(server):
    print("🔄 检测到代码修改，重新加载...")

def on_exit(server):
    print("👋 Gunicorn 开发服务器已停止")
