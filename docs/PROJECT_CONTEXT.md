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

# 八、2026-05 资金与活动策略配置升级（v1.2）

背景：

- 多租户场景下，资金咨询与活动咨询关键词不能写死。
- 运营需要在后台直接新增/调整策略，而不是只能维护固定字段。

已落地能力：

- 聊天意图识别支持“系统默认 + 租户覆盖”：
	- 充值关键词
	- 提现关键词
	- 未到账关键词
	- 活动关键词
- 新增租户策略接口（admin/tenant 均可访问）：
	- GET /api/admin/tenant-strategy
	- PUT /api/admin/tenant-strategy
- 支持固定策略字段与自定义策略项并存：
	- 固定字段用于资金规则引擎核心阈值与关键词
	- 自定义策略通过 custom_strategies 动态新增/更新/删除

权限与访问规则：

- tenant：只能读取和更新自身策略。
- admin：可通过 tenant_id 指定任意租户进行读取和更新。

前端后台能力：

- admin 菜单新增“租户策略”。
- tenant 菜单新增“策略配置”。
- 页面支持新增/删除自定义策略键值对（非固定化）。

测试回归：

- 已覆盖 tenant/admin 访问控制。
- 已覆盖 custom_strategies 的新增、更新、替换删除行为。

运行时接线（v1.3）：

- 自定义策略已接入聊天规则引擎运行路径（不仅是存储）：
	- activity_recommendation_enabled: 关闭后活动问题不走规则引擎，转入后续 AI 路由。
	- finance_rule_engine_enabled: 关闭后资金问题不走规则引擎，转入后续 AI 路由。
	- finance_escalate_reply_suffix: 自动升级回复追加租户自定义后缀话术。
	- finance_in_progress_reply_suffix: 处理中回复追加租户自定义后缀话术。
	- activity_reply_suffix: 活动推荐回复追加租户自定义后缀话术。

- 已新增回归验证：
	- 关闭 activity_recommendation_enabled 后，活动咨询 source 不再是 rule_engine。
	- 设置 finance_escalate_reply_suffix 后，升级回复包含自定义后缀。

- 资金规则阈值现已在运行时读取租户配置（不再仅使用系统默认）：
	- finance_repeat_inquiry_threshold
	- finance_identify_max_rounds
	- finance_multi_order_lookback_minutes

- 阈值生效测试覆盖已补齐：
	- repeat_threshold：设为2后第2次咨询即升级人工。
	- identify_max_rounds：设为2后第2轮未定位订单即升级人工。
	- lookback_minutes：设为1后，超过1分钟的异常订单不再纳入判定窗口。

模板库增强（v1.4）：

- 新增模板接口：GET /api/admin/tenant-strategy/templates
- admin/tenant 均可读取模板列表，用于前端一键添加常用自定义策略。
- 当前内置模板：
	- rule_switches（规则开关）
	- finance_reply_suffix（资金话术后缀）
	- activity_reply_suffix（活动话术后缀）

- 前端策略页已支持“模板一键添加”，避免手工输入策略键名。

审计增强（v1.5）：

- 租户策略更新接口已接入 OperationLog 审计。
- 记录内容包含：
	- 固定策略改动（fixed_changed，含 old/new）
	- 自定义策略新增（custom_added）
	- 自定义策略更新（custom_updated，含 old/new）
	- 自定义策略删除（custom_deleted）
	- 操作人信息（admin/tenant）与请求元数据
- 接口响应新增 audit_log_id 便于追踪审计记录。

模块化重构（v1.6）：

- 新增 services/tenant_strategy_service.py 作为策略读取与类型转换的统一服务层。
- user_chat 规则引擎与 admin/tenant 策略API已改为复用该服务，避免多处重复实现。
- 当前统一能力：
	- 固定策略默认值回退
	- 租户整型策略读取（含容错）
	- 自定义策略映射读取
	- 意图关键词集合构建（系统默认 + 租户覆盖）

缓存增强（v1.7）：

- TenantStrategyService 已新增 tenant 级策略缓存：
	- Redis 可用时走 Redis 缓存
	- Redis 不可用时走进程内本地缓存兜底
	- 测试环境默认关闭该缓存，避免测试间污染
- 策略更新成功后会主动失效对应 tenant 缓存，保证读写一致性。
- 新增配置项：TENANT_STRATEGY_CACHE_TTL（默认 60 秒）。

编排增强（v1.8）：

- 新增 services/strategy_orchestrator.py 作为策略执行编排层。
- user_chat 规则引擎已改为通过编排层统一获取：
	- 规则开关（finance_rule_engine_enabled / activity_recommendation_enabled）
	- 阈值参数（lookback / repeat / identify rounds）
	- 话术后缀（activity / finance escalate / finance in-progress）
	- 意图关键词集合
- 目标：把策略读取与规则执行解耦，便于后续扩展执行链与新增策略类型。

插件化增强（v1.9）：

- 新增 services/rule_engine_handlers.py 处理器模块。
- 当前已拆分处理器：
	- ActivityQueryHandler
	- FinancePendingHandler
- user_chat 的 _run_rule_engine 已改为“意图识别 + handler 调度”模式，支持后续按意图注册新处理器。

处理器注册增强（v2.0）：

- handler 注册表已外置（HANDLER_REGISTRY + build_handler_chain）。
- 支持通过策略/配置控制 handler 顺序（rule_handler_order，CSV）。
- 新增 HumanTransferHandler：
	- 命中 human_transfer_keywords 时直接走升级链路。
	- 返回 rule_engine_escalated 并触发工单创建。

安全加固（v2.1）：

- handler 顺序配置已接入白名单校验与去重（sanitize_handler_order）。
- 非法 handler 名称会被忽略；当配置全非法时自动回退默认安全链路。
- finance_pending 处理器被强制保底挂载，防止误配置导致资金规则链路丢失。

可观测增强（v2.2）：

- 新增规则处理器指标：
	- ai_customer_rule_handler_hits_total
	- ai_customer_rule_handler_duration_seconds
	- ai_customer_rule_handler_fallback_total
- 规则引擎分发新增结构化日志字段：
	- intent
	- handler_order_resolved
	- handler_order_invalid
	- source
	- need_human
- 已补回归验证埋点触发：
	- handler 命中/耗时指标触发
	- 非法 handler 顺序回退指标触发

健康概览增强（v2.3）：

- 规则处理器指标已按 tenant 维度打标：
	- ai_customer_rule_handler_hits_total{tenant_id,...}
	- ai_customer_rule_handler_duration_seconds{tenant_id,...}
	- ai_customer_rule_handler_fallback_total{tenant_id,...}
- 新增 admin 规则链路健康概览接口：
	- GET /api/admin/stats/rule-engine-health
	- 支持 tenant_id 与 hours 参数（hours 上限 168）
	- 返回对话升级率、策略更新次数（admin/tenant 分布）、工单总数等概览

规则链路日志聚合增强（v2.4）：

- 规则引擎事件新增持久化操作日志（module=rule_engine）：
	- dispatch：记录命中的 handler
	- fallback：记录回退原因（如 all_invalid、invalid_handler_names）
- 规则健康接口增强 TopN 聚合：
	- 支持 top_n 参数（默认 5，上限 20）
	- 新增 handlers.dispatch_top（handler 命中 TopN）
	- 新增 handlers.fallback_reason_top（回退原因 TopN）


# 八、2026-05 资金与活动咨询需求冻结（v1.1）

适用场景：

- 充值未到账
- 提现未到账
- 优惠活动咨询

冻结规则：

1. 充值未到账升级阈值：10分钟。
2. 提现未到账升级阈值：10分钟。
3. 资金类咨询 100% 走规则引擎（禁止仅依赖大模型自由判断）。
4. AI 不允许做补偿承诺。
5. 同一订单重复咨询达到3次，自动升级人工。
6. 自动升级时必须创建工单，并分配在线客服。
7. 活动咨询需基于用户画像推荐最适合活动，并输出推荐原因。
8. 租户后台需支持可视化策略配置页（阈值、轮次、分配策略等）。

多笔订单定位规则（关键）：

1. 若10分钟窗口内存在多笔未成功订单，AI必须先索要订单号。
2. 可接受“订单号”或“时间+金额”辅助定位。
3. 最多追问3轮；第3轮仍无法定位，自动创建“订单待确认”工单并转人工。
4. 未定位具体订单前，不得给出到账异常定论或补偿导向话术。

工单最小字段：

- case_type（充值异常/提现异常/订单待确认/活动争议）
- tenant_id
- user_id
- conversation_id
- order_id（可空）
- candidate_orders（多订单时）
- trigger_reason（超时/重复咨询/无法定位/失败状态）
- assigned_agent_id
- created_at

验收摘要：

1. 充值/提现单笔超10分钟未成功 -> 自动升级并建单。
2. 同订单第3次咨询 -> 自动升级并建单。
3. 多笔未成功 -> 先追问订单号；三轮未定位 -> 建单转人工。
4. 活动咨询 -> 返回个性化推荐与理由。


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