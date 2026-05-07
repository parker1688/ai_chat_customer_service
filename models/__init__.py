"""
Models package

统一导出所有数据库模型，方便：
1. Flask-Migrate 自动识别
2. 统一导入模型
"""

from extensions import db

# 先导入基础模型（没有外部依赖或依赖较少的模型）
from .tenant import Tenant, TenantConfig
from .admin import Admin
from .agent import Agent, TenantAgentConfig
from .user import User  # User 要在 Conversation 之前导入，因为 Conversation 依赖 User
from .user_avatar_preset import UserAvatarPreset
from .knowledge_base import KnowledgeBase
from .knowledge_history import KnowledgeHistory  # 新增
from .system_config import SystemConfig

# 导入依赖 User 的模型
from .conversation import Conversation, ApiCall  # Conversation 依赖 User
from .message import Message, QuickReply, WelcomeMessage  # Message 依赖 Conversation

# 导入其他模型
from .operation_log import OperationLog, LoginLog

# 角色和权限模型
from .role import Role
from .permission import Permission

# 最后导入依赖多个其他模型的模型
from .user_token import UserToken  # UserToken 依赖 User 和 Conversation

# 计费模型
from .billing import PricePlan, TenantSubscription, UsageRecord, Invoice

__all__ = [
    "db",
    
    # tenant
    "Tenant",
    "TenantConfig",
    "Role",
    
    # admin
    "Admin",
    
    # agent
    "Agent",
    "TenantAgentConfig",
    
    # user
    "User",
    "UserAvatarPreset",
    
    # conversation
    "Conversation",
    "ApiCall",
    
    # message
    "Message",
    "QuickReply",
    "WelcomeMessage",
    
    # knowledge
    "KnowledgeBase",
    "KnowledgeHistory",  # 新增
    
    # operation log
    "OperationLog",
    "LoginLog",
    
    # system config
    "SystemConfig",
    
    # permissions
    "Permission",
    
    # user token
    "UserToken",
]