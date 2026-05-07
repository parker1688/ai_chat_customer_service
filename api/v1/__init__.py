"""
API v1 蓝图注册
统一注册所有v1版本的API
"""
from flask import Blueprint

# 导入各个模块的蓝图
from .user_chat import bp as user_chat_bp
from .user_auth import bp as user_auth_bp
from .auth import bp as auth_bp
from .stats import bp as stats_bp
from .tenant import bp as tenant_bp

# 导入客服蓝图
from .agent import agent_bp

# 导入租户子模块蓝图
from .tenant_users import bp as tenant_users_bp
from .tenant_agents import bp as tenant_agents_bp
from .tenant_stats import bp as tenant_stats_bp
from .tenant_billing import bp as tenant_billing_bp

# 创建主蓝图
api_v1 = Blueprint("api_v1", __name__)

# 注册所有子蓝图
api_v1.register_blueprint(user_chat_bp, name="user_chat_bp")          # /api/v1/chat/*
api_v1.register_blueprint(user_auth_bp)                               # /api/v1/auth/user/*
api_v1.register_blueprint(auth_bp)                                    # /api/v1/auth/*
api_v1.register_blueprint(stats_bp)                                   # /api/v1/stats/*
api_v1.register_blueprint(tenant_bp)                                  # /api/v1/tenant/*
api_v1.register_blueprint(agent_bp)                                   # /api/v1/agent/*

# 注册租户子模块蓝图
api_v1.register_blueprint(tenant_users_bp)                            # /api/v1/tenant/users/*
api_v1.register_blueprint(tenant_agents_bp)                           # /api/v1/tenant/agents/*
api_v1.register_blueprint(tenant_stats_bp)                            # /api/v1/tenant/stats/*
api_v1.register_blueprint(tenant_billing_bp)                          # /api/v1/tenant/billing/*

# 打印注册信息
print("\n📦 已注册的v1 API蓝图:")
print(f"   ├─ user_chat    -> {user_chat_bp.url_prefix} (用户聊天接口)")
print(f"   ├─ user_auth    -> {user_auth_bp.url_prefix} (用户认证)")
print(f"   ├─ auth         -> {auth_bp.url_prefix} (认证)")
print(f"   ├─ stats        -> {stats_bp.url_prefix} (统计)")
print(f"   ├─ tenant       -> {tenant_bp.url_prefix} (租户管理)")
print(f"   ├─ agent        -> {agent_bp.url_prefix} (客服端)")
print(f"   ├─ tenant_users -> {tenant_users_bp.url_prefix} (租户用户管理)")
print(f"   ├─ tenant_agents -> {tenant_agents_bp.url_prefix} (租户客服管理)")
print(f"   ├─ tenant_stats -> {tenant_stats_bp.url_prefix} (租户统计)")
print(f"   └─ tenant_billing -> {tenant_billing_bp.url_prefix} (租户账单)")

# 导出 api_v1 蓝图
__all__ = ["api_v1"]
