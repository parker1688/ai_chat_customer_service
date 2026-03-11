"""
API v1 蓝图注册
统一注册所有v1版本的API
"""
from flask import Blueprint

# 导入各个模块的蓝图
from .chat import bp as chat_bp
from .user_chat import bp as user_chat_bp
from .user_auth import bp as user_auth_bp
from .auth import bp as auth_bp
from .stats import bp as stats_bp
from .tenant import bp as tenant_bp  # 合并后的租户蓝图（包含认证和业务接口）

# 创建主蓝图
api_v1 = Blueprint("api_v1", __name__)

# 注册所有子蓝图
api_v1.register_blueprint(chat_bp)                    # /api/v1/chat/* (原有聊天接口)
api_v1.register_blueprint(user_chat_bp)                # /api/v1/chat/* (用户聊天接口，增强版)
api_v1.register_blueprint(user_auth_bp)                # /api/v1/auth/user/* (用户认证)
api_v1.register_blueprint(auth_bp)                     # /api/v1/auth/* (原有认证)
api_v1.register_blueprint(stats_bp)                    # /api/v1/stats/* (统计)
api_v1.register_blueprint(tenant_bp)                   # /api/v1/tenant/* (租户管理，包含认证接口)

# 打印注册信息
print("\n📦 已注册的v1 API蓝图:")
print(f"   ├─ chat         -> {chat_bp.url_prefix} (原有聊天接口)")
print(f"   ├─ user_chat    -> {user_chat_bp.url_prefix} (用户聊天增强版)")
print(f"   ├─ user_auth    -> {user_auth_bp.url_prefix} (用户认证)")
print(f"   ├─ auth         -> {auth_bp.url_prefix} (认证)")
print(f"   ├─ stats        -> {stats_bp.url_prefix} (统计)")
print(f"   └─ tenant       -> {tenant_bp.url_prefix} (租户管理，包含 /auth/* 认证接口)")