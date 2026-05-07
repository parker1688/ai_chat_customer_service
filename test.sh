#接口测试

TOKEN="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJhZG1pbl9pZCI6MSwidXNlcm5hbWUiOiJhZG1pbiIsInJvbGUiOiJzdXBlcl9hZG1pbiIsImV4cCI6MTc3MzM0NjgxOX0.uUPRLjYRUCIYm9spUeDhKo_5_TDof8Ubgft5XsQl37s"
BASE_URL="http://localhost:5000"
LOG_FILE="api_test_$(date +%Y%m%d_%H%M%S).log"

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo "=========================================" | tee -a $LOG_FILE
echo "开始测试所有接口" | tee -a $LOG_FILE
echo "时间: $(date)" | tee -a $LOG_FILE
echo "Token: ${TOKEN:0:20}..." | tee -a $LOG_FILE
echo "=========================================" | tee -a $LOG_FILE
echo ""

# 测试函数
test_api() {
    local name=$1
    url=$2
    local expected_code=${3:-0}
    
    echo -e "\n${BLUE}---------- $name ----------${NC}" | tee -a $LOG_FILE
    echo "URL: $url" | tee -a $LOG_FILE
    
    # 发送请求并保存响应
    response=$(curl -s -w "\n%{http_code}" -X GET "$url" -H "Authorization: Bearer $TOKEN")
    http_code=$(echo "$response" | tail -n1)
    body=$(echo "$response" | sed '$d')
    
    # 尝试提取 code
    code=$(echo "$body" | jq -r '.code' 2>/dev/null || echo "parse_error")
    
    echo "HTTP状态码: $http_code" | tee -a $LOG_FILE
    
    if [ "$code" = "parse_error" ]; then
        echo -e "${RED}❌ JSON解析错误${NC}" | tee -a $LOG_FILE
        echo "原始响应: $body" | tee -a $LOG_FILE
    elif [ "$code" = "$expected_code" ]; then
        echo -e "${GREEN}✅ 成功 (code: $code)${NC}" | tee -a $LOG_FILE
    else
        echo -e "${RED}❌ 失败 (code: $code)${NC}" | tee -a $LOG_FILE
        echo "完整响应:" | tee -a $LOG_FILE
        echo "$body" | jq '.' 2>/dev/null || echo "$body" | tee -a $LOG_FILE
    fi
    
    echo "---------- 结束 ----------" | tee -a $LOG_FILE
}

# 1. 统计接口
test_api "1.1 stats/overview" "$BASE_URL/api/admin/stats/overview"
test_api "1.2 stats/trend" "$BASE_URL/api/admin/stats/trend?days=7"
test_api "1.3 stats/tenant-ranking" "$BASE_URL/api/admin/stats/tenant-ranking?limit=5"
test_api "1.4 stats/conversation-analysis" "$BASE_URL/api/admin/stats/conversation-analysis"
test_api "1.5 stats/user-analysis" "$BASE_URL/api/admin/stats/user-analysis?days=30"
test_api "1.6 stats/message-analysis" "$BASE_URL/api/admin/stats/message-analysis"
test_api "1.7 stats/performance" "$BASE_URL/api/admin/stats/performance"
test_api "1.8 stats/hot-keywords" "$BASE_URL/api/admin/stats/hot-keywords?start_date=2026-03-04&end_date=2026-03-11"

# 2. 租户接口
test_api "2.1 tenants list" "$BASE_URL/api/admin/tenants?page=1&per_page=10"
test_api "2.2 tenants roles" "$BASE_URL/api/admin/tenants/roles"

# 3. 管理员接口
test_api "3.1 admins list" "$BASE_URL/api/admin/admins?page=1&per_page=10"

# 4. 客服接口
test_api "4.1 agents list" "$BASE_URL/api/admin/agents?page=1&per_page=10"

# 5. 会话接口
test_api "5.1 conversations list" "$BASE_URL/api/admin/conversations?page=1&per_page=10"

# 6. 知识库接口
test_api "6.1 knowledge list" "$BASE_URL/api/admin/knowledge?page=1&per_page=10"

# 7. 当前用户接口
test_api "7.1 me" "$BASE_URL/api/admin/me/me"
test_api "7.2 me/permissions" "$BASE_URL/api/admin/me/permissions"

# 8. 权限接口
test_api "8.1 permissions list" "$BASE_URL/api/admin/permissions"

# 9. 角色接口
test_api "9.1 roles list" "$BASE_URL/api/admin/roles"

# 10. 日志接口
test_api "10.1 operation logs" "$BASE_URL/api/admin/logs/operation?page=1&per_page=10"
test_api "10.2 login logs" "$BASE_URL/api/admin/logs/login?page=1&per_page=10"

# 11. 系统接口
test_api "11.1 system status" "$BASE_URL/api/admin/system/status"

# 12. 测试接口
test_api "12.1 ping" "$BASE_URL/api/admin/test/ping"

echo ""
echo "=========================================" | tee -a $LOG_FILE
echo "测试完成" | tee -a $LOG_FILE
echo "详细日志已保存到: $LOG_FILE" | tee -a $LOG_FILE
echo "=========================================" | tee -a $LOG_FILE

echo "" | tee -a $LOG_FILE
echo "13️⃣ 运行安全回归测试 (pytest)" | tee -a $LOG_FILE
if [ -x "venv/bin/pytest" ]; then
    venv/bin/pytest -q tests/test_security_regressions.py | tee -a $LOG_FILE
    if [ ${PIPESTATUS[0]} -eq 0 ]; then
        echo -e "${GREEN}✅ 安全回归测试通过${NC}" | tee -a $LOG_FILE
    else
        echo -e "${RED}❌ 安全回归测试失败${NC}" | tee -a $LOG_FILE
    fi
else
    echo -e "${YELLOW}⚠️ 未检测到 venv/bin/pytest，跳过 pytest 回归测试${NC}" | tee -a $LOG_FILE
fi