# api/v1/agent/__init__.py
"""
客服端蓝图注册
"""
from flask import Blueprint

# 创建客服主蓝图
agent_bp = Blueprint("agent", __name__, url_prefix="/api/v1/agent")

# 导入子模块
from . import auth
from . import conversations
from . import stats
from . import status

# 注册子蓝图
agent_bp.register_blueprint(auth.bp, url_prefix='/auth')           # -> /api/v1/agent/auth/*
agent_bp.register_blueprint(conversations.bp, url_prefix='/conversations')  # -> /api/v1/agent/conversations/*
agent_bp.register_blueprint(stats.bp, url_prefix='/stats')         # -> /api/v1/agent/stats/*
agent_bp.register_blueprint(status.bp, url_prefix='/status')       # -> /api/v1/agent/status/*

print("\n📦 已注册的客服端API蓝图:")
print("   ├─ auth          -> /api/v1/agent/auth/*")
print("   ├─ conversations -> /api/v1/agent/conversations/*")
print("   ├─ stats         -> /api/v1/agent/stats/*")
print("   └─ status        -> /api/v1/agent/status/*")