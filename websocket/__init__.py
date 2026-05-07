"""
WebSocket 服务模块
处理实时消息推送
"""
from flask_socketio import SocketIO, emit, join_room, leave_room
from flask import request, session, current_app
from datetime import datetime
from core.auth import verify_token, verify_admin_token
from models import Message, Conversation, UserToken, Agent
from extensions import db
import logging
import json
import redis
import os
import threading

logger = logging.getLogger(__name__)
socketio = SocketIO(logger=False, engineio_logger=False)

# Redis 连接配置
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
REDIS_DB = int(os.getenv("REDIS_DB", 0))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "")


def _build_redis_client():
    """优先配置主机，失败后回退本机，兼容容器和本地开发。"""
    candidates = []
    for host in [REDIS_HOST, "localhost", "127.0.0.1"]:
        if host and host not in candidates:
            candidates.append(host)

    for host in candidates:
        try:
            kwargs = {
                "host": host,
                "port": REDIS_PORT,
                "db": REDIS_DB,
                "decode_responses": True,
                "socket_connect_timeout": 2,
                "socket_timeout": 2,
            }
            if REDIS_PASSWORD:
                kwargs["password"] = REDIS_PASSWORD

            client = redis.Redis(**kwargs)
            client.ping()
            logger.info(f"WebSocket Redis connected: {host}:{REDIS_PORT}/{REDIS_DB}")
            return client
        except Exception:
            continue

    return None


redis_client = None


def start_redis_listener(app):
    """启动 Redis 订阅监听器"""
    def listen():
        try:
            if not redis_client:
                logger.error("Redis客户端不可用，跳过订阅监听")
                return

            pubsub = redis_client.pubsub()
            pubsub.subscribe("chat_events")
            logger.info("Redis 订阅监听器已启动，订阅频道: chat_events")
            
            for message in pubsub.listen():
                if message['type'] == 'message':
                    try:
                        data = json.loads(message['data'])
                        event = data.get('event')
                        room = data.get('room')
                        event_data = data.get('data')
                        
                        if event and room:
                            with app.app_context():
                                socketio.emit(event, event_data, room=room)
                                logger.info(f"Redis消息转发: event={event}, room={room}")
                    except Exception as e:
                        logger.error(f"处理Redis消息失败: {e}")
        except Exception as e:
            logger.error(f"Redis监听器异常: {e}")
    
    thread = threading.Thread(target=listen, daemon=True)
    thread.start()
    logger.info("Redis 监听器线程已启动")


def init_socketio(app):
    """初始化SocketIO"""
    global redis_client

    # CORS 从环境变量读取，与 HTTP 层保持一致；开发默认宽松，生产收紧
    raw_origins = os.getenv("CORS_ALLOWED_ORIGINS", "*")
    ws_cors = "*" if "*" in raw_origins else [o.strip() for o in raw_origins.split(",") if o.strip()]
    socketio.init_app(app, cors_allowed_origins=ws_cors)
    register_events()

    if app.config.get("TESTING"):
        logger.info("Skip WebSocket Redis listener in testing mode")
        return socketio

    if redis_client is None:
        redis_client = _build_redis_client()
    
    # 启动 Redis 监听器
    if redis_client:
        start_redis_listener(app)
        logger.info("✅ Redis 订阅监听器已启动")
    else:
        logger.error("❌ Redis 连接失败，无法启动监听器")
    
    return socketio


def get_user_info():
    """从 session 获取用户信息"""
    return {
        'type': session.get('user_type'),
        'agent_id': session.get('agent_id'),
        'tenant_id': session.get('tenant_id'),
        'admin_id': session.get('admin_id'),
        'user_id': session.get('user_id'),
        'conversation_id': session.get('conversation_id')
    }


def register_events():
    """注册所有 WebSocket 事件"""

    @socketio.on('connect')
    def handle_connect():
        """处理WebSocket连接"""
        token = request.args.get('token')
        source = request.args.get('source', 'user')
        
        if not token:
            logger.warning("WebSocket连接失败: 缺少token")
            return False
        
        try:
            payload = verify_token(token)
            user_type = payload.get('type')
            
            if user_type == 'agent':
                agent_id = payload.get('agent_id')
                tenant_id = payload.get('tenant_id')
                session['user_type'] = 'agent'
                session['agent_id'] = agent_id
                session['tenant_id'] = tenant_id
                join_room(f"agent_{agent_id}")
                join_room(f"tenant_{tenant_id}")
                logger.info(f"✅ 客服 {agent_id} WebSocket连接成功")
                return True
            
            elif user_type == 'tenant':
                tenant_id = payload.get('tenant_id')
                session['user_type'] = 'tenant'
                session['tenant_id'] = tenant_id
                join_room(f"tenant_{tenant_id}")
                logger.info(f"✅ 租户 {tenant_id} WebSocket连接成功")
                return True
            
            elif user_type == 'admin':
                admin_id = payload.get('admin_id')
                session['user_type'] = 'admin'
                session['admin_id'] = admin_id
                join_room("admins")
                logger.info(f"✅ 管理员 {admin_id} WebSocket连接成功")
                return True
            
            else:
                logger.warning(f"WebSocket连接失败: 未知用户类型 {user_type}")
                return False
                
        except Exception as e:
            try:
                user_token = UserToken.query.filter_by(token=token).first()
                if not user_token or not user_token.is_valid():
                    logger.warning(f"WebSocket连接失败: token无效或已过期")
                    return False
                
                user = user_token.user
                if user.status != 'active':
                    logger.warning(f"WebSocket连接失败: 用户已被禁用")
                    return False
                
                conversation = user_token.conversation
                if not conversation:
                    logger.warning(f"WebSocket连接失败: 会话不存在")
                    return False
                
                session['user_type'] = 'user'
                session['user_id'] = user.id
                session['tenant_id'] = user.tenant_id
                session['conversation_id'] = user_token.conversation_id
                
                join_room(f"tenant_{user.tenant_id}")
                join_room(f"conversation_{user_token.conversation_id}")
                
                logger.info(f"✅ 用户 {user.id} WebSocket连接成功")
                return True
                
            except Exception as e2:
                logger.warning(f"WebSocket连接失败: {e2}")
                return False

    @socketio.on('disconnect')
    def handle_disconnect():
        user_info = get_user_info()
        logger.info(f"用户 {user_info.get('type')} WebSocket断开")

    @socketio.on('join_chat')
    def handle_join_chat(data):
        user_info = get_user_info()
        conversation_id = data.get("conversation_id")
        user_id = data.get("user_id")
        tenant_id = data.get("tenant_id")
        last_message_id = data.get("last_message_id")

        # 用户端必须使用 token 绑定的会话和租户，禁止前端伪造参数跨会话/跨租户。
        if user_info.get('type') == 'user':
            bound_conversation_id = user_info.get('conversation_id')
            bound_tenant_id = user_info.get('tenant_id')
            bound_user_id = user_info.get('user_id')

            if bound_conversation_id and str(conversation_id) != str(bound_conversation_id):
                socketio.emit("error", {"message": "invalid_conversation"})
                return

            conversation_id = bound_conversation_id or conversation_id
            tenant_id = bound_tenant_id or tenant_id
            user_id = bound_user_id or user_id

        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            socketio.emit("error", {"message": "conversation_not_found"})
            return

        if tenant_id and str(conversation.tenant_id) != str(tenant_id):
            socketio.emit("error", {"message": "tenant_mismatch"})
            return

        tenant_id = conversation.tenant_id

        conversation_room = f"conversation_{conversation_id}"
        tenant_room = f"tenant_{tenant_id}"

        join_room(conversation_room)
        join_room(tenant_room)
        logger.info(f"用户 {user_id} 加入房间 {conversation_room}")

        try:
            updated = Message.query.filter_by(
                conversation_id=conversation_id, direction='user', status='sent'
            ).update({'status': 'read'})
            if updated:
                db.session.commit()
        except Exception as e:
            logger.error(f"Error marking messages as read: {e}")
            db.session.rollback()

        missed_count = 0
        if last_message_id:
            try:
                missed_messages = Message.query.filter(
                    Message.conversation_id == conversation_id,
                    Message.id > last_message_id
                ).order_by(Message.id.asc()).all()
                missed_count = len(missed_messages)
                if missed_messages:
                    for msg in missed_messages:
                        msg_dict = msg.to_dict()
                        msg_dict['is_mine'] = msg_dict.get('direction') == 'user'
                        msg_dict['need_notify'] = msg_dict.get('direction') == 'agent'
                        socketio.emit("new_message", msg_dict, room=conversation_room)
            except Exception as e:
                logger.error(f"Error checking missed messages: {e}")

        socketio.emit("joined", {
            "conversation_id": conversation_id,
            "room": conversation_room,
            "missed_count": missed_count,
            "user_id": user_id,
            "tenant_id": tenant_id
        })

    @socketio.on('agent_join')
    def handle_agent_join(data):
        user_info = get_user_info()
        tenant_id = data.get("tenant_id")
        agent_id = data.get("agent_id")
        conversation_id = data.get("conversation_id")

        if user_info.get('type') == 'agent':
            bound_tenant_id = user_info.get('tenant_id')
            bound_agent_id = user_info.get('agent_id')
            if str(agent_id) != str(bound_agent_id):
                socketio.emit("error", {"message": "agent_mismatch"})
                return
            tenant_id = bound_tenant_id

        tenant_room = f"tenant_{tenant_id}"
        agent_room = f"agent_{agent_id}"

        join_room(tenant_room)
        join_room(agent_room)

        try:
            conversations = Conversation.query.filter_by(tenant_id=tenant_id).all()
            for conv in conversations:
                conversation_room = f"conversation_{conv.id}"
                join_room(conversation_room)
        except Exception as e:
            logger.error(f"Error joining conversation rooms: {e}")

        if conversation_id:
            conversation_room = f"conversation_{conversation_id}"
            join_room(conversation_room)

        socketio.emit("agent_joined", {"tenant_id": tenant_id, "agent_id": agent_id})

        if conversation_id:
            conversation_room = f"conversation_{conversation_id}"
            socketio.emit("agent_connected", {
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "message": "客服已接入"
            }, room=conversation_room)

    @socketio.on('send_message')
    def handle_send_message(data):
        user_info = get_user_info()
        conversation_id = data.get("conversation_id")
        content = data.get("content")
        tenant_id = data.get("tenant_id")
        user_id = data.get("user_id")

        if not conversation_id or not content:
            return

        if user_info.get('type') == 'user':
            bound_conversation_id = user_info.get('conversation_id')
            bound_tenant_id = user_info.get('tenant_id')
            if bound_conversation_id and str(conversation_id) != str(bound_conversation_id):
                socketio.emit("error", {"message": "invalid_conversation"})
                return
            conversation_id = bound_conversation_id or conversation_id
            tenant_id = bound_tenant_id or tenant_id

        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            socketio.emit("error", {"message": "conversation_not_found"})
            return

        if tenant_id and str(conversation.tenant_id) != str(tenant_id):
            socketio.emit("error", {"message": "tenant_mismatch"})
            return

        tenant_id = conversation.tenant_id
        user_id = conversation.user_id
        agent_id = conversation.agent_id if conversation else None

        conversation_room = f"conversation_{conversation_id}"
        tenant_room = f"tenant_{tenant_id}"
        agent_room = f"agent_{agent_id}" if agent_id else None

        try:
            from services.chat_admin_service import ChatAdminService
            chat_admin = ChatAdminService()
            user_msg = chat_admin.send_user_message(conversation_id=conversation_id, content=content)

            if not user_msg:
                socketio.emit("error", {"message": "消息保存失败"}, room=conversation_room)
                return

            if hasattr(user_msg, "to_dict"):
                user_msg = user_msg.to_dict()

            user_msg['is_mine'] = True
            user_msg['direction'] = 'user'
            user_msg['need_notify'] = False

            socketio.emit("new_message", user_msg, room=conversation_room)
            socketio.emit("new_message", user_msg, room=tenant_room)
            if agent_room:
                socketio.emit("new_message", user_msg, room=agent_room)

            # 用户已发送消息，结束用户输入状态
            socketio.emit("typing", {
                "typing": False,
                "sender_type": "user",
                "sender_id": user_id,
                "conversation_id": conversation_id
            }, room=conversation_room)

            socketio.emit("ai_typing", {"typing": True}, room=conversation_room)

            from tasks.chat_ai import process_ai_reply
            process_ai_reply.delay(conversation_id=conversation_id, tenant_id=tenant_id, user_id=user_id, content=content)

        except Exception as e:
            logger.error(f"send_message error: {e}", exc_info=True)
            socketio.emit("error", {"message": "消息发送失败"}, room=conversation_room)
            socketio.emit("ai_typing", {"typing": False}, room=conversation_room)

    @socketio.on('agent_message')
    def handle_agent_message(data):
        """客服发送消息 - 人工回复"""
        user_info = get_user_info()
        conversation_id = data.get("conversation_id")
        content = data.get("content")
        agent_id = data.get("agent_id")
        tenant_id = data.get("tenant_id")

        if not conversation_id or not content or not agent_id:
            return

        if user_info.get('type') == 'agent':
            bound_agent_id = user_info.get('agent_id')
            bound_tenant_id = user_info.get('tenant_id')
            if str(agent_id) != str(bound_agent_id):
                socketio.emit("error", {"message": "agent_mismatch"})
                return
            tenant_id = bound_tenant_id

        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            socketio.emit("error", {"message": "conversation_not_found"})
            return

        if tenant_id and str(conversation.tenant_id) != str(tenant_id):
            socketio.emit("error", {"message": "tenant_mismatch"})
            return

        tenant_id = conversation.tenant_id

        conversation_room = f"conversation_{conversation_id}"
        tenant_room = f"tenant_{tenant_id}"
        agent_room = f"agent_{agent_id}"

        try:
            agent = db.session.get(Agent, agent_id)
            agent_name = agent.nickname if agent else f"客服{agent_id}"

            message = Message(
                conversation_id=conversation_id,
                direction='agent',
                sender_id=str(agent_id),
                sender_name=agent_name,
                content=content,
                content_type='text',
                status='sent'
            )
            db.session.add(message)

            if conversation:
                conversation.last_message = content
                conversation.last_message_time = datetime.utcnow()
                conversation.message_count += 1

            db.session.commit()

            msg_dict = message.to_dict()
            msg_dict['is_mine'] = False
            msg_dict['direction'] = 'agent'
            msg_dict['need_notify'] = True
            msg_dict['conversation_id'] = conversation_id

            socketio.emit("new_message", msg_dict, room=conversation_room)
            socketio.emit("new_message", msg_dict, room=tenant_room)
            socketio.emit("new_message", msg_dict, room=agent_room)

            # 客服已发送消息，结束客服输入状态
            socketio.emit("typing", {
                "typing": False,
                "sender_type": "agent",
                "sender_id": agent_id,
                "conversation_id": conversation_id
            }, room=conversation_room)

        except Exception as e:
            logger.error(f"agent_message error: {e}")
            socketio.emit("error", {"message": "消息发送失败"}, room=conversation_room)

    @socketio.on('typing')
    def handle_typing(data):
        user_info = get_user_info()
        conversation_id = data.get("conversation_id")
        is_typing = data.get("is_typing")
        if is_typing is None:
            is_typing = data.get("typing", False)
        user_id = data.get("user_id")
        sender_type = data.get("sender_type") or user_info.get('type') or 'user'

        if not conversation_id:
            return

        sender_id = None
        if sender_type == 'agent':
            sender_id = user_info.get('agent_id') or data.get('sender_id') or user_id
        elif sender_type == 'tenant':
            sender_id = user_info.get('tenant_id') or data.get('sender_id') or user_id
        else:
            sender_id = user_info.get('user_id') or data.get('sender_id') or user_id

        conversation_room = f"conversation_{conversation_id}"

        payload = {
            "typing": bool(is_typing),
            "sender_type": sender_type,
            "sender_id": sender_id,
            "user_id": user_id,
            "conversation_id": conversation_id
        }

        # 新统一事件
        socketio.emit("typing", payload, room=conversation_room)
        # 兼容旧事件
        socketio.emit("user_typing", payload, room=conversation_room)

    @socketio.on('read_message')
    def handle_read(data):
        conversation_id = data.get("conversation_id")
        message_id = data.get("message_id")
        user_id = data.get("user_id")
        conversation_room = f"conversation_{conversation_id}"

        try:
            if message_id:
                msg = db.session.get(Message, message_id)
                if msg and msg.direction == 'user' and msg.status != 'read':
                    msg.status = "read"
                    db.session.commit()
                    socketio.emit("message_read", {"message_id": message_id, "user_id": user_id}, room=conversation_room)
            else:
                updated = Message.query.filter_by(
                    conversation_id=conversation_id, direction='user', status='sent'
                ).update({'status': 'read'})
                if updated:
                    db.session.commit()
                    socketio.emit("messages_read", {"conversation_id": conversation_id, "user_id": user_id, "count": updated}, room=conversation_room)
        except Exception as e:
            logger.error(f"Error in read_message: {e}")
            db.session.rollback()

    @socketio.on('leave_chat')
    def handle_leave(data):
        conversation_id = data.get("conversation_id")
        user_id = data.get("user_id")
        tenant_id = data.get("tenant_id")
        conversation_room = f"conversation_{conversation_id}"
        tenant_room = f"tenant_{tenant_id}"
        socketio.emit("left", {"conversation_id": conversation_id, "user_id": user_id}, room=conversation_room)