"""
租户API - 处理租户登录、认证和会话管理
合并了原有的 tenant.py 和 tenant_auth.py
"""
from flask import Blueprint, request, jsonify, g
from datetime import datetime, timedelta
import jwt

from middleware.auth import require_auth as require_tenant_auth
from services.chat_admin_service import ChatAdminService
from services.tenant_service import TenantService
from extensions import db
from models import Conversation, Message
from config import Config  # 导入 Config
from utils.user_id import get_original_user_id, parse_user_id

# 创建蓝图
bp = Blueprint("tenant", __name__, url_prefix="/api/v1/tenant")
chat_admin_service = ChatAdminService()
tenant_service = TenantService()


def success(data=None):
    return jsonify({
        "code": 0,
        "message": "success",
        "data": data or {}
    })


def error(message, code=400):
    return jsonify({
        "code": code,
        "message": message
    }), code


# ==========================================
# 认证相关接口 - /api/v1/tenant/auth/*
# ==========================================

@bp.route("/auth/login", methods=["POST"])
def login():
    """
    租户登录接口
    - 不需要token验证
    - 验证用户名密码
    - 返回正确的租户token
    """
    try:
        data = request.json or {}
        username = data.get("username")
        password = data.get("password")

        if not username or not password:
            return error("username and password required", 400)

        # 验证租户
        tenant = tenant_service.login(username, password)
        
        if not tenant:
            return error("invalid credentials", 401)

        # 检查租户状态
        if tenant.status != 1:
            return error("tenant is not active", 403)

        # 生成正确的租户token - 使用 JWT_SECRET_KEY
        token = jwt.encode({
            'tenant_id': tenant.id,
            'username': tenant.username,
            'merchant_no': tenant.merchant_no,
            'type': 'tenant',
            'exp': datetime.utcnow() + timedelta(hours=24)
        }, Config.JWT_SECRET_KEY, algorithm='HS256')  # ✅ 改为 JWT_SECRET_KEY

        # 更新最后登录时间
        tenant.last_login = datetime.utcnow()
        db.session.commit()

        return success({
            "token": token,
            "tenant": {
                "id": tenant.id,
                "username": tenant.username,
                "platform_name": tenant.platform_name,
                "platform_code": tenant.platform_code,
                "merchant_no": tenant.merchant_no,
                "api_key": tenant.api_key,
                "api_ip_whitelist": tenant.api_ip_whitelist,
                "role_id": tenant.role_id,
                "plan_type": tenant.plan_type,
                "status": tenant.status,
                "daily_quota": tenant.daily_quota,
                "balance": float(tenant.balance) if tenant.balance else 0,
                "last_login": tenant.last_login.isoformat() if tenant.last_login else None
            }
        })

    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


@bp.route("/auth/verify", methods=["GET"])
def verify_token():
    """
    验证租户Token
    """
    try:
        auth_header = request.headers.get('Authorization')
        
        if not auth_header or not auth_header.startswith('Bearer '):
            return error("Missing or invalid Authorization header", 401)
        
        token = auth_header.split(' ')[1]
        
        try:
            # 使用 JWT_SECRET_KEY 验证
            payload = jwt.decode(token, Config.JWT_SECRET_KEY, algorithms=['HS256'])  # ✅ 改为 JWT_SECRET_KEY
            tenant_id = payload.get('tenant_id')
            
            if not tenant_id or payload.get('type') != 'tenant':
                return error("Invalid token", 401)
            
            # 获取最新租户信息
            tenant = tenant_service.get_tenant(tenant_id)
            
            if not tenant or tenant.status != 1:
                return error("Tenant not found or inactive", 401)
            
            return success({
                "valid": True,
                "tenant": {
                    "id": tenant.id,
                    "merchant_no": tenant.merchant_no,
                    "platform_name": tenant.platform_name,
                    "username": tenant.username
                },
                "exp": payload.get('exp')
            })
            
        except jwt.ExpiredSignatureError:
            return error("Token expired", 401)
        except jwt.InvalidTokenError:
            return error("Invalid token", 401)
            
    except Exception as e:
        return error(str(e), 500)


@bp.route("/auth/refresh", methods=["POST"])
def refresh_token():
    """
    刷新租户Token
    使用旧的Token换取新的Token
    """
    try:
        auth_header = request.headers.get('Authorization')
        
        if not auth_header or not auth_header.startswith('Bearer '):
            return error("Missing or invalid Authorization header", 401)
        
        old_token = auth_header.split(' ')[1]
        
        try:
            # 验证旧Token（即使过期也尝试解码）- 使用 JWT_SECRET_KEY
            payload = jwt.decode(old_token, Config.JWT_SECRET_KEY, algorithms=['HS256'], options={"verify_exp": False})  # ✅ 改为 JWT_SECRET_KEY
            tenant_id = payload.get('tenant_id')
            
            if not tenant_id or payload.get('type') != 'tenant':
                return error("Invalid token", 401)
            
            # 获取租户信息
            tenant = tenant_service.get_tenant(tenant_id)
            
            if not tenant or tenant.status != 1:
                return error("Tenant not found or inactive", 401)
            
            # 生成新Token - 使用 JWT_SECRET_KEY
            new_token = jwt.encode({
                'tenant_id': tenant.id,
                'merchant_no': tenant.merchant_no,
                'username': tenant.username,
                'type': 'tenant',
                'exp': datetime.utcnow() + timedelta(hours=24)
            }, Config.JWT_SECRET_KEY, algorithm='HS256')  # ✅ 改为 JWT_SECRET_KEY
            
            return success({
                "token": new_token,
                "expires_in": 24 * 60 * 60
            })
            
        except jwt.InvalidTokenError:
            return error("Invalid token", 401)
            
    except Exception as e:
        return error(str(e), 500)


@bp.route("/auth/change-password", methods=["POST"])
@require_tenant_auth
def change_password():
    """
    修改租户密码
    需要提供旧密码和新密码
    """
    try:
        tenant_id = g.tenant_id
        data = request.json or {}
        
        old_password = data.get("old_password")
        new_password = data.get("new_password")
        
        if not old_password or not new_password:
            return error("old_password and new_password are required", 400)
        
        # 验证旧密码
        from models import Tenant
        tenant = Tenant.query.get(tenant_id)
        
        if not tenant:
            return error("Tenant not found", 404)
        
        if not tenant.check_password(old_password):
            return error("Old password is incorrect", 401)
        
        # 更新密码
        success = tenant_service.update_password(tenant_id, new_password)
        
        if not success:
            return error("Failed to update password", 500)
        
        return success({"message": "Password updated successfully"})
        
    except Exception as e:
        return error(str(e), 500)


@bp.route("/auth/reset-api-key", methods=["POST"])
@require_tenant_auth
def reset_api_key():
    """
    重置租户的API Key
    需要提供密码验证
    """
    try:
        tenant_id = g.tenant_id
        data = request.json or {}
        
        password = data.get("password")
        
        if not password:
            return error("password is required", 400)
        
        # 验证密码
        from models import Tenant
        tenant = Tenant.query.get(tenant_id)
        
        if not tenant:
            return error("Tenant not found", 404)
        
        if not tenant.check_password(password):
            return error("Password is incorrect", 401)
        
        # 重置API Key
        new_api_key = tenant_service.reset_api_key(tenant_id)
        
        if not new_api_key:
            return error("Failed to reset API key", 500)
        
        return success({
            "api_key": new_api_key,
            "message": "API key reset successfully"
        })
        
    except Exception as e:
        return error(str(e), 500)


@bp.route("/auth/info", methods=["GET"])
@require_tenant_auth
def get_info():
    """
    获取当前登录租户的信息
    """
    try:
        tenant_id = g.tenant_id
        
        # 获取租户信息
        tenant = tenant_service.get_tenant(tenant_id)
        
        if not tenant:
            return error("Tenant not found", 404)
        
        # 获取今日已用配额
        from extensions import redis_client
        key = f"tenant:quota:{tenant_id}:{datetime.utcnow().date()}"
        used = redis_client.get(key)
        used = int(used) if used else 0
        
        return success({
            "id": tenant.id,
            "merchant_no": tenant.merchant_no,
            "platform_name": tenant.platform_name,
            "platform_code": tenant.platform_code,
            "contact_name": tenant.contact_name,
            "contact_email": tenant.contact_email,
            "contact_phone": tenant.contact_phone,
            "api_key": tenant.api_key,
            "api_ip_whitelist": tenant.api_ip_whitelist,
            "username": tenant.username,
            "role_id": tenant.role_id,
            "plan_type": tenant.plan_type,
            "status": tenant.status,
            "daily_quota": tenant.daily_quota,
            "used_quota": used,
            "balance": float(tenant.balance) if tenant.balance else 0,
            "start_date": str(tenant.start_date) if tenant.start_date else None,
            "end_date": str(tenant.end_date) if tenant.end_date else None,
            "last_login": tenant.last_login.isoformat() if tenant.last_login else None,
            "created_at": tenant.created_at.isoformat() if tenant.created_at else None
        })
        
    except Exception as e:
        return error(str(e), 500)


# ==========================================
# 租户业务管理接口 - /api/v1/tenant/*
# ==========================================

@bp.route("/conversations", methods=["GET"])
@require_tenant_auth
def get_conversations():
    """
    获取当前租户的会话列表
    """
    try:
        tenant_id = g.tenant_id
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        status = request.args.get("status")

        result = chat_admin_service.get_conversations(
            tenant_id=tenant_id,
            status=status,
            page=page,
            per_page=per_page
        )

        return success(result)

    except Exception as e:
        return error(str(e), 500)


@bp.route("/conversations/<int:conversation_id>", methods=["GET"])
@require_tenant_auth
def get_conversation(conversation_id):
    """
    获取会话详情
    """
    try:
        tenant_id = g.tenant_id
        conversation = Conversation.query.get(conversation_id)

        if not conversation or conversation.tenant_id != tenant_id:
            return error("conversation not found", 404)

        return success(conversation.to_detail_dict())

    except Exception as e:
        return error(str(e), 500)


@bp.route("/conversations/<int:conversation_id>/messages", methods=["GET"])
@require_tenant_auth
def get_messages(conversation_id):
    """
    获取会话消息
    """
    try:
        tenant_id = g.tenant_id
        conversation = Conversation.query.get(conversation_id)

        if not conversation or conversation.tenant_id != tenant_id:
            return error("conversation not found", 404)

        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 50))

        result = chat_admin_service.get_conversation_messages(
            conversation_id=conversation_id,
            page=page,
            per_page=per_page
        )

        return success(result)

    except Exception as e:
        return error(str(e), 500)


@bp.route("/conversations/<int:conversation_id>/messages", methods=["POST"])
@require_tenant_auth
def send_message(conversation_id):
    """
    租户客服发送消息
    """
    try:
        tenant_id = g.tenant_id

        conversation = Conversation.query.get(conversation_id)
        if not conversation or conversation.tenant_id != tenant_id:
            return error("conversation not found", 404)

        data = request.json or {}
        content = data.get("content")
        content_type = data.get("content_type", "text")

        if not content:
            return error("content is required", 400)

        message = Message(
            conversation_id=conversation_id,
            direction='agent',
            sender_id='tenant',
            sender_name='客服',
            content=content,
            content_type=content_type,
            status='sent'
        )

        conversation.last_message = content
        conversation.last_message_time = datetime.utcnow()
        conversation.message_count += 1

        db.session.add(message)
        db.session.commit()

        return success(message.to_dict())

    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


@bp.route("/conversations/<int:conversation_id>/status", methods=["PUT"])
@require_tenant_auth
def update_status(conversation_id):
    """
    更新会话状态
    """
    try:
        tenant_id = g.tenant_id
        conversation = Conversation.query.get(conversation_id)

        if not conversation or conversation.tenant_id != tenant_id:
            return error("conversation not found", 404)

        data = request.json or {}
        status = data.get("status")

        if status not in ["active", "resolved", "pending", "closed"]:
            return error("invalid status", 400)

        conversation.status = status
        db.session.commit()

        return success(conversation.to_dict())

    except Exception as e:
        return error(str(e), 500)


@bp.route("/stats", methods=["GET"])
@require_tenant_auth
def get_stats():
    """
    获取租户的会话统计
    """
    try:
        tenant_id = g.tenant_id
        
        # 今日会话
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        today_count = Conversation.query.filter(
            Conversation.tenant_id == tenant_id,
            Conversation.created_at >= today_start
        ).count()

        # 等待人工
        pending_count = Conversation.query.filter_by(
            tenant_id=tenant_id,
            status='pending'
        ).count()

        # AI回复数量（最近7天）
        week_start = datetime.utcnow() - timedelta(days=7)
        ai_count = Message.query.join(Conversation).filter(
            Conversation.tenant_id == tenant_id,
            Message.direction == 'agent',
            Message.sender_id == 'ai',
            Message.created_at >= week_start
        ).count()

        return success({
            "today_conversations": today_count,
            "pending_conversations": pending_count,
            "ai_replies_week": ai_count,
            "total_conversations": Conversation.query.filter_by(tenant_id=tenant_id).count()
        })

    except Exception as e:
        return error(str(e), 500)