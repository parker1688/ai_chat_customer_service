#!/bin/bash

echo "==============================="
echo "AI 客服系统 Smoke Test"
echo "==============================="

BASE_URL="http://localhost:5000"

echo ""
echo "1️⃣ 健康检查"
curl -s $BASE_URL/health
echo ""
echo "--------------------------------"

echo ""
echo "2️⃣ 租户登录"

LOGIN=$(curl -s -X POST $BASE_URL/api/v1/tenant/auth/login \
-H "Content-Type: application/json" \
-d '{
  "username": "hhkkll888",
  "password": "aa123456"
}')

echo $LOGIN
echo ""
echo "--------------------------------"

TOKEN=$(echo $LOGIN | python3 -c "import sys,json;print(json.load(sys.stdin)['data']['token'])")

echo ""
echo "Tenant Token:"
echo $TOKEN

echo ""
echo "--------------------------------"

echo ""
echo "3️⃣ 生成聊天链接"

CHAT=$(curl -s -X POST $BASE_URL/api/v1/auth/user/generate-link \
-H "Content-Type: application/json" \
-H "Authorization: Bearer $TOKEN" \
-d '{
 "user_id":"test_user_999"
}')

echo $CHAT
echo ""
echo "--------------------------------"

CHAT_TOKEN=$(echo $CHAT | python3 -c "import sys,json;print(json.load(sys.stdin)['data']['token'])")

echo ""
echo "Chat Token:"
echo $CHAT_TOKEN

echo ""
echo "--------------------------------"

echo ""
echo "4️⃣ 发送聊天消息"

curl -s -X POST $BASE_URL/api/v1/chat/send \
-H "Content-Type: application/json" \
-H "X-Conversation-Token: $CHAT_TOKEN" \
-d '{"content":"充值说明"}'

echo ""
echo ""
echo "==============================="
echo "测试完成"
echo "==============================="