#!/bin/bash自动化完成所有初始化工作

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}    项目一键初始化脚本${NC}"
echo -e "${BLUE}========================================${NC}"

# 1. 检查环境
echo -e "\n${YELLOW}1. 检查环境...${NC}"
./check_env.sh
if [ $? -ne 0 ]; then
    echo -e "${RED}环境检查失败，请先安装 Docker${NC}"
    exit 1
fi

# 2. 停止所有可能冲突的容器
echo -e "\n${YELLOW}2. 清理旧容器...${NC}"
docker stop $(docker ps -aq) 2>/dev/null
docker rm $(docker ps -aq) 2>/dev/null
echo -e "${GREEN}✓ 清理完成${NC}"

# 3. 启动服务
echo -e "\n${YELLOW}3. 启动所有服务...${NC}"
./dev.sh start
sleep 5

# 4. 初始化数据库
echo -e "\n${YELLOW}4. 初始化数据库...${NC}"
./dev.sh init-db

# 5. 检查服务状态
echo -e "\n${YELLOW}5. 服务状态:${NC}"
./dev.sh status

echo -e "\n${BLUE}========================================${NC}"
echo -e "${GREEN}✅ 初始化完成！${NC}"
echo -e "${BLUE}========================================${NC}"
echo -e "📝 常用命令:"
echo -e "   ./dev.sh start    - 启动服务"
echo -e "   ./dev.sh stop     - 停止服务"
echo -e "   ./dev.sh logs     - 查看日志"
echo -e "   ./dev.sh status   - 查看状态"
echo -e "   ./dev.sh db-shell - 进入数据库"
echo -e ""
echo -e "🌐 访问地址:"
echo -e "   后端API: http://localhost:5000"
echo -e "   健康检查: http://localhost:5000/health"
echo -e ""
echo -e "🔑 默认账号: admin / admin123"
echo -e "${BLUE}========================================${NC}"
