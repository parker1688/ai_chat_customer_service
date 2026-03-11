from flask import Blueprint, request, g, current_app, jsonify
from flasgger import swag_from
from datetime import datetime, timedelta

from middleware.auth import require_admin
from services.chat_admin_service import ChatAdminService
from models import Conversation, QuickReply, WelcomeMessage
from extensions import db

bp = Blueprint("admin_conversations", __name__, url_prefix="/api/admin/conversations")
chat_admin_service = ChatAdminService()


def success(data=None):
    return {
        "code": 0,
        "message": "success",
        "data": data or {}
    }


def error(message, code=400):
    return {
        "code": code,
        "message": message
    }


# ===================================
# 1. 获取会话列表（带状态检查）
# ===================================
@bp.route("", methods=["GET"])
@require_admin
def list_conversations():
    """
    获取会话列表
    """
    try:
        # 先批量更新所有会话的状态（检查超时）
        conversations = Conversation.query.all()
        for conv in conversations:
            conv.check_and_update_status()
        db.session.commit()

        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        tenant_id = request.args.get("tenant_id", type=int)
        status = request.args.get("status")
        search = request.args.get("search")
        
        # 日期范围
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        
        if start_date:
            start_date = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
        if end_date:
            end_date = datetime.fromisoformat(end_date.replace('Z', '+00:00'))

        result = chat_admin_service.get_conversations(
            tenant_id=tenant_id,
            status=status,
            search=search,
            start_date=start_date,
            end_date=end_date,
            page=page,
            per_page=per_page
        )

        return success(result)

    except Exception as e:
        current_app.logger.error(f"获取会话列表失败: {str(e)}")
        return error("get_conversations_failed", 500)


# ===================================
# 2. 获取会话详情
# ===================================
@bp.route("/<int:conversation_id>", methods=["GET"])
@require_admin
def get_conversation(conversation_id):
    """
    获取会话详情（包含消息列表）
    """
    try:
        conversation = chat_admin_service.get_conversation_detail(conversation_id)

        if not conversation:
            return error("conversation_not_found", 404)

        return success(conversation)

    except Exception as e:
        current_app.logger.error(f"获取会话详情失败: {str(e)}")
        return error("get_conversation_failed", 500)


# ===================================
# 3. 获取会话消息
# ===================================
@bp.route("/<int:conversation_id>/messages", methods=["GET"])
@require_admin
def get_conversation_messages(conversation_id):
    """
    获取会话的消息列表
    """
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 50))

        result = chat_admin_service.get_conversation_messages(
            conversation_id=conversation_id,
            page=page,
            per_page=per_page
        )

        if result is None:
            return error("conversation_not_found", 404)

        return success(result)

    except Exception as e:
        current_app.logger.error(f"获取会话消息失败: {str(e)}")
        return error("get_messages_failed", 500)


# ===================================
# 4. 客服发送消息
# ===================================
@bp.route("/<int:conversation_id>/messages", methods=["POST"])
@require_admin
def send_message(conversation_id):
    """
    客服发送消息
    """
    try:
        data = request.json or {}

        content = data.get("content")
        content_type = data.get("content_type", "text")

        if not content:
            return error("content is required", 400)

        message = chat_admin_service.send_agent_message(
            conversation_id=conversation_id,
            agent_id=g.admin_id,
            content=content,
            content_type=content_type
        )

        if not message:
            return error("send_message_failed", 500)

        return success(message)

    except Exception as e:
        current_app.logger.error(f"发送消息失败: {str(e)}")
        return error("send_message_failed", 500)


# ===================================
# 5. 更新会话状态
# ===================================
@bp.route("/<int:conversation_id>/status", methods=["PUT"])
@require_admin
def update_conversation_status(conversation_id):
    """
    更新会话状态
    """
    try:
        data = request.json or {}
        status = data.get("status")

        if status not in ["active", "offline", "resolved", "pending", "closed"]:
            return error("invalid_status", 400)

        conversation = chat_admin_service.update_conversation_status(
            conversation_id=conversation_id,
            status=status
        )

        if not conversation:
            return error("conversation_not_found", 404)

        return success(conversation.to_dict())

    except Exception as e:
        current_app.logger.error(f"更新会话状态失败: {str(e)}")
        return error("update_status_failed", 500)


# ===================================
# 6. 标记会话已读
# ===================================
@bp.route("/<int:conversation_id>/read", methods=["POST"])
@require_admin
def mark_as_read(conversation_id):
    """
    标记会话为已读
    """
    try:
        success = chat_admin_service.mark_conversation_as_read(
            conversation_id=conversation_id,
            agent_id=g.admin_id
        )

        if not success:
            return error("conversation_not_found", 404)

        return success({"read": True})

    except Exception as e:
        current_app.logger.error(f"标记已读失败: {str(e)}")
        return error("mark_read_failed", 500)


# ===================================
# 7. 获取常用语列表
# ===================================
@bp.route("/quick-replies", methods=["GET"])
@require_admin
def list_quick_replies():
    """
    获取常用语列表
    """
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        agent_id = request.args.get("agent_id", type=int)
        category = request.args.get("category")

        replies = chat_admin_service.get_quick_replies(
            tenant_id=tenant_id,
            agent_id=agent_id,
            category=category
        )

        return success([r.to_dict() for r in replies])

    except Exception as e:
        current_app.logger.error(f"获取常用语列表失败: {str(e)}")
        return error("get_quick_replies_failed", 500)


# ===================================
# 8. 创建常用语
# ===================================
@bp.route("/quick-replies", methods=["POST"])
@require_admin
def create_quick_reply():
    """
    创建常用语
    """
    try:
        data = request.json or {}

        required_fields = ["tenant_id", "title", "content"]
        for field in required_fields:
            if field not in data:
                return error(f"missing required field: {field}", 400)

        quick_reply = chat_admin_service.create_quick_reply(
            data=data,
            created_by=g.admin_id
        )

        return success(quick_reply.to_dict())

    except Exception as e:
        current_app.logger.error(f"创建常用语失败: {str(e)}")
        return error("create_quick_reply_failed", 500)


# ===================================
# 9. 更新常用语
# ===================================
@bp.route("/quick-replies/<int:reply_id>", methods=["PUT"])
@require_admin
def update_quick_reply(reply_id):
    """
    更新常用语
    """
    try:
        data = request.json or {}

        quick_reply = chat_admin_service.update_quick_reply(reply_id, data)

        if not quick_reply:
            return error("quick_reply_not_found", 404)

        return success(quick_reply.to_dict())

    except Exception as e:
        current_app.logger.error(f"更新常用语失败: {str(e)}")
        return error("update_quick_reply_failed", 500)


# ===================================
# 10. 删除常用语
# ===================================
@bp.route("/quick-replies/<int:reply_id>", methods=["DELETE"])
@require_admin
def delete_quick_reply(reply_id):
    """
    删除常用语
    """
    try:
        success = chat_admin_service.delete_quick_reply(reply_id)

        if not success:
            return error("quick_reply_not_found", 404)

        return {"code": 0, "message": "success", "data": {"deleted": True}}

    except Exception as e:
        current_app.logger.error(f"删除常用语失败: {str(e)}")
        return error("delete_quick_reply_failed", 500)


# ===================================
# 11. 获取欢迎语列表
# ===================================
@bp.route("/welcome-messages", methods=["GET"])
@require_admin
def list_welcome_messages():
    """
    获取欢迎语列表
    """
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        agent_id = request.args.get("agent_id", type=int)

        welcomes = chat_admin_service.get_welcome_messages(
            tenant_id=tenant_id,
            agent_id=agent_id
        )

        return success([w.to_dict() for w in welcomes])

    except Exception as e:
        current_app.logger.error(f"获取欢迎语列表失败: {str(e)}")
        return error("get_welcome_messages_failed", 500)


# ===================================
# 12. 创建欢迎语
# ===================================
@bp.route("/welcome-messages", methods=["POST"])
@require_admin
def create_welcome_message():
    """
    创建欢迎语
    """
    try:
        data = request.json or {}

        required_fields = ["tenant_id", "content"]
        for field in required_fields:
            if field not in data:
                return error(f"missing required field: {field}", 400)

        welcome = chat_admin_service.create_welcome_message(
            data=data,
            created_by=g.admin_id
        )

        return success(welcome.to_dict())

    except Exception as e:
        current_app.logger.error(f"创建欢迎语失败: {str(e)}")
        return error("create_welcome_message_failed", 500)


# ===================================
# 13. 更新欢迎语
# ===================================
@bp.route("/welcome-messages/<int:welcome_id>", methods=["PUT"])
@require_admin
def update_welcome_message(welcome_id):
    """
    更新欢迎语
    """
    try:
        data = request.json or {}

        welcome = chat_admin_service.update_welcome_message(welcome_id, data)

        if not welcome:
            return error("welcome_message_not_found", 404)

        return success(welcome.to_dict())

    except Exception as e:
        current_app.logger.error(f"更新欢迎语失败: {str(e)}")
        return error("update_welcome_message_failed", 500)


# ===================================
# 14. 删除欢迎语
# ===================================
@bp.route("/welcome-messages/<int:welcome_id>", methods=["DELETE"])
@require_admin
def delete_welcome_message(welcome_id):
    """
    删除欢迎语
    """
    try:
        success = chat_admin_service.delete_welcome_message(welcome_id)

        if not success:
            return error("welcome_message_not_found", 404)

        return {"code": 0, "message": "success", "data": {"deleted": True}}

    except Exception as e:
        current_app.logger.error(f"删除欢迎语失败: {str(e)}")
        return error("delete_welcome_message_failed", 500)


# ===================================
# 15. 导出会话
# ===================================
@bp.route("/export", methods=["GET"])
@require_admin
def export_conversations():
    """
    导出会话（CSV格式）
    """
    from flask import make_response
    import csv
    from io import StringIO

    try:
        tenant_id = request.args.get("tenant_id", type=int)
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")

        query = Conversation.query

        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        if start_date:
            query = query.filter(Conversation.created_at >= datetime.fromisoformat(start_date))
        if end_date:
            query = query.filter(Conversation.created_at <= datetime.fromisoformat(end_date))

        conversations = query.order_by(Conversation.created_at.desc()).limit(1000).all()

        # 创建CSV
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(['ID', '用户ID', '客服ID', '问题', '回答', '意图', '状态', '创建时间'])

        for conv in conversations:
            writer.writerow([
                conv.id,
                conv.user_id,
                conv.agent_id,
                conv.question,
                conv.answer,
                conv.intent_type,
                conv.status,
                conv.created_at.isoformat()
            ])

        response = make_response(output.getvalue())
        response.headers["Content-Disposition"] = "attachment; filename=conversations.csv"
        response.headers["Content-type"] = "text/csv"
        
        return response

    except Exception as e:
        current_app.logger.error(f"导出会话失败: {str(e)}")
        return error("export_failed", 500)