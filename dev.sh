#!/bin/bash

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

COMPOSE_FILE="docker-compose.yml"

print_info() { echo -e "${BLUE}[INFO]${NC} $1"; }
print_success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
print_warning() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
print_error() { echo -e "${RED}[ERROR]${NC} $1"; }

case "$1" in
  start)
    print_info "启动所有服务（生产级开发环境）..."
    docker-compose -f $COMPOSE_FILE up -d
    print_success "服务已启动"
    print_info "查看日志: ./dev.sh logs"
    print_info "查看状态: ./dev.sh status"
    print_info "访问应用: http://localhost:5000"
    print_info "RabbitMQ管理: http://localhost:15672 (guest/guest)"
    ;;
  stop)
    print_info "停止所有服务..."
    docker-compose -f $COMPOSE_FILE down
    print_success "服务已停止"
    ;;
  restart)
    print_info "重启所有服务..."
    docker-compose -f $COMPOSE_FILE restart
    print_success "服务已重启"
    ;;
  logs)
    docker-compose -f $COMPOSE_FILE logs -f
    ;;
  status)
    docker-compose -f $COMPOSE_FILE ps
    ;;
  clean)
    print_warning "清理所有容器和数据..."
    docker-compose -f $COMPOSE_FILE down -v
    print_success "清理完成"
    ;;
  rebuild)
    print_info "重新构建应用..."
    docker-compose -f $COMPOSE_FILE build --no-cache app
    print_success "构建完成"
    ;;
  db-shell)
    print_info "进入数据库..."
    docker exec -it ai_chat_postgres psql -U chatuser -d chatdb
    ;;
  redis-shell)
    print_info "进入Redis..."
    docker exec -it ai_chat_redis redis-cli
    ;;
  app-shell)
    print_info "进入应用容器..."
    docker exec -it ai_chat_app /bin/bash
    ;;
  worker-logs)
    docker logs -f ai_chat_worker
    ;;
  init-db)
    print_info "初始化数据库..."
    sleep 3
    docker exec -it ai_chat_app flask db upgrade
    docker exec -it ai_chat_app python scripts/create_admin.py
    print_success "数据库初始化完成"
    ;;
  *)
    echo "使用方法: ./dev.sh {start|stop|restart|logs|status|clean|rebuild|db-shell|redis-shell|app-shell|worker-logs|init-db}"
    ;;
esac
