#!/bin/bash

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}    环境检查工具${NC}"
echo -e "${BLUE}========================================${NC}"

# 检查 Docker
echo -n "Docker: "
if command -v docker &> /dev/null; then
    echo -e "${GREEN}✓ 已安装${NC}"
else
    echo -e "${RED}✗ 未安装${NC}"
    exit 1
fi

# 检查 Docker Compose
echo -n "Docker Compose: "
if command -v docker-compose &> /dev/null; then
    echo -e "${GREEN}✓ 已安装${NC}"
else
    echo -e "${RED}✗ 未安装${NC}"
    exit 1
fi

# 检查端口
echo -e "\n${BLUE}端口检查:${NC}"
for port in 5000 5432 6379; do
    echo -n "端口 $port: "
    if lsof -i:$port &> /dev/null; then
        process=$(lsof -i:$port | tail -1 | awk '{print $1}')
        echo -e "${YELLOW}⚠ 被 $process 占用${NC}"
    else
        echo -e "${GREEN}✓ 可用${NC}"
    fi
done

# 检查必要的目录
echo -e "\n${BLUE}目录检查:${NC}"
for dir in logs postgres_data redis_data; do
    if [ ! -d "$dir" ]; then
        mkdir -p "$dir"
        echo -e "$dir: ${GREEN}✓ 已创建${NC}"
    else
        echo -e "$dir: ${GREEN}✓ 已存在${NC}"
    fi
done

# 检查 .env 文件
echo -e "\n${BLUE}环境变量检查:${NC}"
if [ ! -f ".env" ]; then
    echo -e "${YELLOW}⚠  .env 文件不存在，创建默认配置${NC}"
    cat > .env << 'ENVEOF'
FLASK_APP=app.py
FLASK_ENV=development
SECRET_KEY=dev-secret-key-change-in-production
DATABASE_URL=postgresql://chatuser:chatpass@postgres:5432/chatdb
REDIS_URL=redis://redis:6379/0
ENVEOF
    echo -e "${GREEN}✓ .env 文件已创建${NC}"
else
    echo -e "${GREEN}✓ .env 文件已存在${NC}"
fi

echo -e "\n${BLUE}========================================${NC}"
echo -e "${GREEN}环境检查完成！${NC}"
echo -e "${BLUE}========================================${NC}"
