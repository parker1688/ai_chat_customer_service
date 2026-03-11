#!/bin/bash

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

print_info() { echo -e "${BLUE}[INFO]${NC} $1"; }
print_success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
print_warning() { echo -e "${YELLOW}[WARNING]${NC} $1"; }

# 默认停止（保留数据）
if [ "$1" == "--clean" ]; then
    print_warning "⚠️  警告: 使用 --clean 会删除所有数据！"
    read -p "是否继续？(y/n) " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        print_info "停止服务并删除数据..."
        docker-compose down -v
        print_success "服务已停止，数据已删除"
    else
        print_info "取消操作"
    fi
else
    print_info "停止服务（保留数据）..."
    docker-compose down
    print_success "服务已停止，数据已保留"
fi
