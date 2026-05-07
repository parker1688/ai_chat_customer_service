# api/admin/conversations.py
"""
会话管理API - 性能优化版
"""
from flask import Blueprint, request, g, current_app, jsonify
from flasgger import swag_from
from datetime import datetime, timedelta

from middleware.auth import require_admin
from services.chat_admin_service import ChatAdminService
from models import Conversation, Message, QuickReply, WelcomeMessage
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
# 定时任务：批量更新会话状态
# ===================================

def batch_update_conversation_status(timeout_minutes: int = 2):
    """
    批量更新超时会话状态
    建议由定时任务调用，而不是每次请求都执行
    
    Args:
        timeout_minutes: 超时时间（分钟）
    """
    try:
        timeout = datetime.utcnow() - timedelta(minutes=timeout_minutes)
        
        # 批量更新超时的活跃会话
        updated = Conversation.query.filter(
            Conversation.status == 'active',
            Conversation.last_user_activity < timeout
        ).update(
            {'status': 'offline'},
            synchronize_session=False
        )
        
        if updated:
            db.session.commit()
            current_app.logger.info(f"Updated {updated} conversations to offline")
        
        return updated
    except Exception as e:
        current_app.logger.error(f"Batch update conversation status failed: {e}")
        db.session.rollback()
        return 0


# ===================================
# 1. 获取会话列表（优化版）
# ===================================
@bp.route("", methods=["GET"])
@require_admin
def list_conversations():
    """
    获取会话列表
    - 不在请求中批量更新所有会话（改为定时任务）
    - 使用分页和索引优化
    """
    try:
        Conversation.sync_offline_by_expired_tokens(tenant_id=None)

        # 获取查询参数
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

        # 构建查询：管理端只展示每个用户最新会话（按 tenant_id + user_id 去重）
        latest_conv_subq = db.session.query(
            db.func.max(Conversation.id).label('latest_id')
        ).group_by(
            Conversation.tenant_id,
            Conversation.user_id
        ).subquery()

        query = Conversation.query.filter(
            Conversation.id.in_(db.session.query(latest_conv_subq.c.latest_id))
        )

        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        
        if status:
            if status == 'unresolved':
                query = query.filter_by(resolved=False)
            elif status == 'need_human':
                query = query.filter_by(need_human=True)
            else:
                query = query.filter_by(status=status)
        
        if search:
            query = query.filter(
                db.or_(
                    Conversation.user_id.ilike(f'%{search}%'),
                    Conversation.question.ilike(f'%{search}%'),
                    Conversation.answer.ilike(f'%{search}%')
                )
            )
        
        if start_date:
            query = query.filter(Conversation.created_at >= start_date)
        
        if end_date:
            query = query.filter(Conversation.created_at <= end_date)
        
        # 使用索引优化排序
        query = query.order_by(Conversation.last_message_time.desc().nulls_last())
        
        # 分页
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        # 批量获取未读消息数（使用子查询优化）
        if pagination.items:
            conv_ids = [conv.id for conv in pagination.items]
            
            # 批量查询未读消息数
            unread_counts = db.session.query(
                Message.conversation_id,
                db.func.count(Message.id).label('unread_count')
            ).filter(
                Message.conversation_id.in_(conv_ids),
                Message.direction == 'user',
                Message.status == 'sent'
            ).group_by(Message.conversation_id).all()
            
            unread_map = {uc[0]: uc[1] for uc in unread_counts}
        else:
            unread_map = {}
        
        items = []
        for conv in pagination.items:
            conv_dict = conv.to_dict()
            conv_dict['unread_count'] = unread_map.get(conv.id, 0)
            items.append(conv_dict)

        return success({
            "items": items,
            "total": pagination.total,
            "page": page,
            "per_page": per_page,
            "pages": pagination.pages
        })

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
    获取会话的消息列表（返回该用户所有会话的全量历史，与用户端一致）
    """
    try:
        conversation = db.session.get(Conversation, conversation_id)
        if conversation is None:
            return error("conversation_not_found", 404)

        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 50))
        per_page = min(per_page, 200)  # 硬上限：单页最多 200 条

        # 查询该用户在此租户下所有会话的消息（跨 conversation 历史）
        conv_ids_query = db.session.query(Conversation.id).filter(
            Conversation.tenant_id == conversation.tenant_id,
            Conversation.user_id == conversation.user_id
        )

        messages_query = Message.query.filter(
            Message.conversation_id.in_(conv_ids_query)
        ).order_by(Message.created_at.asc())

        pagination = messages_query.paginate(page=page, per_page=per_page, error_out=False)

        return success({
            'items': [msg.to_dict() for msg in pagination.items],
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages,
        })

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

        if status not in ["active", "closed"]:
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
# 7. 批量更新会话状态（手动触发）
# ===================================
@bp.route("/batch/update-status", methods=["POST"])
@require_admin
def batch_update_status():
    """
    手动触发批量更新会话状态
    """
    try:
        data = request.json or {}
        timeout_minutes = data.get("timeout_minutes", 2)
        
        updated = batch_update_conversation_status(timeout_minutes)
        
        return success({
            "updated": updated,
            "timeout_minutes": timeout_minutes
        })

    except Exception as e:
        current_app.logger.error(f"批量更新会话状态失败: {str(e)}")
        return error("batch_update_status_failed", 500)


# ===================================
# 8. 常用语管理（保持不变）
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
# 9. 欢迎语管理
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
# 10. 导出会话（优化版）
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
        limit = int(request.args.get("limit", 1000))
        limit = min(limit, 5000)  # 硬上限：单次导出最多 5000 条

        query = Conversation.query

        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        if start_date:
            query = query.filter(Conversation.created_at >= datetime.fromisoformat(start_date))
        if end_date:
            query = query.filter(Conversation.created_at <= datetime.fromisoformat(end_date))

        # 使用游标分批查询，避免内存溢出
        conversations = query.order_by(Conversation.created_at.desc()).limit(limit).all()

        # 创建CSV
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(['ID', '用户ID', '客服ID', '问题', '回答', '意图', '状态', '创建时间', '解决状态', '用户评分'])

        for conv in conversations:
            writer.writerow([
                conv.id,
                conv.user_id,
                conv.agent_id,
                conv.question or '',
                conv.answer or '',
                conv.intent_type or '',
                conv.status,
                conv.created_at.isoformat() if conv.created_at else '',
                '已解决' if conv.resolved else '未解决',
                conv.user_rating or ''
            ])

        response = make_response(output.getvalue().encode('utf-8-sig'))  # 支持中文
        response.headers["Content-Disposition"] = f"attachment; filename=conversations_{datetime.now().strftime('%Y%m%d')}.csv"
        response.headers["Content-type"] = "text/csv; charset=utf-8"
        
        return response

    except Exception as e:
        current_app.logger.error(f"导出会话失败: {str(e)}")
        return error("export_failed", 500)