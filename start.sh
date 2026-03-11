#!/bin/bash

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
PURPLE='\033[0;35m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# 项目配置
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_DIR="$PROJECT_DIR/logs"

# 创建日志目录
mkdir -p "$LOG_DIR"

# 打印带颜色的信息
print_info() { echo -e "${BLUE}[INFO]${NC} $1"; }
print_success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
print_warning() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
print_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# 显示帮助信息
show_help() {
    echo -e "${PURPLE}========================================${NC}"
    echo -e "${PURPLE}   AI Chat 启动脚本${NC}"
    echo -e "${PURPLE}========================================${NC}"
    echo -e "用法: ./start.sh [选项]"
    echo -e ""
    echo -e "选项:"
    echo -e "  ${GREEN}-d, --daemon${NC}     以守护进程模式启动（后台运行）"
    echo -e "  ${GREEN}-f, --foreground${NC} 前台运行（默认）"
    echo -e "  ${GREEN}-s, --status${NC}     查看服务状态"
    echo -e "  ${GREEN}-l, --logs${NC}       查看实时日志"
    echo -e "  ${GREEN}-c, --check${NC}      检查数据完整性"
    echo -e "  ${GREEN}stop${NC}              停止服务（保留数据）"
    echo -e "  ${GREEN}stop --clean${NC}      停止服务并删除数据（危险！）"
    echo -e "  ${GREEN}-h, --help${NC}       显示帮助信息"
    echo -e ""
    echo -e "示例:"
    echo -e "  ${YELLOW}./start.sh${NC}           # 前台运行"
    echo -e "  ${YELLOW}./start.sh -d${NC}        # 后台运行"
    echo -e "  ${YELLOW}./start.sh --status${NC}  # 查看状态"
    echo -e "  ${YELLOW}./start.sh stop${NC}      # 停止服务（安全）"
    echo -e "${PURPLE}========================================${NC}"
}

# 检查 Docker 是否运行
check_docker() {
    if ! docker info &>/dev/null; then
        print_error "Docker 未运行，请先启动 Docker Desktop"
        exit 1
    fi
}

# 检查数据完整性
check_data() {
    print_info "检查数据完整性..."
    
    # 检查 PostgreSQL 是否运行
    if ! docker ps | grep -q ai_chat_postgres; then
        print_warning "PostgreSQL 未运行，无法检查数据"
        return 1
    fi
    
    # 检查管理员数量
    ADMIN_COUNT=$(docker exec ai_chat_postgres psql -U chatuser -d chatdb -t -c "SELECT COUNT(*) FROM admins;" 2>/dev/null | tr -d ' ')
    
    if [ $? -ne 0 ]; then
        print_error "无法查询数据库，可能未初始化"
        return 1
    fi
    
    if [ "$ADMIN_COUNT" -eq "0" ]; then
        print_warning "⚠️  数据库中没有管理员账号！"
        print_info "运行以下命令创建管理员:"
        echo -e "  ${CYAN}docker exec -it ai_chat_app python scripts/create_admin.py${NC}"
        return 1
    else
        print_success "✅ 数据库中有 $ADMIN_COUNT 个管理员账号"
    fi
    
    # 检查角色表
    ROLE_COUNT=$(docker exec ai_chat_postgres psql -U chatuser -d chatdb -t -c "SELECT COUNT(*) FROM roles;" 2>/dev/null | tr -d ' ')
    if [ $? -eq 0 ] && [ "$ROLE_COUNT" -gt "0" ]; then
        print_success "✅ 角色表中有 $ROLE_COUNT 个角色"
    fi
    
    # 检查租户表
    TENANT_COUNT=$(docker exec ai_chat_postgres psql -U chatuser -d chatdb -t -c "SELECT COUNT(*) FROM tenants;" 2>/dev/null | tr -d ' ')
    if [ $? -eq 0 ]; then
        print_success "✅ 租户表中有 $TENANT_COUNT 个租户"
    fi
    
    return 0
}

# 启动服务（前台）
start_foreground() {
    print_info "启动服务（前台模式）..."
    print_info "按 Ctrl+C 停止服务"
    echo ""
    docker-compose up
}

# 启动服务（后台守护进程）
start_daemon() {
    print_info "启动服务（守护进程模式）..."
    docker-compose up -d
    
    # 等待服务启动
    sleep 3
    
    print_success "服务已后台启动"
    echo ""
    print_info "查看状态: ./start.sh --status"
    print_info "查看日志: ./start.sh --logs"
    print_info "停止服务: ./start.sh stop"
    echo ""
    
    # 检查数据
    check_data
}

# 查看服务状态
show_status() {
    print_info "服务状态:"
    docker-compose ps
    echo ""
    check_data
}

# 查看日志
show_logs() {
    print_info "实时日志（按 Ctrl+C 退出）:"
    docker-compose logs -f
}

# 停止服务（安全模式）
stop_services() {
    if [ "$1" == "--clean" ]; then
        print_warning "${RED}⚠️  危险操作！${NC}"
        print_warning "使用 --clean 会删除所有数据！"
        echo -e "${YELLOW}这将删除:${NC}"
        echo -e "  - 所有管理员账号"
        echo -e "  - 所有租户数据"
        echo -e "  - 所有知识库"
        echo -e "  - 所有会话记录"
        echo ""
        read -p "确定要删除所有数据吗？(输入 YES 确认) " -r
        echo
        if [ "$REPLY" == "YES" ]; then
            print_info "停止服务并删除数据..."
            docker-compose down -v
            print_success "服务已停止，所有数据已删除"
        else
            print_info "取消操作，数据已保留"
        fi
    else
        print_info "停止服务（保留数据）..."
        docker-compose down
        print_success "服务已停止，数据已保留"
    fi
}

# 初始化数据
init_data() {
    print_info "初始化数据..."
    
    # 运行数据库迁移
    print_info "运行数据库迁移..."
    docker exec -it ai_chat_app flask db upgrade
    
    # 创建管理员
    print_info "创建管理员账号..."
    docker exec -it ai_chat_app python scripts/create_admin.py
    
    # 初始化权限和角色
    if [ -f "scripts/init_permissions.py" ]; then
        print_info "初始化权限..."
        docker exec -it ai_chat_app python scripts/init_permissions.py
    fi
    
    if [ -f "scripts/init_roles.py" ]; then
        print_info "初始化角色..."
        docker exec -it ai_chat_app python scripts/init_roles.py
    fi
    
    print_success "数据初始化完成"
}

# 主函数
main() {
    # 如果没有参数，默认前台运行
    if [ $# -eq 0 ]; then
        check_docker
        start_foreground
        return
    fi

    # 解析参数
    case "$1" in
        -d|--daemon)
            check_docker
            start_daemon
            ;;
        -f|--foreground)
            check_docker
            start_foreground
            ;;
        -s|--status)
            check_docker
            show_status
            ;;
        -l|--logs)
            check_docker
            show_logs
            ;;
        -c|--check)
            check_docker
            check_data
            ;;
        init)
            check_docker
            init_data
            ;;
        stop)
            check_docker
            stop_services "$2"
            ;;
        -h|--help)
            show_help
            ;;
        *)
            print_error "未知选项: $1"
            show_help
            exit 1
            ;;
    esac
}

# 执行主函数
main "$@"