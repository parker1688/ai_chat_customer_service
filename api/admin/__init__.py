#ai_chat_customer_service/api/admin/__init__.py
from . import users
from . import tenants
from . import agents
from . import knowledge
from . import stats
from . import conversations
from . import admins
from . import billing
from . import ai_config
from . import logs
from . import logout
from . import me
from . import payment_config
from . import roles
from . import permissions
from . import system
from . import learning
from . import test
from . import integration_docs
from . import tenant_strategy

# 导出支付配置蓝图
from .payment_config import bp as payment_config_bp

__all__ = [
    'users',
    'tenants',
    'agents',
    'knowledge',
    'stats',
    'conversations',
    'admins',
    'billing',
    'ai_config',
    'logs',
    'logout',
    'me',
    'payment_config',
    'payment_config_bp',
    'roles',
    'permissions',
    'system',
    'learning',
    'test',
    'integration_docs',
    'tenant_strategy'
]


def register_blueprints(app):
    """注册所有Admin蓝图"""
    try:
        app.register_blueprint(users.bp)
        app.register_blueprint(tenants.bp)
        app.register_blueprint(agents.bp)
        app.register_blueprint(knowledge.bp)
        app.register_blueprint(stats.bp)
        app.register_blueprint(conversations.bp)
        app.register_blueprint(admins.bp)
        app.register_blueprint(billing.bp)
        app.register_blueprint(ai_config.bp)
        app.register_blueprint(logs.bp)
        app.register_blueprint(logout.bp)
        app.register_blueprint(me.bp)
        app.register_blueprint(payment_config_bp)  # 注册支付配置蓝图
        app.register_blueprint(roles.bp)
        app.register_blueprint(permissions.bp)
        app.register_blueprint(system.bp)
        app.register_blueprint(learning.bp)
        app.register_blueprint(test.bp)
        app.register_blueprint(integration_docs.bp)
        app.register_blueprint(tenant_strategy.bp)
        
        print("✅ Admin API blueprints registered")
    except Exception as e:
        print(f"❌ Blueprint registration failed: {str(e)}")