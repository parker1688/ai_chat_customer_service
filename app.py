import os
import logging
import traceback

from flask import Flask, jsonify
from sqlalchemy.orm import configure_mappers

from config import Config
from extensions import db, cache, init_celery, init_redis
from flask_migrate import Migrate

from middleware.request_id import init_request_id
from middleware.logging import init_logging
from middleware.cors import init_cors
from core.metrics import init_metrics

# 注释掉 WebSocket 导入
# from websocket import init_socketio, socketio


# 创建Migrate实例
migrate = Migrate()


def create_app():
    """
    Flask应用工厂
    """
    app = Flask(__name__)

    # 加载配置
    app.config.from_object(Config)

    # ==============================
    # 初始化扩展
    # ==============================

    db.init_app(app)
    
    # 在应用上下文中导入模型，确保所有关系正确建立
    with app.app_context():
        # 导入所有模型
        from models import (
            Tenant, TenantConfig, Role,
            Admin,
            Agent, TenantAgentConfig,
            User,
            Conversation, ApiCall,
            Message, QuickReply, WelcomeMessage,
            KnowledgeBase,
            OperationLog, LoginLog,
            SystemConfig,
            UserToken
        )
        
        # 强制配置所有映射器
        configure_mappers()
        
        # 打印确认信息
        print("✅ 所有模型已加载")
        print(f"   - User.tokens: {hasattr(User, 'tokens')}")
        print(f"   - Conversation.tokens: {hasattr(Conversation, 'tokens')}")
        print(f"   - UserToken.user: {hasattr(UserToken, 'user')}")
        print(f"   - UserToken.conversation: {hasattr(UserToken, 'conversation')}")

    cache.init_app(app)

    # 初始化 Redis - 使用新的初始化函数
    init_redis(app)

    # 初始化 Celery
    celery = init_celery(app)

    # 数据库迁移
    migrate.init_app(app, db)

    # ==============================
    # 初始化核心组件
    # ==============================

    init_metrics(app)

    # ==============================
    # 注册中间件
    # ==============================

    register_middlewares(app)

    # ==============================
    # 注册蓝图
    # ==============================

    register_blueprints(app)

    # ==============================
    # 注册错误处理
    # ==============================

    register_error_handlers(app)

    # ==============================
    # 健康检查
    # ==============================

    register_health_check(app)

    # ==============================
    # 添加调试路由
    # ==============================

    register_debug_routes(app)

    # ==============================
    # 打印所有路由（用于调试）
    # ==============================
    
    print("\n" + "="*80)
    print("📋 已注册的所有路由：")
    print("="*80)
    
    routes = []
    for rule in app.url_map.iter_rules():
        if rule.endpoint != 'static':
            methods = ','.join(sorted(rule.methods - {'HEAD', 'OPTIONS'}))
            routes.append((str(rule), methods))
    
    routes.sort(key=lambda x: x[0])
    
    system_routes = []
    for rule, methods in routes:
        print(f"{rule:<60} -> {methods}")
        if 'system' in rule or 'config' in rule:
            system_routes.append((rule, methods))
    
    print("="*80)
    
    # 专门打印 system 相关路由
    if system_routes:
        print("\n🔍 系统配置相关路由：")
        for rule, methods in system_routes:
            print(f"   {rule:<60} -> {methods}")
    else:
        print("\n❌ 没有找到任何系统配置相关的路由！")
    
    print("="*80 + "\n")

    # ==============================
    # 初始化 WebSocket - 注释掉
    # ==============================
    # init_socketio(app)

    return app


# ==============================
# 中间件
# ==============================

def register_middlewares(app):
    """
    注册请求中间件
    """
    init_request_id(app)
    init_logging(app)
    init_cors(app)


# ==============================
# 调试路由
# ==============================

def register_debug_routes(app):
    @app.route("/debug/routes", methods=["GET"])
    def debug_routes():
        """列出所有已注册的路由（调试用）"""
        import urllib.parse
        output = []
        output.append("=" * 100)
        output.append(f"{'Endpoint':<40} {'URL':<40} {'Methods':<20}")
        output.append("=" * 100)
        
        for rule in app.url_map.iter_rules():
            if not rule.rule.startswith('/static'):
                methods = ','.join(sorted(rule.methods - {'HEAD', 'OPTIONS'}))
                url = urllib.parse.unquote(rule.rule)
                output.append(f"{rule.endpoint:<40} {url:<40} {methods:<20}")
        
        output.append("=" * 100)
        return "<pre>" + "\n".join(output) + "</pre>"
    
    @app.route("/debug/system", methods=["GET"])
    def debug_system():
        """检查系统配置相关的路由"""
        import urllib.parse
        output = []
        output.append("=" * 80)
        output.append("系统配置相关路由：")
        output.append("=" * 80)
        
        for rule in app.url_map.iter_rules():
            if 'system' in rule.rule.lower() or 'config' in rule.rule.lower():
                methods = ','.join(sorted(rule.methods - {'HEAD', 'OPTIONS'}))
                url = urllib.parse.unquote(rule.rule)
                output.append(f"{rule.endpoint:<40} {url:<40} {methods:<20}")
        
        output.append("=" * 80)
        return "<pre>" + "\n".join(output) + "</pre>"


# ==============================
# 蓝图注册
# ==============================

def register_blueprints(app):
    """注册所有API蓝图"""
    try:
        # ====================
        # v1 API
        # ====================
        from api.v1 import chat, auth, stats, tenant, user_chat, user_auth
        from api.v1 import tenant_users, tenant_agents, tenant_stats, tenant_billing

        # 注册 v1 蓝图
        app.register_blueprint(chat.bp, url_prefix="/api/v1")
        app.register_blueprint(auth.bp, url_prefix="/api/v1")
        app.register_blueprint(stats.bp, url_prefix="/api/v1")
        app.register_blueprint(tenant.bp)                    # 租户基础接口
        app.register_blueprint(user_chat.bp)                  # 用户聊天接口
        app.register_blueprint(user_auth.bp)                  # 用户认证接口
        app.register_blueprint(tenant_users.bp)               # 租户用户管理
        app.register_blueprint(tenant_agents.bp)              # 租户客服管理
        app.register_blueprint(tenant_stats.bp)               # 租户统计
        app.register_blueprint(tenant_billing.bp)             # 租户账单

        print("✅ v1 API blueprints registered")

        # ====================
        # admin API
        # ====================
        from api.admin import (
            users, tenants, agents, knowledge, stats as admin_stats,
            conversations, admins, billing, ai_config, logs,
            logout, me, system, learning, test  # 添加 test 蓝图
        )
        
        # ====================
        # 角色权限 API
        # ====================
        from api.admin import roles, permissions  # 新增角色权限蓝图

        app.register_blueprint(users.bp)
        app.register_blueprint(tenants.bp)
        app.register_blueprint(agents.bp)
        app.register_blueprint(knowledge.bp)
        app.register_blueprint(admin_stats.bp)
        app.register_blueprint(conversations.bp)
        app.register_blueprint(admins.bp)
        app.register_blueprint(billing.bp)
        app.register_blueprint(ai_config.bp)
        app.register_blueprint(logs.bp)
        app.register_blueprint(logout.bp)
        app.register_blueprint(me.bp)
        app.register_blueprint(system.bp)
        app.register_blueprint(learning.bp)  # 学习系统蓝图
        app.register_blueprint(test.bp)       # 测试蓝图
        
        # 注册角色权限蓝图
        app.register_blueprint(roles.bp)        # 角色管理
        app.register_blueprint(permissions.bp)  # 权限管理

        print("✅ Admin API blueprints registered")

        # 打印注册成功的蓝图列表
        print("\n📦 已注册的Admin蓝图:")
        print("   ├─ users        -> /api/admin/users/*")
        print("   ├─ tenants      -> /api/admin/tenants/*")
        print("   ├─ agents       -> /api/admin/agents/*")
        print("   ├─ knowledge    -> /api/admin/knowledge/*")
        print("   ├─ stats        -> /api/admin/stats/*")
        print("   ├─ conversations -> /api/admin/conversations/*")
        print("   ├─ admins       -> /api/admin/admins/*")
        print("   ├─ billing      -> /api/admin/billing/*")
        print("   ├─ ai_config    -> /api/admin/ai/*")
        print("   ├─ logs         -> /api/admin/logs/*")
        print("   ├─ logout       -> /api/admin/logout/*")
        print("   ├─ me           -> /api/admin/me/*")
        print("   ├─ system       -> /api/admin/system/*")
        print("   ├─ learning     -> /api/admin/learning/*")
        print("   ├─ test         -> /api/admin/test/*")
        print("   ├─ roles        -> /api/admin/roles/*")      # 新增角色管理
        print("   └─ permissions  -> /api/admin/permissions/*") # 新增权限管理
        
        print("\n📦 已注册的v1 API蓝图:")
        print("   ├─ chat         -> /api/v1/chat/*")
        print("   ├─ auth         -> /api/v1/auth/*")
        print("   ├─ stats        -> /api/v1/stats/*")
        print("   ├─ tenant       -> /api/v1/tenant/*")
        print("   ├─ user_chat    -> /api/v1/chat/*")
        print("   ├─ user_auth    -> /api/v1/auth/user/*")
        print("   ├─ tenant_users -> /api/v1/tenant/users/*")
        print("   ├─ tenant_agents -> /api/v1/tenant/agents/*")
        print("   ├─ tenant_stats -> /api/v1/tenant/stats/*")
        print("   └─ tenant_billing -> /api/v1/tenant/billing/*")

    except ImportError as e:
        print(f"\n❌ Blueprint import failed: {str(e)}")
        traceback.print_exc()
    except Exception as e:
        print(f"\n❌ Blueprint registration failed: {str(e)}")
        traceback.print_exc()


# ==============================
# 错误处理
# ==============================

def register_error_handlers(app):
    @app.errorhandler(400)
    def bad_request(e):
        return jsonify({
            "code": 400,
            "message": "Bad Request"
        }), 400

    @app.errorhandler(401)
    def unauthorized(e):
        return jsonify({
            "code": 401,
            "message": "Unauthorized"
        }), 401

    @app.errorhandler(403)
    def forbidden(e):
        return jsonify({
            "code": 403,
            "message": "Forbidden"
        }), 403

    @app.errorhandler(404)
    def not_found(e):
        return jsonify({
            "code": 404,
            "message": "Not Found"
        }), 404

    @app.errorhandler(500)
    def internal_error(e):
        return jsonify({
            "code": 500,
            "message": "Internal Server Error"
        }), 500


# ==============================
# 健康检查
# ==============================

def register_health_check(app):
    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({
            "status": "ok",
            "service": "ai-chat-customer-service",
            "version": "1.0.0"
        })


# ==============================
# 本地启动
# ==============================

if __name__ == "__main__":
    app = create_app()
    
    # 使用普通 Flask 运行，不用 socketio
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", 5000)),
        debug=app.config.get("DEBUG", False)
    )
    
    # 注释掉原来的 socketio.run
    # socketio.run(
    #     app,
    #     host="0.0.0.0",
    #     port=int(os.getenv("PORT", 5000)),
    #     debug=app.config.get("DEBUG", False),
    #     allow_unsafe_werkzeug=True
    # )