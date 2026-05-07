"""
客服端会话管理API
"""
from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from middleware.auth import require_agent_auth
from services.chat_admin_service import ChatAdminService
from models import Conversation, Message
from extensions import db
from websocket import socketio
from datetime import datetime
from sqlalchemy import func, and_

bp = Blueprint("agent_conversations", __name__, url_prefix="/api/v1/agent/conversations")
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


@bp.route("", methods=["GET"])
@require_agent_auth
@swag_from({
    "tags": ["Agent Conversations"],
    "summary": "获取客服会话列表"
})
def get_conversations():
    """
    获取客服的会话列表
    """
    try:
        agent_id = g.agent_id
        tenant_id = g.tenant_id
        Conversation.sync_offline_by_expired_tokens(tenant_id=tenant_id)
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        status = request.args.get("status")

        # 子查询：获取每个用户的最新会话时间
        subquery = db.session.query(
            Conversation.user_id,
            func.max(Conversation.created_at).label('latest_time')
        ).filter(
            Conversation.tenant_id == tenant_id,
            db.or_(
                Conversation.agent_id == None,
                Conversation.agent_id == agent_id
            )
        ).group_by(Conversation.user_id).subquery()
        
        # 主查询：只取每个用户的最新会话
        query = Conversation.query.join(
            subquery,
            and_(
                Conversation.user_id == subquery.c.user_id,
                Conversation.created_at == subquery.c.latest_time
            )
        ).filter(
            Conversation.tenant_id == tenant_id,
            db.or_(
                Conversation.agent_id == None,
                Conversation.agent_id == agent_id
            )
        )
        
        if status:
            query = query.filter_by(status=status)
        
        query = query.order_by(Conversation.last_message_time.desc().nullslast())
        
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        items = []
        for conv in pagination.items:
            conv_dict = conv.to_dict()
            # 获取未读消息数（用户发送且未读）
            unread_count = Message.query.filter(
                Message.conversation_id == conv.id,
                Message.direction == 'user',
                Message.status == 'sent'
            ).count()
            conv_dict['unread_count'] = unread_count
            # 标记是否已分配给自己
            conv_dict['is_assigned'] = (conv.agent_id == agent_id)
            items.append(conv_dict)
        
        return success({
            'items': items,
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        })

    except Exception as e:
        current_app.logger.error(f"获取会话列表失败: {str(e)}")
        return error("get_conversations_failed", 500)


@bp.route("/<int:conversation_id>/take", methods=["POST"])
@require_agent_auth
def take_conversation(conversation_id):
    """
    客服接入会话（从待接入队列中接管）
    """
    try:
        agent_id = g.agent_id
        tenant_id = g.tenant_id
        
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation or conversation.tenant_id != tenant_id:
            return error("conversation not found", 404)
        
        # 只有未分配的会话才能接入
        if conversation.agent_id is not None:
            return error("conversation already taken", 400)
        
        # 分配客服
        conversation.agent_id = agent_id
        conversation.status = 'active'
        db.session.commit()
        
        # 通知WebSocket：客服已接入
        try:
            conversation_room = f"conversation_{conversation_id}"
            socketio.emit("agent_connected", {
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "message": "客服已接入"
            }, room=conversation_room)
        except Exception as e:
            current_app.logger.warning(f"WebSocket通知失败: {e}")
        
        return success({
            "conversation_id": conversation_id,
            "agent_id": agent_id,
            "message": "接入成功"
        })
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"接入会话失败: {str(e)}")
        return error("take_conversation_failed", 500)


@bp.route("/<int:conversation_id>/messages", methods=["GET"])
@require_agent_auth
@swag_from({
    "tags": ["Agent Conversations"],
    "summary": "获取会话消息"
})
def get_messages(conversation_id):
    """
    获取会话消息（返回该用户所有会话的全量历史，与用户端体验一致）
    """
    try:
        agent_id = g.agent_id
        tenant_id = g.tenant_id
        conversation = db.session.get(Conversation, conversation_id)

        if not conversation or conversation.tenant_id != tenant_id:
            return error("conversation not found", 404)

        # 验证客服是否有权限查看此会话（自己的会话或待接入队列）
        if conversation.agent_id is not None and conversation.agent_id != agent_id:
            return error("conversation not assigned to you", 403)

        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 100))

        # 查询该用户在此租户下所有会话的消息（跨 conversation 历史）
        user_id = conversation.user_id
        conv_ids = db.session.query(Conversation.id).filter(
            Conversation.tenant_id == tenant_id,
            Conversation.user_id == user_id
        ).subquery()

        messages_query = Message.query.filter(
            Message.conversation_id.in_(db.session.query(conv_ids.c.id))
        ).order_by(Message.created_at.asc())

        pagination = messages_query.paginate(page=page, per_page=per_page, error_out=False)

        current_user_id = str(agent_id)
        items = []
        for msg in pagination.items:
            d = msg.to_dict()
            sender_id = d.get('sender_id', '')
            d['is_mine'] = (sender_id == current_user_id)
            items.append(d)

        result = {
            'items': items,
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages,
        }

        return success(result)

    except Exception as e:
        current_app.logger.error(f"获取消息失败: {str(e)}")
        return error("get_messages_failed", 500)


@bp.route("/<int:conversation_id>/messages", methods=["POST"])
@require_agent_auth
@swag_from({
    "tags": ["Agent Conversations"],
    "summary": "发送消息"
})
def send_message(conversation_id):
    """
    客服发送消息（自动接入未分配的会话）
    """
    try:
        agent_id = g.agent_id
        tenant_id = g.tenant_id
        conversation = db.session.get(Conversation, conversation_id)

        if not conversation or conversation.tenant_id != tenant_id:
            return error("conversation not found", 404)

        # ========== 如果会话未分配客服，自动接入 ==========
        if conversation.agent_id is None:
            conversation.agent_id = agent_id
            conversation.status = 'active'
            db.session.commit()
            # 通知WebSocket客服已接入
            try:
                conversation_room = f"conversation_{conversation_id}"
                socketio.emit("agent_connected", {
                    "conversation_id": conversation_id,
                    "agent_id": agent_id,
                    "message": "客服已接入"
                }, room=conversation_room)
            except Exception as e:
                current_app.logger.warning(f"WebSocket通知失败: {e}")
        # ==================================================

        # 验证客服是否有权限发送消息
        if conversation.agent_id != agent_id:
            return error("conversation not assigned to you", 403)

        data = request.json or {}
        content = data.get("content")
        content_type = data.get("content_type", "text")

        if not content:
            return error("content is required", 400)

        # 获取客服信息
        from models import Agent
        agent = db.session.get(Agent, agent_id)
        agent_name = agent.nickname or agent.username if agent else f"客服{agent_id}"

        message = Message(
            conversation_id=conversation_id,
            direction='agent',
            sender_id=str(agent_id),
            sender_name=agent_name,
            content=content,
            content_type=content_type,
            status='sent'
        )

        conversation.last_message = content
        conversation.last_message_time = datetime.utcnow()
        conversation.message_count += 1

        db.session.add(message)
        db.session.commit()

        msg_dict = message.to_dict()
        msg_dict['is_mine'] = True
        msg_dict['need_notify'] = False
        msg_dict['direction'] = 'agent'

        # ========== WebSocket 广播客服消息 ==========
        try:
            conversation_room = f"conversation_{conversation_id}"
            tenant_room = f"tenant_{tenant_id}"
            agent_room = f"agent_{agent_id}"

            socketio.emit("new_message", msg_dict, room=conversation_room)
            socketio.emit("new_message", msg_dict, room=tenant_room)
            socketio.emit("new_message", msg_dict, room=agent_room)
            print(f"✅ 客服消息已广播到房间: conversation={conversation_room}, agent={agent_room}")
        except Exception as e:
            current_app.logger.warning(f"WebSocket广播失败: {e}")
        # ============================================

        return success(msg_dict)

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"发送消息失败: {str(e)}")
        return error("send_message_failed", 500)


@bp.route("/<int:conversation_id>/read", methods=["POST"])
@require_agent_auth
@swag_from({
    "tags": ["Agent Conversations"],
    "summary": "标记消息为已读"
})
def mark_as_read(conversation_id):
    """
    标记会话中的用户消息为已读
    """
    try:
        agent_id = g.agent_id
        tenant_id = g.tenant_id
        conversation = db.session.get(Conversation, conversation_id)

        if not conversation or conversation.tenant_id != tenant_id:
            return error("conversation not found", 404)

        # 验证权限
        if conversation.agent_id is not None and conversation.agent_id != agent_id:
            return error("conversation not assigned to you", 403)

        # 标记用户消息为已读
        updated = Message.query.filter_by(
            conversation_id=conversation_id,
            direction='user',
            status='sent'
        ).update({'status': 'read'})

        db.session.commit()

        return success({"updated": updated})

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"标记已读失败: {str(e)}")
        return error("mark_as_read_failed", 500)