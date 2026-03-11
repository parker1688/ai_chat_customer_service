# AI Chat Customer Service Platform
项目上下文冻结文档 (Context Freeze)

版本: v1.0
更新时间: 2026-03-04

---

# 一、项目概述

项目名称：

AI Chat Customer Service Platform

项目类型：

多租户 SaaS 智能客服系统（面向棋牌游戏平台）

核心功能：

- AI 自动客服
- 多租户平台
- 客服形象系统
- 意图识别
- 对话记录与学习
- 配额计费
- 管理后台
- 监控与告警

主要目标：

为多个棋牌游戏平台提供 **AI自动客服服务**。

---

# 二、技术架构

技术栈：

Backend:

- Python 3.11
- Flask
- Flask-SQLAlchemy
- Flask-Migrate
- Celery

Database:

- PostgreSQL 15

Cache:

- Redis

Message Queue:

- RabbitMQ

AI:

- 豆包大模型 API

Monitoring:

- Prometheus
- Grafana

Deployment:

- Docker
- Docker Compose
- Nginx
- Gunicorn

Testing:

- pytest
- locust

---

# 三、核心模块

项目结构：


api/
admin/
v1/

core/
auth
cache
doubao
db
metrics
queue

models/
tenant
admin
agent
conversation
api_call
operation_log

services/
tenant_service
agent_service
chat_service
intent_service
billing_service
stats_service

middleware/
auth
quota
metrics
request_id
logging
cors

tasks/
learning
billing
email

utils/
helpers
validators
logger
encrypt

tests/
unit tests
api tests
locust stress test


---

# 四、数据库核心表

主要表：

Tenant

租户平台

Agent

客服形象

TenantAgentConfig

客服策略配置

Conversation

对话记录

ApiCall

AI调用记录

Admin

后台管理员

OperationLog

后台操作日志

TenantConfig

租户配置

---

# 五、核心业务流程

用户请求流程：


User
↓
API /v1/chat
↓
Auth Middleware
↓
Quota Middleware
↓
Intent Service
↓
Agent Service
↓
Cache Check
↓
Doubao AI
↓
Personalization
↓
Save Conversation
↓
Consume Quota
↓
Async Learning
↓
Response


---

# 六、API结构

租户端 API：


POST /v1/auth/token
POST /v1/auth/refresh
POST /v1/auth/logout

POST /v1/chat
POST /v1/feedback
GET /v1/history
GET /v1/agents
POST /v1/chat/switch_agent


管理后台：


GET /admin/tenants
POST /admin/tenants
PUT /admin/tenants/<id>
DELETE /admin/tenants/<id>

GET /admin/agents
POST /admin/agents

GET /admin/stats
GET /admin/stats/overview
GET /admin/stats/rankings


---

# 七、缓存设计

Redis Key 示例：


tenant:{tenant_id}:quota
tenant:{tenant_id}:config
session:{session_id}:agent
chat_cache:{hash(question)}


---

# 八、异步任务

Celery Tasks：


learning.py

learn_from_conversation
batch_learn
update_model
analyze_feedback

billing.py

record_api_call
check_quota
generate_invoice

email.py

send_welcome_email
send_quota_warning
send_report_email


定时任务：


每日学习
每周模型优化
每小时配额检查
每月账单生成


---

# 九、监控指标

Prometheus Metrics：


request_count
request_duration
active_requests
tenant_quota_usage
api_call_count
cache_hit_ratio
doubao_cost
error_count


---

# 十、部署架构

Docker Services：


app
postgres
redis
rabbitmq
worker
beat
nginx


端口：


5000 Flask API
5432 PostgreSQL
6379 Redis
5672 RabbitMQ
15672 RabbitMQ UI
80 Nginx


---

# 十一、测试体系

单元测试：


tests/test_tenant_service.py
tests/test_agent_service.py
tests/test_intent_service.py
tests/test_auth.py


API测试：


tests/test_chat_api.py
tests/test_admin_api.py
tests/test_agent_api.py
tests/test_stats_api.py


压力测试：


tests/locustfile.py


---

# 十二、当前项目状态

完成度：

核心系统：

100%

API：

100%

Docker部署：

100%

监控：

100%

测试：

80%

当前系统已经具备：

- 企业级 SaaS 架构
- 多租户 AI 客服
- 监控告警
- 自动学习

---

# 十三、后续开发计划

下一阶段：

1. 向量知识库
2. RAG问答系统
3. AI客服训练平台
4. 多语言客服
5. 自动运营分析
6. AI客服质量评估

---

# 十四、重要注意事项

开发环境：


venv
python 3.11


运行：


docker-compose up -d


测试：


pytest


压力测试：


locust -f tests/locustfile.py


---

# Context Freeze 完成