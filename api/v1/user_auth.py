"""
用户认证API
处理用户登录、token刷新等
"""
from flask import Blueprint, request, jsonify, g
from datetime import datetime, timedelta
import secrets

from middleware.auth import require_auth  # 修改导入
from services.user_auth_service import UserAuthService
from models import User, UserToken, Conversation
from extensions import db

# 创建蓝图，使用唯一名称
bp = Blueprint("user_auth_v1", __name__, url_prefix="/api/v1/auth/user")
auth_service = UserAuthService()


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
# 1. 用户登录/初始化（首次访问）
# ==========================================
@bp.route("/login", methods=["POST"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
def login():
    """
    用户登录/初始化
    - 需要租户认证（Bearer Token）
    - 首次访问自动创建用户
    - 返回用户API Key和对话Token
    """
    try:
        data = request.json or {}
        tenant = g.tenant  # 从 g 对象获取租户信息
        
        openid = data.get("openid")
        user_info = data.get("user_info", {})
        
        if not openid:
            return error("openid is required", 400)
        
        # 1. 获取或创建用户
        user = auth_service.get_or_create_user(
            tenant_id=tenant.id,
            openid=openid,
            user_info=user_info
        )
        
        # 2. 生成新的API Key（24小时有效期）
        api_key = user.generate_api_key()
        
        # 3. 创建新会话
        conversation = Conversation(
            tenant_id=tenant.id,
            user_id=user.user_id,
            status='active',
            user_info=user_info,
            last_user_activity=datetime.utcnow()
        )
        db.session.add(conversation)
        db.session.flush()
        
        # 4. 生成对话Token（1小时有效期）
        user_token = UserToken(
            user_id=user.id,
            conversation_id=conversation.id
        )
        db.session.add(user_token)
        
        # 5. 更新用户统计
        user.total_conversations += 1
        user.last_seen = datetime.utcnow()
        
        db.session.commit()
        
        # 6. 获取欢迎语（从chat_admin_service）
        from services.chat_admin_service import ChatAdminService
        chat_service = ChatAdminService()
        welcomes = chat_service.get_user_welcome_messages(tenant.id)
        
        return success({
            "user": {
                "id": user.id,
                "user_id": user.user_id,
                "nickname": user.nickname,
                "avatar": user.avatar
            },
            "api_key": api_key,
            "api_key_expires_at": user.api_key_expires_at.isoformat() if user.api_key_expires_at else None,
            "conversation": {
                "id": conversation.id,
                "token": user_token.token,
                "expires_at": user_token.expires_at.isoformat() if user_token.expires_at else None
            },
            "welcomes": welcomes
        })
        
    except Exception as e:
        db.session.rollback()
        print(f"Login error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 2. 刷新对话Token
# ==========================================
@bp.route("/refresh-token", methods=["POST"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
def refresh_token():
    """
    刷新对话Token
    - 需要租户认证（Bearer Token）
    - 需要提供旧的API Key和会话ID
    """
    try:
        data = request.json or {}
        tenant = g.tenant  # 从 g 对象获取租户信息
        
        api_key = data.get("api_key")
        conversation_id = data.get("conversation_id")
        
        if not api_key or not conversation_id:
            return error("api_key and conversation_id are required", 400)
        
        # 验证API Key
        user = User.query.filter_by(
            tenant_id=tenant.id,
            api_key=api_key
        ).first()
        
        if not user:
            return error("Invalid API key", 401)
            
        if not user.verify_api_key(api_key):
            return error("API key expired", 401)
        
        # 验证会话属于该用户
        conversation = Conversation.query.filter_by(
            id=conversation_id,
            user_id=user.user_id
        ).first()
        
        if not conversation:
            return error("Conversation not found", 404)
        
        # 使旧的token失效
        old_tokens = UserToken.query.filter_by(
            user_id=user.id,
            conversation_id=conversation_id
        ).all()
        for token in old_tokens:
            token.expires_at = datetime.utcnow()  # 立即过期
        
        # 生成新token
        new_token = UserToken(
            user_id=user.id,
            conversation_id=conversation_id
        )
        db.session.add(new_token)
        db.session.commit()
        
        return success({
            "token": new_token.token,
            "expires_at": new_token.expires_at.isoformat() if new_token.expires_at else None,
            "api_key_expires_at": user.api_key_expires_at.isoformat() if user.api_key_expires_at else None
        })
        
    except Exception as e:
        db.session.rollback()
        print(f"Refresh token error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 3. 刷新API Key（24小时续期）
# ==========================================
@bp.route("/refresh-api-key", methods=["POST"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
def refresh_api_key():
    """
    刷新API Key
    - 需要租户认证（Bearer Token）
    - 需要提供旧的API Key
    """
    try:
        data = request.json or {}
        tenant = g.tenant  # 从 g 对象获取租户信息
        
        old_api_key = data.get("api_key")
        
        if not old_api_key:
            return error("api_key is required", 400)
        
        # 验证旧API Key
        user = User.query.filter_by(
            tenant_id=tenant.id,
            api_key=old_api_key
        ).first()
        
        if not user:
            return error("Invalid API key", 401)
        
        # 延长API Key有效期
        user.extend_api_key()
        db.session.commit()
        
        return success({
            "api_key": user.api_key,
            "api_key_expires_at": user.api_key_expires_at.isoformat() if user.api_key_expires_at else None
        })
        
    except Exception as e:
        print(f"Refresh API key error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 4. 验证Token状态
# ==========================================
@bp.route("/verify", methods=["GET"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
def verify_token():
    """
    验证Token状态
    - 需要租户认证（Bearer Token）
    - 需要提供token参数
    """
    try:
        tenant = g.tenant  # 从 g 对象获取租户信息
        token = request.args.get("token")
        
        if not token:
            return error("token is required", 400)
        
        # 查找token
        user_token = UserToken.query.filter_by(token=token).first()
        
        if not user_token:
            return error("Invalid token", 401)
        
        # 检查token是否有效
        if not user_token.is_valid():
            return error("Token expired", 401)
        
        user = user_token.user
        
        # 检查用户状态
        if user.status != 'active':
            return error("User is blocked", 403)
        
        return success({
            "valid": True,
            "user": {
                "id": user.id,
                "user_id": user.user_id,
                "nickname": user.nickname
            },
            "conversation_id": user_token.conversation_id,
            "token_expires_at": user_token.expires_at.isoformat() if user_token.expires_at else None,
            "api_key_expires_at": user.api_key_expires_at.isoformat() if user.api_key_expires_at else None
        })
        
    except Exception as e:
        print(f"Verify token error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 5. 用户登出
# ==========================================
@bp.route("/logout", methods=["POST"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
def logout():
    """
    用户登出
    - 需要租户认证（Bearer Token）
    - 使当前对话token失效
    """
    try:
        data = request.json or {}
        tenant = g.tenant  # 从 g 对象获取租户信息
        
        token = data.get("token")
        
        if not token:
            return error("token is required", 400)
        
        user_token = UserToken.query.filter_by(token=token).first()
        
        if not user_token:
            return error("Invalid token", 401)
        
        # 使token立即过期
        user_token.expires_at = datetime.utcnow()
        db.session.commit()
        
        return success({"logout": True})
        
    except Exception as e:
        print(f"Logout error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 6. 获取用户信息
# ==========================================
@bp.route("/info", methods=["GET"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
def get_user_info():
    """
    获取用户信息
    - 需要租户认证（Bearer Token）
    - 需要提供用户ID或API Key
    """
    try:
        tenant = g.tenant  # 从 g 对象获取租户信息
        
        user_id = request.args.get("user_id")
        api_key = request.args.get("api_key")
        
        if not user_id and not api_key:
            return error("user_id or api_key is required", 400)
        
        query = User.query.filter_by(tenant_id=tenant.id)
        
        if user_id:
            query = query.filter_by(user_id=user_id)
        elif api_key:
            query = query.filter_by(api_key=api_key)
        
        user = query.first()
        
        if not user:
            return error("User not found", 404)
        
        return success({
            "id": user.id,
            "user_id": user.user_id,
            "original_user_id": user.original_user_id,
            "nickname": user.nickname,
            "avatar": user.avatar,
            "email": user.email,
            "phone": user.phone,
            "user_level": user.user_level,
            "status": user.status,
            "total_conversations": user.total_conversations,
            "total_messages": user.total_messages,
            "first_seen": user.first_seen.isoformat() if user.first_seen else None,
            "last_seen": user.last_seen.isoformat() if user.last_seen else None,
            "api_key_expires_at": user.api_key_expires_at.isoformat() if user.api_key_expires_at else None
        })
        
    except Exception as e:
        print(f"Get user info error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 7. 生成用户聊天链接（新增接口）
# ==========================================
@bp.route("/generate-link", methods=["POST"])
@require_auth  # 需要租户认证
def generate_chat_link():
    """
    租户调用：生成用户聊天链接
    - 需要租户认证（Bearer Token）
    - 返回带token的聊天链接
    """
    try:
        tenant = g.tenant  # 从认证获取租户信息
        data = request.json or {}
        
        # 验证必填字段
        user_id = data.get("user_id")
        if not user_id:
            return error("user_id is required", 400)
        
        user_info = data.get("user_info", {})
        expires_in = data.get("expires_in", 3600)  # 默认1小时
        redirect_url = data.get("redirect_url")  # 可选，聊天结束后跳转地址
        
        # 检查租户配额
        today = datetime.utcnow().date()
        today_conversations = Conversation.query.filter(
            Conversation.tenant_id == tenant.id,
            Conversation.created_at >= today
        ).count()
        
        if tenant.daily_quota and today_conversations >= tenant.daily_quota:
            return error("daily quota exceeded", 429)
        
        # 获取或创建用户
        user = auth_service.get_or_create_user(
            tenant_id=tenant.id,
            openid=user_id,
            user_info=user_info
        )
        
        # 检查用户状态
        if user.status != 'active':
            return error("user is blocked", 403)
        
        # 创建新会话
        conversation = Conversation(
            tenant_id=tenant.id,
            user_id=user.user_id,
            status='active',
            user_info=user_info,
            last_user_activity=datetime.utcnow()
        )
        db.session.add(conversation)
        db.session.flush()
        
        # 生成对话Token
        user_token = UserToken(
            user_id=user.id,
            conversation_id=conversation.id
        )
        db.session.add(user_token)
        
        # 更新用户统计
        user.total_conversations += 1
        user.last_seen = datetime.utcnow()
        
        db.session.commit()
        
        # 生成带token的链接
        frontend_url = request.host_url.rstrip('/')
        chat_url = f"{frontend_url}/chat?token={user_token.token}"
        
        # 如果有redirect_url，可以添加到参数中（前端处理跳转）
        if redirect_url:
            chat_url += f"&redirect={redirect_url}"
        
        return success({
            "chat_url": chat_url,
            "token": user_token.token,
            "expires_at": user_token.expires_at.isoformat(),
            "expires_in": expires_in,
            "conversation_id": conversation.id,
            "user_id": user.user_id,
            "user_info": {
                "nickname": user.nickname,
                "avatar": user.avatar
            }
        })
        
    except Exception as e:
        db.session.rollback()
        print(f"Generate link error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 8. 批量生成用户聊天链接（可选，用于批量操作）
# ==========================================
@bp.route("/batch-generate-links", methods=["POST"])
@require_auth
def batch_generate_chat_links():
    """
    批量生成用户聊天链接
    - 需要租户认证（Bearer Token）
    - 一次最多生成50个链接
    """
    try:
        tenant = g.tenant
        data = request.json or {}
        
        users = data.get("users", [])
        if not users:
            return error("users list is required", 400)
        
        if len(users) > 50:
            return error("too many users, max 50", 400)
        
        # 检查租户配额
        today = datetime.utcnow().date()
        today_conversations = Conversation.query.filter(
            Conversation.tenant_id == tenant.id,
            Conversation.created_at >= today
        ).count()
        
        if tenant.daily_quota and (today_conversations + len(users)) > tenant.daily_quota:
            return error("daily quota would be exceeded", 429)
        
        results = []
        expires_in = data.get("expires_in", 3600)
        
        for user_item in users:
            user_id = user_item.get("user_id")
            user_info = user_item.get("user_info", {})
            
            if not user_id:
                continue
            
            # 获取或创建用户
            user = auth_service.get_or_create_user(
                tenant_id=tenant.id,
                openid=user_id,
                user_info=user_info
            )
            
            # 创建会话
            conversation = Conversation(
                tenant_id=tenant.id,
                user_id=user.user_id,
                status='active',
                user_info=user_info,
                last_user_activity=datetime.utcnow()
            )
            db.session.add(conversation)
            db.session.flush()
            
            # 生成Token
            user_token = UserToken(
                user_id=user.id,
                conversation_id=conversation.id
            )
            db.session.add(user_token)
            
            user.total_conversations += 1
            user.last_seen = datetime.utcnow()
            
            frontend_url = request.host_url.rstrip('/')
            chat_url = f"{frontend_url}/chat?token={user_token.token}"
            
            results.append({
                "user_id": user.user_id,
                "chat_url": chat_url,
                "token": user_token.token,
                "expires_at": user_token.expires_at.isoformat(),
                "conversation_id": conversation.id,
                "nickname": user.nickname
            })
        
        db.session.commit()
        
        return success({
            "total": len(results),
            "items": results
        })
        
    except Exception as e:
        db.session.rollback()
        print(f"Batch generate error: {str(e)}")
        return error(str(e), 500)