"""
用户聊天API
重构版本：添加用户认证层，支持API Key和Token
"""
from flask import Blueprint, request, jsonify, g
from datetime import datetime

from middleware.auth import require_auth  # 从 tenant_auth 改为 auth
from middleware.user_auth import verify_conversation_token, verify_user_api, optional_user_auth
from services.chat_admin_service import ChatAdminService
from services.ai_router import chat as ai_chat
from extensions import db
from models import Conversation, Message, UserToken

# 修改蓝图名称，避免冲突
bp = Blueprint("user_chat_v1", __name__, url_prefix="/api/v1/chat")
chat_admin_service = ChatAdminService()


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
# 1. 初始化会话（已迁移到 /auth/user/login）
# 此接口保留向后兼容，但建议使用新的认证接口
# ==========================================
@bp.route("/init", methods=["POST"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
def init_conversation_legacy():
    """
    初始化会话（旧版，建议使用 /auth/user/login）
    - 需要租户认证（Bearer Token）
    - 返回会话信息和临时token
    """
    try:
        data = request.json or {}
        tenant = g.tenant  # 从 g 对象获取租户信息

        user_id = data.get("user_id")
        user_info = data.get("user_info", {})

        if not user_id:
            return error("user_id is required", 400)

        # 调用认证服务获取用户
        from services.user_auth_service import UserAuthService
        auth_service = UserAuthService()
        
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

        # 生成API Key和Token
        api_key = user.generate_api_key()
        
        user_token = UserToken(
            user_id=user.id,
            conversation_id=conversation.id
        )
        db.session.add(user_token)
        
        user.total_conversations += 1
        db.session.commit()

        # 获取欢迎语
        welcomes = chat_admin_service.get_user_welcome_messages(tenant.id)

        return success({
            "conversation_id": conversation.id,
            "session_id": conversation.session_id,
            "user_id": user.user_id,
            "api_key": api_key,
            "token": user_token.token,
            "token_expires_at": user_token.expires_at.isoformat(),
            "welcomes": welcomes
        })

    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


# ==========================================
# 2. 用户发送消息（需要对话Token）
# ==========================================
@bp.route("/send", methods=["POST"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
@verify_conversation_token
def send_message():
    """
    用户发送消息
    - 需要租户认证（Bearer Token）
    - 需要对话Token
    - 自动调用AI回复
    """
    try:
        data = request.json or {}
        tenant = g.tenant
        user = g.user
        conversation_id = g.conversation_id

        content = data.get("content")
        content_type = data.get("content_type", "text")

        if not content:
            return error("content is required", 400)

        # 获取会话
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return error("conversation not found", 404)

        # 验证会话属于该用户
        if conversation.user_id != user.user_id:
            return error("conversation does not belong to user", 403)

        # 保存用户消息
        user_message = Message(
            conversation_id=conversation_id,
            direction='user',
            sender_id=user.user_id,
            sender_name=user.nickname or '用户',
            content=content,
            content_type=content_type,
            status='sent',
            created_at=datetime.utcnow()
        )
        db.session.add(user_message)

        # 更新会话
        conversation.last_message = content
        conversation.last_message_time = datetime.utcnow()
        conversation.last_user_activity = datetime.utcnow()
        conversation.message_count += 1
        
        # 如果会话状态是offline，变回active
        if conversation.status == 'offline':
            conversation.status = 'active'

        # 更新用户统计
        user.total_messages += 1
        user.last_message_time = datetime.utcnow()

        db.session.flush()

        # 调用AI服务
        ai_response_text = ai_chat(content)
        
        # 保存AI回复
        ai_message = Message(
            conversation_id=conversation_id,
            direction='agent',
            sender_id='ai',
            sender_name='AI客服',
            content=ai_response_text,
            content_type='text',
            status='sent',
            created_at=datetime.utcnow()
        )
        db.session.add(ai_message)

        # 更新会话最后消息
        conversation.last_message = ai_response_text
        conversation.last_message_time = datetime.utcnow()
        conversation.message_count += 1

        db.session.commit()

        # 获取当前token的剩余时间
        user_token = g.user_token
        token_expires_in = int((user_token.expires_at - datetime.utcnow()).total_seconds())

        return success({
            "user_message": user_message.to_dict(),
            "response": {
                "content": ai_response_text,
                "sender": "AI客服",
                "message_id": ai_message.id,
                "created_at": ai_message.created_at.isoformat()
            },
            "token_expires_in": token_expires_in,
            "need_refresh": token_expires_in < 300  # 剩余不足5分钟时提示刷新
        })

    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


# ==========================================
# 3. 获取会话历史（需要对话Token）
# ==========================================
@bp.route("/history", methods=["GET"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
@verify_conversation_token
def get_history():
    """
    获取会话历史消息
    - 需要租户认证（Bearer Token）
    - 需要对话Token
    """
    try:
        tenant = g.tenant
        conversation_id = g.conversation_id
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 50))

        # 获取消息
        messages = Message.query.filter_by(
            conversation_id=conversation_id
        ).order_by(
            Message.created_at.asc()
        ).paginate(page=page, per_page=per_page, error_out=False)

        return success({
            "items": [msg.to_dict() for msg in messages.items],
            "total": messages.total,
            "page": page,
            "per_page": per_page,
            "pages": messages.pages
        })

    except Exception as e:
        return error(str(e), 500)


# ==========================================
# 4. 获取常用语（需要租户认证）
# ==========================================
@bp.route("/quick-replies", methods=["GET"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
@optional_user_auth
def get_quick_replies():
    """
    获取常用语
    - 需要租户认证（Bearer Token）
    - 可选用户认证（有token就用，没有也可以）
    """
    try:
        tenant = g.tenant
        agent_id = request.args.get("agent_id", type=int)
        category = request.args.get("category", "common")

        replies = chat_admin_service.get_user_quick_replies(
            tenant_id=tenant.id,
            agent_id=agent_id,
            category=category
        )

        return success(replies)

    except Exception as e:
        return error(str(e), 500)


# ==========================================
# 5. 用户反馈（需要对话Token）
# ==========================================
@bp.route("/feedback", methods=["POST"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
@verify_conversation_token
def feedback():
    """
    用户反馈
    - 需要租户认证（Bearer Token）
    - 需要对话Token
    """
    try:
        tenant = g.tenant
        user = g.user
        conversation_id = g.conversation_id
        data = request.json or {}

        rating = data.get("rating")
        feedback_text = data.get("feedback")
        resolved = data.get("resolved")

        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return error("conversation_not_found", 404)

        conversation.user_rating = rating
        conversation.user_feedback = feedback_text
        if resolved is not None:
            conversation.resolved = resolved

        db.session.commit()

        return success({"received": True})

    except Exception as e:
        return error(str(e), 500)


# ==========================================
# 6. 上传文件（需要对话Token）
# ==========================================
@bp.route("/upload", methods=["POST"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
@verify_conversation_token
def upload_file():
    """
    上传文件
    - 需要租户认证（Bearer Token）
    - 需要对话Token
    """
    try:
        if 'file' not in request.files:
            return error("No file uploaded", 400)

        file = request.files['file']
        conversation_id = request.form.get('conversation_id')
        file_type = request.form.get('type', 'file')  # image, file

        if not file:
            return error("File is required", 400)

        # 验证文件类型和大小
        allowed_images = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
        allowed_files = {'pdf', 'doc', 'docx', 'xls', 'xlsx', 'txt', 'zip'}

        ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
        
        if file_type == 'image' and ext not in allowed_images:
            return error("Invalid image format", 400)
        elif file_type == 'file' and ext not in allowed_files:
            return error("Invalid file format", 400)

        # 检查文件大小（图片5MB，文件10MB）
        max_size = 5 * 1024 * 1024 if file_type == 'image' else 10 * 1024 * 1024
        if len(file.read()) > max_size:
            return error(f"File too large. Max size: {max_size/1024/1024}MB", 400)
        file.seek(0)

        # TODO: 实现文件上传到OSS或本地存储
        # 这里返回模拟URL，实际需要实现上传逻辑
        file_url = f"/uploads/{conversation_id}/{file.filename}"

        return success({
            "url": file_url,
            "filename": file.filename,
            "size": len(file.read()),
            "type": file_type
        })

    except Exception as e:
        return error(str(e), 500)


# ==========================================
# 7. 获取Token状态（需要对话Token）
# ==========================================
@bp.route("/token-status", methods=["GET"])
@require_auth  # 从 @verify_tenant 改为 @require_auth
@verify_conversation_token
def token_status():
    """
    获取当前Token状态
    - 需要租户认证（Bearer Token）
    - 需要对话Token
    """
    try:
        user_token = g.user_token
        user = g.user
        
        expires_in = int((user_token.expires_at - datetime.utcnow()).total_seconds())
        api_key_expires_in = int((user.api_key_expires_at - datetime.utcnow()).total_seconds()) if user.api_key_expires_at else 0

        return success({
            "valid": True,
            "token_expires_in": expires_in,
            "api_key_expires_in": api_key_expires_in,
            "need_refresh": expires_in < 300,
            "need_reinit": api_key_expires_in < 300 if api_key_expires_in else False
        })

    except Exception as e:
        return error(str(e), 500)