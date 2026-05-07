"""
用户认证API
处理用户登录、token刷新等
"""
from flask import Blueprint, request, jsonify, g
from datetime import datetime, timedelta
import secrets
import urllib.parse

from middleware.auth import require_auth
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
@require_auth
def login():
    """
    用户登录/初始化
    - 需要租户认证（Bearer Token）
    - 首次访问自动创建用户
    - 返回用户信息和会话Token（不返回API Key）
    """
    try:
        data = request.json or {}
        tenant = g.tenant
        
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
        
        # 2. 创建新会话
        conversation = Conversation(
            tenant_id=tenant.id,
            user_id=user.user_id,
            status='active',
            user_info=user_info,
            last_user_activity=datetime.utcnow()
        )
        db.session.add(conversation)
        db.session.flush()
        
        # 3. 生成对话Token（1小时有效期）
        user_token = UserToken(
            user_id=user.id,
            conversation_id=conversation.id
        )
        db.session.add(user_token)
        
        # 4. 更新用户统计
        user.total_conversations += 1
        user.last_seen = datetime.utcnow()
        
        db.session.commit()
        
        # 5. 获取欢迎语
        from services.chat_admin_service import ChatAdminService
        chat_service = ChatAdminService()
        welcomes = chat_service.get_user_welcome_messages(tenant.id)
        
        # 只返回必要信息，不返回API Key
        return success({
            "user": {
                "id": user.id,
                "user_id": user.user_id,
                "nickname": user.nickname,
                "avatar": user.avatar
            },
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
@require_auth
def refresh_token():
    """
    刷新对话Token
    - 需要租户认证（Bearer Token）
    - 需要提供会话ID
    """
    try:
        data = request.json or {}
        tenant = g.tenant
        
        conversation_id = data.get("conversation_id")
        
        if not conversation_id:
            return error("conversation_id is required", 400)
        
        # 验证会话属于该租户
        conversation = Conversation.query.filter_by(
            id=conversation_id,
            tenant_id=tenant.id
        ).first()
        
        if not conversation:
            return error("Conversation not found", 404)
        
        # 获取用户
        user = User.query.filter_by(
            tenant_id=tenant.id,
            user_id=conversation.user_id
        ).first()
        
        if not user:
            return error("User not found", 404)
        
        # 使旧的token失效
        old_tokens = UserToken.query.filter_by(
            user_id=user.id,
            conversation_id=conversation_id
        ).all()
        for token in old_tokens:
            token.expires_at = datetime.utcnow()
        
        # 生成新token
        new_token = UserToken(
            user_id=user.id,
            conversation_id=conversation_id
        )
        db.session.add(new_token)
        db.session.commit()
        
        return success({
            "token": new_token.token,
            "expires_at": new_token.expires_at.isoformat() if new_token.expires_at else None
        })
        
    except Exception as e:
        db.session.rollback()
        print(f"Refresh token error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 3. 验证Token状态
# ==========================================
@bp.route("/verify", methods=["GET"])
def verify_token():
    """
    验证Token状态
    - 不需要租户认证
    - 只需要提供 conversation token
    """
    try:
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

        # 顺延 5 分钟活跃窗口
        ip = request.remote_addr
        user_token.use(ip)

        # 获取关联会话以取得 tenant_id，并在离线时恢复为 active
        conversation = db.session.get(Conversation, user_token.conversation_id)
        tenant_id = conversation.tenant_id if conversation else None
        if conversation and conversation.status == 'offline':
            conversation.status = 'active'
            db.session.commit()

        # 只返回必要信息，不返回API Key
        return success({
            "valid": True,
            "user": {
                "id": user.id,
                "user_id": user.user_id,
                "nickname": user.nickname
            },
            "conversation_id": user_token.conversation_id,
            "tenant_id": tenant_id,
            "token_expires_at": user_token.expires_at.isoformat() if user_token.expires_at else None
        })
        
    except Exception as e:
        print(f"Verify token error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 4. 用户登出
# ==========================================
@bp.route("/logout", methods=["POST"])
@require_auth
def logout():
    """
    用户登出
    - 需要租户认证（Bearer Token）
    - 使当前对话token失效
    """
    try:
        data = request.json or {}
        tenant = g.tenant
        
        token = data.get("token")
        
        if not token:
            return error("token is required", 400)
        
        user_token = UserToken.query.filter_by(token=token).first()
        
        if not user_token:
            return error("Invalid token", 401)

        if not user_token.user or user_token.user.tenant_id != tenant.id:
            return error("Invalid token", 401)
        
        # 使token立即过期
        user_token.expires_at = datetime.utcnow()
        db.session.commit()
        
        return success({"logout": True})
        
    except Exception as e:
        print(f"Logout error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 5. 获取用户信息
# ==========================================
@bp.route("/info", methods=["GET"])
@require_auth
def get_user_info():
    """
    获取用户信息
    - 需要租户认证（Bearer Token）
    - 需要提供用户ID
    """
    try:
        tenant = g.tenant
        
        user_id = request.args.get("user_id")
        
        if not user_id:
            return error("user_id is required", 400)
        
        user = User.query.filter_by(
            tenant_id=tenant.id,
            user_id=user_id
        ).first()
        
        if not user:
            return error("User not found", 404)
        
        # 只返回用户信息，不返回API Key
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
            "last_seen": user.last_seen.isoformat() if user.last_seen else None
        })
        
    except Exception as e:
        print(f"Get user info error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 6. 生成用户聊天链接（核心接口）
# ==========================================
@bp.route("/generate-link", methods=["POST"])
@require_auth
def generate_chat_link():
    """
    租户调用：生成用户聊天链接
    - 需要租户认证（Bearer Token）
    - 验证租户状态、配额、有效期
    - 返回聊天链接（不返回API Key）
    """
    try:
        tenant = g.tenant
        data = request.json or {}
        
        # ==========================================
        # 租户验证
        # ==========================================
        
        # 1. 验证租户状态
        if tenant.status != 1:
            return error({
                "code": "TENANT_DISABLED",
                "message": "租户已被禁用，请联系管理员"
            }, 403)
        
        # 2. 验证租户是否在有效期内
        from datetime import date
        today = date.today()
        if tenant.start_date and tenant.start_date > today:
            return error({
                "code": "TENANT_NOT_STARTED",
                "message": f"租户服务尚未开始，开始时间: {tenant.start_date}"
            }, 403)
        
        if tenant.end_date and tenant.end_date < today:
            return error({
                "code": "TENANT_EXPIRED",
                "message": f"租户服务已过期，过期时间: {tenant.end_date}"
            }, 403)
        
        # 3. 验证租户配额
        today_dt = datetime.utcnow().date()
        today_conversations = Conversation.query.filter(
            Conversation.tenant_id == tenant.id,
            Conversation.created_at >= today_dt
        ).count()
        
        if tenant.daily_quota and today_conversations >= tenant.daily_quota:
            return error({
                "code": "QUOTA_EXCEEDED",
                "message": f"今日配额已用完，限额: {tenant.daily_quota}"
            }, 429)
        
        # ==========================================
        # 验证通过，生成链接
        # ==========================================
        
        user_id = data.get("user_id")
        if not user_id:
            return error("user_id is required", 400)
        
        user_info = data.get("user_info", {})
        expires_in = data.get("expires_in", 3600)
        
        # 可选参数
        domain = data.get("domain")
        ws_url = data.get("ws_url")
        
        # 如果没有提供 domain，使用请求来源
        if not domain:
            domain = request.headers.get('Origin', request.host_url.rstrip('/'))
        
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
        
        # 记录租户用量
        from services.billing_service import BillingService
        billing_service = BillingService()
        billing_service.update_usage(tenant.id, 'conversation', 1)
        
        db.session.commit()
        
        # 构建聊天链接（只包含必要参数）
        params = {
            'token': user_token.token
        }
        
        # 可选参数（不包含敏感信息）
        if user.user_id:
            params['user_id'] = user.user_id
        if tenant.id:
            params['tenant_id'] = tenant.id
        if ws_url:
            params['ws'] = ws_url
        
        query_string = urllib.parse.urlencode(params)
        chat_url = f"{domain}/chat?{query_string}"
        
        # 返回必要信息，不返回API Key
        return success({
            "chat_url": chat_url,
            "token": user_token.token,
            "expires_at": user_token.expires_at.isoformat() if user_token.expires_at else None,
            "expires_in": expires_in,
            "conversation_id": conversation.id,
            "user_id": user.user_id,
            "tenant_id": tenant.id,
            "tenant_name": tenant.platform_name,
            "user_info": {
                "id": user.id,
                "user_id": user.user_id,
                "nickname": user.nickname,
                "avatar": user.avatar
            }
        })
        
    except Exception as e:
        db.session.rollback()
        print(f"Generate link error: {str(e)}")
        return error(str(e), 500)


# ==========================================
# 7. 批量生成用户聊天链接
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
        
        # 可选参数
        domain = data.get("domain")
        ws_url = data.get("ws_url")
        
        if not domain:
            domain = request.headers.get('Origin', request.host_url.rstrip('/'))
        
        # 检查租户配额
        today = datetime.utcnow().date()
        today_conversations = Conversation.query.filter(
            Conversation.tenant_id == tenant.id,
            Conversation.created_at >= today
        ).count()
        
        if tenant.daily_quota and (today_conversations + len(users)) > tenant.daily_quota:
            return error("daily quota would be exceeded", 429)
        
        results = []
        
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
            
            # 构建聊天链接
            params = {
                'token': user_token.token
            }
            
            if user.user_id:
                params['user_id'] = user.user_id
            if tenant.id:
                params['tenant_id'] = tenant.id
            if ws_url:
                params['ws'] = ws_url
            
            query_string = urllib.parse.urlencode(params)
            chat_url = f"{domain}/chat?{query_string}"
            
            results.append({
                "user_id": user.user_id,
                "chat_url": chat_url,
                "token": user_token.token,
                "expires_at": user_token.expires_at.isoformat() if user_token.expires_at else None,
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


# ==========================================
# 8. 用户主动使 Token 立即失效（离开页面时调用）
# ==========================================
@bp.route("/expire", methods=["POST"])
def expire_token():
    """
    用户离开聊天页面时立即使 token 失效，并将关联会话设为 offline
    - 不需要租户认证，仅凭 token 本身验证
    - 前端通过 navigator.sendBeacon 或 fetch 调用
    """
    try:
        data = request.json or {}
        token = data.get("token")

        if not token:
            return error("token is required", 400)

        user_token = UserToken.query.filter_by(token=token).first()
        if not user_token:
            return success({"expired": True})  # 已不存在，视为已过期

        # 将关联会话标记为离线
        conversation = db.session.get(Conversation, user_token.conversation_id)
        if conversation and conversation.status == 'active':
            conversation.status = 'offline'

        user_token.expire_now()
        return success({"expired": True})

    except Exception as e:
        print(f"Expire token error: {str(e)}")
        return error(str(e), 500)