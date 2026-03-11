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