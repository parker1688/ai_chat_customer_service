from flask import request, jsonify, g, current_app
from werkzeug.security import check_password_hash
import jwt
import datetime

from models.admin import Admin
from services.log_service import LogService
from middleware.auth import require_admin
from extensions import db, redis_client
from config import Config


def _get_brute_force_config():
    """从 SystemConfig 读取登录保护配置（带默认值）。"""
    try:
        from services.system_service import SystemService
        cfg = SystemService.get_config_dict()
        max_attempts = int(cfg.get("login_max_attempts", 5))
        lockout_minutes = int(cfg.get("login_lockout_minutes", 30))
    except Exception:
        max_attempts, lockout_minutes = 5, 30
    return max_attempts, lockout_minutes


def _brute_force_key(username: str) -> str:
    return f"admin_login_fail:{username}"


def _check_brute_force(username: str):
    """返回 (is_locked, retry_after_seconds)。"""
    if not redis_client:
        return False, 0
    max_attempts, lockout_minutes = _get_brute_force_config()
    key = _brute_force_key(username)
    count = redis_client.get(key)
    count = int(count) if count else 0
    if count >= max_attempts:
        ttl = redis_client.ttl(key)
        return True, max(ttl, 0)
    return False, 0


def _record_login_fail(username: str):
    """记录一次失败，超限时设置锁定 TTL。"""
    if not redis_client:
        return
    _, lockout_minutes = _get_brute_force_config()
    key = _brute_force_key(username)
    count = redis_client.incr(key)
    if count == 1:
        # 首次失败，设置锁定窗口 TTL
        redis_client.expire(key, lockout_minutes * 60)


def _clear_login_fail(username: str):
    """登录成功后清除计数器。"""
    if redis_client:
        redis_client.delete(_brute_force_key(username))


def register_users_auth_routes(bp):
    @bp.route("/login", methods=["POST"])
    def login():
        """管理员登录接口"""
        data = request.get_json() or {}

        username = data.get("username")
        password = data.get("password")

        def _safe_log_login(**kwargs):
            try:
                LogService.log_login(**kwargs)
            except Exception as e:
                current_app.logger.error(f"记录登录日志失败: {str(e)}")

        def _safe_log_operation(**kwargs):
            try:
                LogService.log_operation(**kwargs)
            except Exception as e:
                current_app.logger.error(f"记录操作日志失败: {str(e)}")

        if not username or not password:
            _safe_log_login(
                username=username or "unknown",
                user_type="admin",
                user_id=0,
                status="failed",
                fail_reason="缺少用户名或密码",
            )
            return jsonify({"code": 400, "message": "参数错误"}), 400

        # ── 暴力破解防护 ──────────────────────────────────
        is_locked, retry_after = _check_brute_force(username)
        if is_locked:
            _safe_log_login(
                username=username,
                user_type="admin",
                user_id=0,
                status="failed",
                fail_reason=f"账号已被锁定，{retry_after}秒后重试",
            )
            return jsonify({
                "code": 429,
                "message": f"登录失败次数过多，账号已被锁定，请 {retry_after} 秒后重试",
                "retry_after": retry_after,
            }), 429

        admin = Admin.query.filter_by(username=username).first()

        ip = LogService.get_client_ip()
        ua = request.headers.get("User-Agent", "")

        if not admin:
            _record_login_fail(username)
            _safe_log_login(
                username=username,
                user_type="admin",
                user_id=0,
                status="failed",
                fail_reason="账号或密码错误",
            )
            return jsonify({"code": 401, "message": "账号或密码错误"}), 401

        if not check_password_hash(admin.password_hash, password):
            _record_login_fail(username)
            _safe_log_login(
                username=username,
                user_type="admin",
                user_id=admin.id,
                status="failed",
                fail_reason="账号或密码错误",
            )
            return jsonify({"code": 401, "message": "账号或密码错误"}), 401

        if admin.status != 1:
            _safe_log_login(
                username=username,
                user_type="admin",
                user_id=admin.id,
                status="failed",
                fail_reason="账号已被禁用",
            )
            return jsonify({"code": 403, "message": "账号已禁用"}), 403

        # 登录成功：清除失败计数器
        _clear_login_fail(username)

        admin.last_login = datetime.datetime.now()
        admin.last_login_ip = ip
        db.session.commit()

        payload = {
            "admin_id": admin.id,
            "username": admin.username,
            "role": admin.role,
            "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=12),
        }

        token = jwt.encode(payload, Config.JWT_SECRET_KEY, algorithm="HS256")

        _safe_log_login(
            username=username,
            user_type="admin",
            user_id=admin.id,
            status="success",
            ip_address=ip,
            user_agent=ua,
            session_id=request.headers.get("X-Session-ID"),
        )

        _safe_log_operation(
            operator=username,
            operator_type="admin",
            operator_id=admin.id,
            module="auth",
            action="login",
            description=f"管理员 {username} 登录系统",
            ip_address=ip,
            user_agent=ua,
            request_method="POST",
            request_path="/api/admin/users/login",
            request_id=getattr(g, "request_id", None),
        )

        return jsonify(
            {
                "code": 0,
                "message": "success",
                "data": {
                    "token": token,
                    "admin": {
                        "id": admin.id,
                        "username": admin.username,
                        "role": admin.role,
                    },
                },
            }
        )

    @bp.route("/logout", methods=["POST"])
    @require_admin
    def logout():
        """管理员登出接口"""
        try:
            LogService.log_logout(
                username=g.get("admin_username") or g.get("username") or "system",
                user_type="admin",
                user_id=g.get("admin_id", 0),
            )

            LogService.log_operation(
                operator=g.get("admin_username") or g.get("username") or "system",
                operator_type="admin",
                operator_id=g.get("admin_id", 0),
                module="auth",
                action="logout",
                description="管理员登出系统",
                request_method="POST",
                request_path="/api/admin/users/logout",
                request_id=getattr(g, "request_id", None),
            )

            return jsonify({"code": 0, "message": "登出成功", "data": {}})

        except Exception as e:
            current_app.logger.error(f"登出失败: {str(e)}")
            return jsonify({"code": 500, "message": "登出失败"}), 500

    @bp.route("/refresh-token", methods=["POST"])
    @require_admin
    def refresh_token():
        """
        管理员 Token 续期接口
        - 旧 token 仍有效时调用，返回新 token（新过期时间从现在起重新计算）
        - 旧 token 自动加入黑名单（防双 token 并用）
        """
        try:
            from core.auth import generate_admin_token, get_token_from_header
            from extensions import redis_client as _rc
            from core.auth import _admin_expire

            old_token = get_token_from_header()

            new_token = generate_admin_token(
                admin_id=g.get("admin_id"),
                role=g.get("admin_role") or g.get("role", "admin"),
            )

            # 旧 token 拉黑，TTL = admin expire 时长
            if old_token and _rc:
                try:
                    _rc.setex(f"token_blacklist:{old_token}", _admin_expire(), "1")
                except Exception:
                    pass

            return jsonify({
                "code": 0,
                "message": "success",
                "data": {"token": new_token},
            })

        except Exception as e:
            current_app.logger.error(f"Token 续期失败: {str(e)}")
            return jsonify({"code": 500, "message": "Token 续期失败"}), 500

