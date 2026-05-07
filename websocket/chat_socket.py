# websocket/chat_socket.py
from flask_socketio import emit, join_room
from extensions import db
from models import Message, Conversation  # ✅ 已正确导入
from services.learning_service import learning_service
from services.chat_admin_service import ChatAdminService
from datetime import datetime
import logging
import redis
import json
import threading
import uuid
import os

# 导入 Celery 任务
from tasks.chat_ai import process_ai_reply

logger = logging.getLogger(__name__)

# Redis 配置 - 从环境变量获取，默认使用 redis 服务名
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
REDIS_DB = int(os.getenv("REDIS_DB", 0))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "")

# 初始化 ChatAdminService
chat_admin = ChatAdminService()


def start_redis_listener(socketio):
    """
    启动 Redis 订阅监听线程
    用于接收 Celery 任务发布的 AI 回复消息
    """
    try:
        # 构建 Redis 连接 URL
        if REDIS_PASSWORD:
            redis_url = f"redis://:{REDIS_PASSWORD}@{REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}"
        else:
            redis_url = f"redis://{REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}"
        
        r = redis.Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
            retry_on_timeout=True
        )
        
        # 测试连接
        r.ping()
        logger.info(f"Redis listener connected to {REDIS_HOST}:{REDIS_PORT}")
        
        pubsub = r.pubsub()
        pubsub.subscribe("chat_events")

        logger.info("Redis listener started, subscribed to chat_events channel")

        for message in pubsub.listen():
            if message["type"] != "message":
                continue

            try:
                data = json.loads(message["data"])
                
                # 通过 WebSocket 广播消息
                socketio.emit(
                    data["event"],
                    data["data"],
                    room=data["room"]
                )
                
                logger.debug(f"Redis message forwarded to room {data['room']}")
                
            except Exception as e:
                logger.error(f"Error processing Redis message: {e}")

    except Exception as e:
        logger.error(f"Redis listener error: {e}")


def register_chat_socket(socketio):

    # =========================================
    # 基础连接事件
    # =========================================
    @socketio.on("connect")
    def handle_connect():
        """处理WebSocket连接"""
        print("🔥 WebSocket CONNECT SUCCESS")
        logger.info("Client connected to WebSocket")
        return True

    @socketio.on("disconnect")
    def handle_disconnect():
        """处理WebSocket断开连接"""
        logger.info("Client disconnected from WebSocket")

    @socketio.on("join_chat")
    def handle_join(data):
        """用户加入聊天室 - 支持补发未读消息和自动已读"""
        conversation_id = data.get("conversation_id")
        user_id = data.get("user_id")
        tenant_id = data.get("tenant_id")
        last_message_id = data.get("last_message_id")

        # 标准化房间名称
        conversation_room = f"conversation_{conversation_id}"
        tenant_room = f"tenant_{tenant_id}"

        # 用户加入会话房间
        join_room(conversation_room)
        join_room(tenant_room)

        logger.info(
            f"User {user_id} joined rooms: {conversation_room}, {tenant_room}, last_message_id={last_message_id}"
        )

        # =========================================
        # 👇 用户进入会话，自动标记所有用户消息为已读
        # =========================================
        try:
            updated = Message.query.filter_by(
                conversation_id=conversation_id,
                direction='user',
                status='sent'
            ).update({'status': 'read'})
            
            if updated:
                db.session.commit()
                logger.info(f"Marked {updated} user messages as read for conversation {conversation_id}")
        except Exception as e:
            logger.error(f"Error marking messages as read: {e}")
            db.session.rollback()

        # 补发未读消息
        missed_count = 0
        if last_message_id:
            try:
                missed_messages = Message.query.filter(
                    Message.conversation_id == conversation_id,
                    Message.id > last_message_id
                ).order_by(Message.id.asc()).all()

                missed_count = len(missed_messages)
                
                if missed_messages:
                    logger.info(f"Found {missed_count} missed messages")
                    for msg in missed_messages:
                        # 确保是字典格式
                        msg_dict = msg.to_dict() if hasattr(msg, "to_dict") else msg
                        emit("new_message", msg_dict, room=conversation_room)
                        
            except Exception as e:
                logger.error(f"Error checking missed messages: {e}")

        emit("joined", {
            "conversation_id": conversation_id,
            "room": conversation_room,
            "missed_count": missed_count,
            "user_id": user_id,
            "tenant_id": tenant_id
        })

    @socketio.on("agent_join")
    def handle_agent_join(data):
        """客服加入聊天室 - 加入所有会话房间"""
        tenant_id = data.get("tenant_id")
        agent_id = data.get("agent_id")

        tenant_room = f"tenant_{tenant_id}"
        agent_room = f"agent_{agent_id}"

        # 客服加入租户房间和代理房间
        join_room(tenant_room)
        join_room(agent_room)

        # 加入所有会话房间
        try:
            conversations = Conversation.query.filter_by(tenant_id=tenant_id).all()
            for conv in conversations:
                conversation_room = f"conversation_{conv.id}"
                join_room(conversation_room)
            
            logger.info(f"Agent {agent_id} joined {len(conversations)} conversation rooms")
        except Exception as e:
            logger.error(f"Error joining conversation rooms: {e}")

        logger.info(f"Agent {agent_id} joined rooms: {tenant_room}, {agent_room}, and all conversation rooms")
        emit("agent_joined", {"tenant_id": tenant_id, "agent_id": agent_id})

        # 自动接管排队用户
        try:
            from services.conversation_queue import conversation_queue
            from services.agent_service import agent_service

            conversation_id = conversation_queue.pop(tenant_id=tenant_id)
            if conversation_id:
                agent_service.assign_conversation(agent_id, conversation_id)
                
                emit("conversation_assigned", {
                    "conversation_id": conversation_id,
                    "agent_id": agent_id,
                    "tenant_id": tenant_id,
                    "message": "有新的排队用户分配给您"
                }, room=agent_room)

                conversation_room = f"conversation_{conversation_id}"
                emit("agent_connected", {
                    "conversation_id": conversation_id,
                    "agent_id": agent_id,
                    "message": "客服已接入"
                }, room=conversation_room)

        except Exception as e:
            logger.error(f"Error processing queue: {e}")

    @socketio.on("send_message")
    def handle_message(data):
        """用户发送消息 - AI自动回复（异步通过Celery处理）"""
        trace_id = str(uuid.uuid4())[:8]
        
        conversation_id = data.get("conversation_id")
        content = data.get("content")
        tenant_id = data.get("tenant_id")
        user_id = data.get("user_id")

        if not conversation_id or not content:
            return

        # =========================================
        # 🔥 获取会话信息用于三端广播
        # =========================================
        conversation = Conversation.query.get(conversation_id)
        agent_id = conversation.agent_id if conversation else None

        conversation_room = f"conversation_{conversation_id}"
        tenant_room = f"tenant_{tenant_id}"
        agent_room = f"agent_{agent_id}" if agent_id else None

        try:
            logger.info(f"[MSG_ID={trace_id}] 用户发送: {content}")
            
            # 保存用户消息 - Service 返回字典
            user_msg = chat_admin.send_user_message(
                conversation_id=conversation_id,
                content=content
            )

            if not user_msg:
                logger.error(f"[MSG_ID={trace_id}] Failed to save user message")
                emit("error", {"message": "消息保存失败"}, room=conversation_room)
                return

            # 确保是字典格式
            if hasattr(user_msg, "to_dict"):
                user_msg = user_msg.to_dict()
            
            # =========================================
            # 🔥 三端广播用户消息（保留不动）
            # =========================================
            # 1. 发送到会话房间（用户能看到）
            emit("new_message", user_msg, room=conversation_room)
            
            # 2. 发送到租户房间（租户后台能看到）
            emit("new_message", user_msg, room=tenant_room)
            
            # 3. 发送到客服房间（如果已分配客服）
            if agent_room:
                emit("new_message", user_msg, room=agent_room)
            
            # 显示AI正在输入
            emit("ai_typing", {"typing": True}, room=conversation_room)

            # =========================================
            # ✅ 异步处理AI回复 - 通过Celery任务
            # =========================================
            process_ai_reply.delay(
                conversation_id=conversation_id,
                tenant_id=tenant_id,
                user_id=user_id,
                content=content
            )
            
            logger.info(f"[MSG_ID={trace_id}] AI处理任务已提交到Celery")

            # 收集学习样本（只收集问题，答案由Celery任务处理完后收集）
            if tenant_id:
                try:
                    learning_service.collect_sample(
                        tenant_id=tenant_id,
                        question=content,
                        answer=None,  # 答案将在Celery任务完成后收集
                        conversation_id=conversation_id,
                        metadata={
                            "source": "ai_pending",
                            "user_id": user_id,
                            "trace_id": trace_id,
                            "status": "processing"
                        }
                    )
                except Exception as e:
                    logger.error(f"[MSG_ID={trace_id}] Failed to collect sample: {e}")

        except Exception as e:
            logger.error(f"[MSG_ID={trace_id}] Error: {e}", exc_info=True)
            emit("error", {"message": "消息发送失败"}, room=conversation_room)
            # 发生错误时隐藏AI正在输入
            emit("ai_typing", {"typing": False}, room=conversation_room)

    @socketio.on("agent_message")
    def handle_agent_message(data):
        """客服发送消息 - 人工回复"""
        conversation_id = data.get("conversation_id")
        content = data.get("content")
        agent_id = data.get("agent_id")
        tenant_id = data.get("tenant_id")

        if not conversation_id or not content or not agent_id:
            return

        conversation_room = f"conversation_{conversation_id}"
        tenant_room = f"tenant_{tenant_id}"
        agent_room = f"agent_{agent_id}"

        try:
            # 保存客服消息 - Service 返回字典
            agent_msg = chat_admin.send_agent_message(
                conversation_id=conversation_id,
                agent_id=agent_id,
                content=content
            )

            if not agent_msg:
                logger.error(f"Failed to save agent message")
                emit("error", {"message": "消息保存失败"}, room=conversation_room)
                return

            # 确保是字典格式
            if hasattr(agent_msg, "to_dict"):
                agent_msg = agent_msg.to_dict()

            # 三端广播
            emit("new_message", agent_msg, room=conversation_room)
            emit("new_message", agent_msg, room=tenant_room)
            emit("new_message", agent_msg, room=agent_room)

            # 收集学习样本
            last_user_msg = Message.query.filter_by(
                conversation_id=conversation_id,
                direction="user"
            ).order_by(Message.created_at.desc()).first()

            if tenant_id and last_user_msg:
                try:
                    learning_service.collect_sample(
                        tenant_id=tenant_id,
                        question=last_user_msg.content,
                        answer=content,
                        conversation_id=conversation_id,
                        metadata={
                            "source": "agent",
                            "agent_id": agent_id,
                            "reply_to_message_id": last_user_msg.id
                        }
                    )
                except Exception as e:
                    logger.error(f"Failed to collect sample: {e}")

        except Exception as e:
            logger.error(f"Error in agent_message: {e}", exc_info=True)
            emit("error", {"message": "消息发送失败"}, room=conversation_room)

    @socketio.on("typing")
    def handle_typing(data):
        """用户正在输入状态"""
        conversation_id = data.get("conversation_id")
        is_typing = data.get("typing", False)
        user_id = data.get("user_id")

        conversation_room = f"conversation_{conversation_id}"
        emit("user_typing", {
            "typing": is_typing,
            "user_id": user_id
        }, room=conversation_room)

    @socketio.on("read_message")
    def handle_read(data):
        """消息已读 - 实时标记"""
        conversation_id = data.get("conversation_id")
        message_id = data.get("message_id")
        user_id = data.get("user_id")

        conversation_room = f"conversation_{conversation_id}"

        try:
            # 如果指定了具体消息ID，只标记该消息
            if message_id:
                msg = Message.query.get(message_id)
                if msg and msg.direction == 'user' and msg.status != 'read':
                    msg.status = "read"
                    db.session.commit()
                    logger.info(f"Marked message {message_id} as read")
                    
                    # 广播已读状态
                    emit("message_read", {
                        "message_id": message_id,
                        "user_id": user_id
                    }, room=conversation_room)
            
            # 也可以批量标记所有未读消息
            else:
                updated = Message.query.filter_by(
                    conversation_id=conversation_id,
                    direction='user',
                    status='sent'
                ).update({'status': 'read'})
                
                if updated:
                    db.session.commit()
                    logger.info(f"Marked all {updated} messages as read for conversation {conversation_id}")
                    
                    # 广播批量已读状态
                    emit("messages_read", {
                        "conversation_id": conversation_id,
                        "user_id": user_id,
                        "count": updated
                    }, room=conversation_room)

        except Exception as e:
            logger.error(f"Error in read_message: {e}")
            db.session.rollback()

    @socketio.on("leave_chat")
    def handle_leave(data):
        """离开聊天室"""
        conversation_id = data.get("conversation_id")
        user_id = data.get("user_id")
        tenant_id = data.get("tenant_id")

        conversation_room = f"conversation_{conversation_id}"
        tenant_room = f"tenant_{tenant_id}"
        
        logger.info(f"User {user_id} left conversation {conversation_id}")
        emit("left", {
            "conversation_id": conversation_id,
            "user_id": user_id
        }, room=conversation_room)

    # =========================================
    # 启动 Redis 监听线程
    # =========================================
    redis_thread = threading.Thread(
        target=start_redis_listener,
        args=(socketio,),
        daemon=True
    )
    redis_thread.start()
    logger.info("Redis listener thread started")