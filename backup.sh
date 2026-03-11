#!/bin/bash

BACKUP_DIR="./backups/$(date +%Y%m%d_%H%M%S)"
mkdir -p $BACKUP_DIR

echo "📦 开始备份数据..."

# 备份 PostgreSQL
echo "备份数据库..."
docker exec ai_chat_postgres pg_dump -U chatuser chatdb > $BACKUP_DIR/database.sql

# 备份重要配置文件
echo "备份配置文件..."
cp docker-compose.yml $BACKUP_DIR/
cp .env $BACKUP_DIR/ 2>/dev/null

echo "✅ 备份完成: $BACKUP_DIR"
echo "📝 要恢复数据，运行: docker exec -i ai_chat_postgres psql -U chatuser chatdb < $BACKUP_DIR/database.sql"
