import os
import logging
import traceback

from flask import Flask, jsonify
from sqlalchemy.orm import configure_mappers

from config import Config
from config.development import DevelopmentConfig
from config.testing import TestingConfig
from config.production import ProductionConfig
from extensions import db, cache, init_celery, init_redis, redis_client
from flask_migrate import Migrate

from middleware.request_id import init_request_id
from middleware.logging import init_logging
from middleware.cors import init_cors
from core.metrics import init_metrics

# WebSocket 导入
from websocket import init_socketio, socketio


# 创建Migrate实例
migrate = Migrate()


class V1ApiAliasMiddleware:
    """将旧版 /v1/* 路径透明映射到 /api/v1/*，保留 /v1/auth/* 原有行为。"""

    def __init__(self, app):
        self.app = app

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path.startswith("/v1/") and not path.startswith("/v1/auth/"):
            environ["PATH_INFO"] = "/api" + path
        return self.app(environ, start_response)


def _is_enabled(value):
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _apply_legacy_schema_patches(app):
    """Apply legacy startup schema patches only when explicitly enabled."""
    if not _is_enabled(os.getenv("ENABLE_STARTUP_SCHEMA_PATCHES", "false")):
        app.logger.info("Startup schema patches disabled")
        return

    # 自动补全新增列（兼容已有 SQLite dev.db，不影响生产 PostgreSQL）
    try:
        with db.engine.connect() as conn:
            conn.execute(db.text(
                "ALTER TABLE welcome_messages ADD COLUMN message_type VARCHAR(20) DEFAULT 'text'"
            ))
            conn.commit()
    except Exception:
        pass  # 列已存在时忽略

    # 兼容历史库：将 agents.avatar 从 varchar(255) 升级为 TEXT
    try:
        with db.engine.connect() as conn:
            conn.execute(db.text(
                "ALTER TABLE agents ALTER COLUMN avatar TYPE TEXT"
            ))
            conn.commit()
    except Exception:
        pass  # 非 PostgreSQL 或列已是 TEXT 时忽略

    # 兼容历史库：给 user_tokens 增加 welcomed_at（欢迎语去重标记）
    try:
        with db.engine.connect() as conn:
            conn.execute(db.text(
                "ALTER TABLE user_tokens ADD COLUMN welcomed_at TIMESTAMP"
            ))
            conn.commit()
    except Exception:
        pass  # 列已存在时忽略


def create_app(config_name=None):
    """
    Flask应用工厂
    """
    app = Flask(__name__)
    app.wsgi_app = V1ApiAliasMiddleware(app.wsgi_app)

    # 加载配置
    config_map = {
        "development": DevelopmentConfig,
        "testing": TestingConfig,
        "production": ProductionConfig,
    }
    if config_name:
        app.config.from_object(config_map.get(config_name, Config))
    else:
        app.config.from_object(Config)

    # ── 安全基线校验（生产环境强制） ──────────────────────
    if not app.config.get("TESTING") and not app.config.get("DEBUG"):
        _secret = app.config.get("SECRET_KEY", "")
        _insecure_defaults = {"change-this-secret-key", "dev-secret-key", "secret", ""}
        if not _secret or _secret in _insecure_defaults:
            raise RuntimeError(
                "SECRET_KEY 未设置或使用了不安全的默认值。"
                "请在环境变量中设置强随机密钥（建议 32+ 字节）。"
            )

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

        _apply_legacy_schema_patches(app)

        # 仅在调试模式下输出模型关系检查信息
        if app.config.get("DEBUG", False):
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

    if app.config.get("DEBUG", False):
        register_debug_routes(app)

    # ==============================
    # 打印所有路由（仅调试模式）
    # ==============================
    if app.config.get("DEBUG", False):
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
    # 初始化 WebSocket
    # ==============================
    init_socketio(app)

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
        # v1 API - 使用主蓝图
        # ====================
        from api.v1 import api_v1
        
        # 注册 v1 主蓝图
        app.register_blueprint(api_v1)
        
        if app.config.get("DEBUG", False):
            print("✅ v1 API blueprints registered (via api_v1)")

        # ====================
        # admin API
        # ====================
        from api.admin import (
            users, tenants, agents, knowledge, stats as admin_stats,
            conversations, admins, billing, ai_config, logs,
            logout, me, system, learning, test, payment_config, integration_docs, tenant_strategy
        )
        
        # ====================
        # 角色权限 API
        # ====================
        from api.admin import roles, permissions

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
        app.register_blueprint(learning.bp)
        app.register_blueprint(test.bp)
        app.register_blueprint(payment_config.bp)
        app.register_blueprint(integration_docs.bp)
        app.register_blueprint(tenant_strategy.bp)
        
        # 注册角色权限蓝图
        app.register_blueprint(roles.bp)
        app.register_blueprint(permissions.bp)

        if app.config.get("DEBUG", False):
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
            print("   ├─ payment      -> /api/admin/payment/config/*")
            print("   ├─ integration_docs -> /api/admin/integration-docs/*")
            print("   ├─ roles        -> /api/admin/roles/*")
            print("   └─ permissions  -> /api/admin/permissions/*")

    except ImportError as e:
        app.logger.exception("Blueprint import failed")
        raise RuntimeError("Blueprint import failed") from e
    except Exception as e:
        app.logger.exception("Blueprint registration failed")
        raise RuntimeError("Blueprint registration failed") from e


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

    @app.route("/health/ready", methods=["GET"])
    def readiness():
        db_ok = True
        redis_ok = False

        try:
            db.session.execute(db.text("SELECT 1"))
        except Exception:
            db_ok = False

        try:
            if redis_client:
                redis_client.ping()
                redis_ok = True
        except Exception:
            redis_ok = False

        status = "ready" if db_ok else "not_ready"
        http_code = 200 if db_ok else 503

        return jsonify({
            "status": status,
            "dependencies": {
                "db": db_ok,
                "redis": redis_ok
            }
        }), http_code


# ==============================
# 本地启动
# ==============================

if __name__ == "__main__":
    app = create_app()
    
    # 使用 socketio 运行以支持 WebSocket
    socketio.run(
        app,
        host="0.0.0.0",
        port=int(os.getenv("PORT", 5001)),
        debug=app.config.get("DEBUG", False),
        allow_unsafe_werkzeug=True
    )