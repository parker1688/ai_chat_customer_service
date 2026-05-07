# AI Chat Customer Service System

AI Chat Customer Service 是一个 **多租户 SaaS 智能客服系统**，支持 AI 自动问答、知识库管理、会话管理、学习优化和运营统计。

系统由 **前端管理后台 + 后端服务 + AI学习系统** 组成。

---

# 系统功能

## AI客服能力

- AI自动回复
- RAG知识库问答
- 意图识别
- 多模型路由
- 自动学习优化

## 管理后台

- 用户管理
- 管理员管理
- 权限角色管理
- 租户管理
- 客服管理

## AI系统

- 知识库管理
- AI学习优化
- 会话训练
- A/B测试

## 运营系统

- 会话统计
- AI效果分析
- 操作日志
- 登录日志

## 商业系统

- 计费系统
- 租户套餐
- 使用统计

---

# 系统架构

```
                ┌───────────────┐
                │  Admin UI     │
                │  (React)      │
                └──────┬────────┘
                       │
                       ▼
                ┌───────────────┐
                │  API Gateway  │
                │  Flask        │
                └──────┬────────┘
                       │
      ┌────────────────┼────────────────┐
      ▼                ▼                ▼

 Tenant System    AI Service        Operation System

 tenants          knowledge          stats
 users            learning           logs
 agents           chat               billing
 roles            intent
 permissions      embedding

                       │
                       ▼

                 PostgreSQL
                     +
                    Redis
```

---

# 项目结构

## 后端

```
ai_chat_customer_service
```

```
api/
 ├── admin/            后台管理接口
 └── v1/               租户接口

services/              业务服务层
models/                数据模型
middleware/            中间件
core/                  核心组件
tasks/                 Celery任务
utils/                 工具函数
config/                系统配置
migrations/            数据库迁移
tests/                 测试
scripts/               初始化脚本
```

---

## 前端

```
ai-chat-admin-ui
```

```
src/

api/                  接口封装
components/           公共组件
hooks/                React Hooks
router/               路由

pages/

 admin/
  ├── users
  ├── tenants
  ├── agents
  ├── conversations
  ├── knowledge
  ├── learning
  ├── stats
  ├── logs
  ├── billing
  └── admins

 tenant/

 utils/
```

---

# 技术栈

## 后端

- Python 3.11
- Flask
- SQLAlchemy
- PostgreSQL
- Redis
- Celery

AI能力：

- OpenAI
- DeepSeek
- Doubao

---

## 前端

- React
- Vite
- Ant Design
- React Router
- Axios
- ECharts

---

# API接口

后台接口

```
/api/admin/*
```

租户接口

```
/api/v1/*
```

兼容说明

```
当前标准前缀：/api/v1/*
兼容旧路径：/v1/* 会在服务端透明映射到 /api/v1/*
例外：/v1/auth/* 保持原行为（不做映射）
```

### 租户三方数据同步接口

用于把租户业务系统中的用户数据同步到客服系统，支持用户基础信息、充值/提款、游戏记录、活动配置等扩展字段。

接口地址：

```
POST /api/v1/tenant/users/sync
```

鉴权与幂等：

```
Authorization: Bearer <tenant_token>
X-Idempotency-Key: <唯一请求ID，可选，建议必传>
```

签名（可选/可强制）：

```
X-Timestamp: <unix秒级时间戳>
X-Nonce: <一次性随机串，防重放>
X-Signature: <hmac_sha256_hex>
```

签名串拼接规则：

```
sign_payload = "{tenant_id}\n{timestamp}\n" + 请求原始body字节
signature = HMAC_SHA256(secret, sign_payload)
```

说明：

```
1) 当启用 TENANT_SYNC_REQUIRE_SIGNATURE=true 时，必须传签名头。
2) 未启用强制签名时，如传了签名头也会进行验签。
3) secret 优先使用 TENANT_SYNC_SIGN_SECRET，未配置时回退为租户 api_key。
4) nonce 会在 TENANT_SYNC_NONCE_TTL 秒内判重，重复 nonce 会被拒绝。
```

请求示例：

```json
{
       "users": [
              {
                     "user_id": "u1001",
                     "nickname": "张三",
                     "total_recharge": 1200.5,
                     "total_withdraw": 300,
                     "game_level": 15,
                     "recharge_records": [{"order_id": "r1", "amount": 100}],
                     "withdraw_records": [{"order_id": "w1", "amount": 10}],
                     "game_records": [{"game": "斗地主", "result": "win"}],
                     "activities": [{"id": "act1", "name": "新人活动"}]
              }
       ]
}
```

## 租户对接 API 文档（完整联调版）

本节用于租户技术团队直接对接后台 API，覆盖：鉴权、会话、聊天、用户资料同步、账单订阅。

### 1. 对接路径总览

推荐标准路径：

```
/api/v1/*
```

兼容路径：

```
/v1/*  -> 服务端透明映射到 /api/v1/*
/v1/auth/* 为例外（保持原路径，不映射）
```

### 2. 通用约定

请求头：

```
Content-Type: application/json
Authorization: Bearer <tenant_token>
```

统一成功响应：

```json
{
       "code": 0,
       "message": "success",
       "data": {}
}
```

注意事项：

```
1) 大部分接口错误时返回 HTTP 4xx/5xx + message。
2) /api/v1/tenant/users/* 目前采用历史契约：可能返回 HTTP 200，但通过 body.code/body.message 表示错误。
3) 对接方必须同时判断 HTTP 状态码与 body.code。
```

### 3. 鉴权方式

当前支持两类租户鉴权入口，任选其一：

#### A. 用户名密码模式（推荐运营后台场景）

```
POST /api/v1/tenant/auth/login
POST /api/v1/tenant/auth/refresh
GET  /api/v1/tenant/auth/verify
GET  /api/v1/tenant/auth/info
POST /api/v1/tenant/auth/change-password
POST /api/v1/tenant/auth/reset-api-key
```

登录请求示例：

```json
{
       "username": "tenant_demo",
       "password": "******"
}
```

登录成功响应（节选）：

```json
{
       "code": 0,
       "message": "success",
       "data": {
              "token": "<jwt>",
              "tenant": {
                     "id": 1,
                     "merchant_no": "MC_TEST_001",
                     "api_key": "..."
              }
       }
}
```

#### B. app_id/app_secret 模式（兼容旧接入）

```
POST /v1/auth/token
POST /v1/auth/refresh
POST /v1/auth/logout
```

token 请求示例：

```json
{
       "app_id": "your_app_id",
       "app_secret": "your_app_secret"
}
```

### 4. 推荐对接时序（最小闭环）

```
步骤1：租户获取 token
步骤2：初始化用户会话
步骤3：发送消息并接收 AI 回复
步骤4：周期性同步用户业务信息（充值/提款/活动等）
步骤5：必要时查询账单/配额
```

### 5. 会话与聊天接口

#### 5.1 初始化会话

```
POST /api/v1/chat/init
Header: Authorization: Bearer <tenant_token>
```

请求体：

```json
{
       "user_id": "u1001",
       "user_info": {
              "nickname": "张三",
              "avatar": "https://..."
       }
}
```

响应体（节选）：

```json
{
       "code": 0,
       "message": "success",
       "data": {
              "conversation_id": 1234567890,
              "session_id": "md5...",
              "user_id": "u1001@1",
              "token": "<conversation_token>",
              "token_expires_at": "2026-05-06T14:00:00"
       }
}
```

#### 5.2 发送消息

```
POST /api/v1/chat/send
Header: X-Conversation-Token: <conversation_token>
```

请求体：

```json
{
       "content": "充值多久到账",
       "content_type": "text"
}
```

响应体（节选）：

```json
{
       "code": 0,
       "message": "success",
       "data": {
              "response": {
                     "content": "...",
                     "source": "knowledge",
                     "sender": "AI客服"
              },
              "token_expires_in": 3590,
              "need_refresh": false
       }
}
```

`source` 取值：

```
knowledge | doubao | deepseek
```

#### 5.3 获取历史消息

```
GET /api/v1/chat/history?page=1&per_page=50
Header: X-Conversation-Token: <conversation_token>
```

#### 5.4 用户反馈

```
POST /api/v1/chat/feedback
Header: X-Conversation-Token: <conversation_token>
```

请求体：

```json
{
       "rating": 5,
       "feedback": "问题已解决",
       "resolved": true
}
```

#### 5.5 上传附件

```
POST /api/v1/chat/upload
Header: X-Conversation-Token: <conversation_token>
Content-Type: multipart/form-data
```

表单字段：

```
conversation_id: 会话ID
type: image | file
file: 上传文件
```

大小限制：

```
image <= 5MB
file  <= 10MB
```

#### 5.6 Token 状态

```
GET /api/v1/chat/token-status
Header: X-Conversation-Token: <conversation_token>
```

### 6. 用户认证辅助接口（可选）

以下接口位于 `/api/v1/auth/user/*`，用于对接方管理用户会话 token 生命周期：

```
POST /api/v1/auth/user/login
POST /api/v1/auth/user/refresh-token
GET  /api/v1/auth/user/verify
POST /api/v1/auth/user/logout
GET  /api/v1/auth/user/info
POST /api/v1/auth/user/generate-link
```

### 7. 租户用户资料同步接口

```
POST /api/v1/tenant/users/sync
Header:
       Authorization: Bearer <tenant_token>
       X-Idempotency-Key: <唯一请求ID，建议必传>
       X-Timestamp: <unix秒级时间戳>
       X-Nonce: <一次性随机串>
       X-Signature: <hmac_sha256_hex>
```

请求体（节选）：

```json
{
       "users": [
              {
                     "user_id": "u1001",
                     "nickname": "张三",
                     "total_recharge": 1200.5,
                     "total_withdraw": 300,
                     "game_level": 15,
                     "recharge_records": [{"order_id": "r1", "amount": 100}],
                     "withdraw_records": [{"order_id": "w1", "amount": 10}],
                     "game_records": [{"game": "斗地主", "result": "win"}],
                     "activities": [{"id": "act1", "name": "新人活动"}]
              }
       ]
}
```

签名算法：

```
sign_payload = "{tenant_id}\n{timestamp}\n" + 请求原始body字节
signature = HMAC_SHA256(secret, sign_payload)
```

安全规则：

```
1) TENANT_SYNC_REQUIRE_SIGNATURE=true 时，必须传签名头。
2) 传入签名头后，无论是否强制签名都会校验。
3) secret 优先 TENANT_SYNC_SIGN_SECRET，未配置则回退租户 api_key。
4) nonce 在 TENANT_SYNC_NONCE_TTL 时间窗内去重，重复会返回 replayed_sync_nonce。
5) X-Idempotency-Key 相同请求会返回首次结果，防止重复入库。
```

### 8. 租户用户管理接口（按需）

位于 `/api/v1/tenant/users/*`：

```
GET    /api/v1/tenant/users
GET    /api/v1/tenant/users/<user_id>
PUT    /api/v1/tenant/users/<user_id>
GET    /api/v1/tenant/users/<user_id>/profile
POST   /api/v1/tenant/users/<user_id>/tags
DELETE /api/v1/tenant/users/<user_id>/tags/<tag>
GET    /api/v1/tenant/users/stats
GET    /api/v1/tenant/users/tags/stats
GET    /api/v1/tenant/users/search
```

### 9. 账单与订阅接口（按需）

位于 `/api/v1/tenant/billing/*`：

```
GET  /api/v1/tenant/billing/usage
GET  /api/v1/tenant/billing/invoices
GET  /api/v1/tenant/billing/invoices/<invoice_id>
POST /api/v1/tenant/billing/invoices/<invoice_id>/pay
POST /api/v1/tenant/billing/invoices/<invoice_id>/payment-callback
GET  /api/v1/tenant/billing/plans
GET  /api/v1/tenant/billing/subscription
POST /api/v1/tenant/billing/subscription
POST /api/v1/tenant/billing/subscription/cancel
```

### 10. 常见错误码与处理建议

#### 10.1 错误响应结构

标准错误响应（多数接口）：

```json
{
       "code": 401,
       "message": "invalid_token"
}
```

历史兼容响应（`/api/v1/tenant/users/*` 部分接口）：

```json
{
       "code": 401,
       "message": "invalid_sync_signature"
}
```

说明：

```
该类接口可能返回 HTTP 200，但 body.code != 0 表示失败。
```

#### 10.2 鉴权与身份类

| 错误码(message) | 常见HTTP状态 | 触发条件 | 建议处理 |
| --- | --- | --- | --- |
| missing_token | 401 | 缺少 Authorization 或 conversation token | 补齐 token 并重试 |
| invalid_token | 401 | token 无效/解析失败/类型不匹配 | 重新登录获取新 token |
| tenant_not_found | 401 | token 对应租户不存在 | 检查租户状态与环境配置 |
| Token expired / token_expired | 401 | token 过期 | 调用 refresh 或重新登录 |

#### 10.3 同步安全类（`/api/v1/tenant/users/sync`）

| 错误码(message) | 常见HTTP状态 | 触发条件 | 建议处理 |
| --- | --- | --- | --- |
| missing_sync_signature | 401 | 开启签名校验但缺少 X-Timestamp / X-Signature | 补齐签名头 |
| invalid_sync_signature | 401 | HMAC 计算结果不一致 | 检查签名原文是否使用“原始 body 字节” |
| invalid_sync_timestamp | 401 | X-Timestamp 非法 | 使用秒级 Unix 时间戳 |
| expired_sync_timestamp | 401 | 时间戳超出允许窗口 | 校准服务端时间并重发 |
| missing_sync_nonce | 401 | 缺少 X-Nonce | 补充 nonce（一次性随机串） |
| replayed_sync_nonce | 401 | nonce 重复（防重放触发） | 更换 nonce 后重试 |
| sync_signature_not_configured | 500 | 服务端未配置签名密钥且无租户回退密钥 | 联系平台管理员配置密钥 |

#### 10.4 聊天与业务参数类

| 错误码(message) | 常见HTTP状态 | 触发条件 | 建议处理 |
| --- | --- | --- | --- |
| content is required | 400 | 发送消息缺少 content | 补齐内容字段 |
| conversation not found | 404 | 会话不存在或已失效 | 重新调用 `/api/v1/chat/init` |
| conversation does not belong to user | 403 | token 与会话用户不一致 | 使用正确的 conversation token |
| users must be a non-empty array | 400 | 同步接口 users 为空或类型错误 | 传入非空数组 |
| invoice_not_found | 404 | 账单不存在或非当前租户 | 校验 invoice_id 与租户归属 |

#### 10.5 重试策略建议

```
1) 401 鉴权错误：优先刷新 token，失败则重新登录。
2) 签名错误：先本地重算签名并记录 sign_payload，再重试一次。
3) replayed_sync_nonce：必须更换 X-Nonce，禁止原包重放。
4) 参数错误（400）：修正请求体后再重试，避免无效重试风暴。
5) 服务错误（500）：建议指数退避重试（1s/2s/4s，最多3次）。
```

---

# 安装运行

## 后端

安装依赖

```
pip install -r requirements.txt
```

初始化数据库

```
flask db upgrade
```

初始化角色权限

```
python scripts/init_roles.py
python scripts/init_permissions.py
```

创建管理员

```
python scripts/create_admin.py
```

启动服务

```
python app.py
```

或者

```
gunicorn -c gunicorn.dev.py wsgi:app
```

---

# Celery任务

```
celery -A celery_app worker -l info
```

## 新增环境变量说明

```
# 启动时是否执行历史库自动补丁（默认关闭，建议生产保持关闭）
ENABLE_STARTUP_SCHEMA_PATCHES=false

# 测试环境是否初始化 Redis（默认关闭）
ENABLE_REDIS_IN_TESTS=0
```

---

# 前端运行

进入前端目录

```
cd ai-chat-admin-ui
```

安装依赖

```
npm install
```

启动开发环境

```
npm run dev
```

访问

```
http://localhost:5173
```

---

# Docker部署

```
docker-compose up -d
```

---

# 默认管理员

```
username: admin
password: admin123
```

---

# 系统模块

## 用户系统

```
users
admins
roles
permissions
```

## 租户系统

```
tenants
tenant_users
tenant_agents
tenant_stats
tenant_billing
```

## AI系统

```
knowledge
learning
chat
intent
embedding
```

## 运营系统

```
stats
logs
billing
```

---

# 未来规划

- WebSocket实时客服
- 向量数据库
- Kubernetes部署
- AI模型自动调度
- SaaS多区域部署

---

# License

MIT License