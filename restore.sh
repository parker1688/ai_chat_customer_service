#!/bin/bash

if [ -z "$1" ]; then
    echo "❌ 请指定备份文件"
    echo "用法: ./restore.sh backups/20260311_123456/database.sql"
    exit 1
fi

if [ ! -f "$1" ]; then
    echo "❌ 备份文件不存在: $1"
    exit 1
fi

echo "🔄 开始恢复数据..."
echo "⚠️  警告: 这会覆盖当前数据库！"

read -p "是否继续？(y/n) " -n 1 -r
echo
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "取消恢复"
    exit 0
fi

# 恢复数据库
echo "恢复数据库..."
cat "$1" | docker exec -i ai_chat_postgres psql -U chatuser chatdb

echo "✅ 数据恢复完成"
