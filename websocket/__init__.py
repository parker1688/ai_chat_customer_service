"""
WebSocket 服务模块
处理实时消息推送
"""
from flask_socketio import SocketIO, emit, join_room, leave_room
from flask import request
from core.auth import verify_token, verify_admin_token
from models import Message, Conversation
from extensions import db
import logging

logger = logging.getLogger(__name__)
socketio = SocketIO(cors_allowed_origins="*", logger=True, engineio_logger=True)


def init_socketio(app):
    """初始化SocketIO"""
    socketio.init_app(app, cors_allowed_origins="*")
    return socketio


@socketio.on('connect')
def handle_connect():
    """处理WebSocket连接"""
    token = request.args.get('token')
    if not token:
        logger.warning("WebSocket连接失败: 缺少token")
        return False
    
    try:
        # 先尝试解析为租户token
        data = verify_token(token)
        tenant_id = data.get('tenant_id')
        
        request.namespace.user_data = {
            'type': 'tenant',
            'tenant_id': tenant_id
        }
        
        join_room(f"tenant_{tenant_id}")
        logger.info(f"租户 {tenant_id} WebSocket连接成功")
        return True
        
    except Exception:
        try:
            # 尝试解析为管理员token
            data = verify_admin_token(token)
            admin_id = data.get('admin_id')
            
            request.namespace.user_data = {
                'type': 'admin',
                'admin_id': admin_id
            }
            
            join_room("admins")
            logger.info(f"管理员 {admin_id} WebSocket连接成功")
            return True
            
        except Exception as e:
            logger.warning(f"WebSocket连接失败: token无效 - {str(e)}")
            return False


@socketio.on('disconnect')
def handle_disconnect():
    """处理断开连接"""
    user_data = getattr(request.namespace, 'user_data', {})
    if user_data.get('type') == 'tenant':
        logger.info(f"租户 {user_data.get('tenant_id')} WebSocket断开")
    elif user_data.get('type') == 'admin':
        logger.info(f"管理员 {user_data.get('admin_id')} WebSocket断开")


@socketio.on('join_conversation')
def handle_join_conversation(data):
    """加入会话房间"""
    try:
        conversation_id = data.get('conversation_id')
        user_data = getattr(request.namespace, 'user_data', {})
        
        if not conversation_id:
            logger.warning("join_conversation: 缺少conversation_id")
            return
        
        # 安全转换conversation_id
        try:
            conv_id = int(conversation_id)
        except (ValueError, TypeError):
            logger.error(f"join_conversation: 无效的conversation_id格式: {conversation_id}")
            return
        
        # 验证会话存在
        conversation = Conversation.query.get(conv_id)
        if not conversation:
            logger.warning(f"join_conversation: 会话不存在 {conv_id}")
            return
        
        if user_data.get('type') == 'tenant':
            tenant_id = user_data.get('tenant_id')
            if conversation.tenant_id == tenant_id:
                join_room(f"conv_{conv_id}")
                logger.info(f"租户 {tenant_id} 加入会话 {conv_id}")
        elif user_data.get('type') == 'admin':
            join_room(f"conv_{conv_id}")
            logger.info(f"管理员 加入会话 {conv_id}")
            
    except Exception as e:
        logger.error(f"join_conversation 处理错误: {str(e)}")


@socketio.on('send_message')
def handle_send_message(data):
    """发送消息"""
    try:
        conversation_id = data.get('conversation_id')
        content = data.get('content')
        content_type = data.get('content_type', 'text')
        sender = data.get('sender')
        user_data = getattr(request.namespace, 'user_data', {})
        
        if not conversation_id or not content:
            logger.warning("send_message: 缺少必要参数")
            return
        
        # 安全转换conversation_id
        try:
            conv_id = int(conversation_id)
        except (ValueError, TypeError):
            logger.error(f"send_message: 无效的conversation_id格式: {conversation_id}")
            return
        
        direction = 'agent' if sender == 'agent' else 'user'
        sender_id = str(user_data.get('tenant_id')) if user_data.get('type') == 'tenant' else 'admin'
        
        message = Message(
            conversation_id=conv_id,
            direction=direction,
            sender_id=sender_id,
            sender_name=sender,
            content=content,
            content_type=content_type,
            status='sent'
        )
        
        db.session.add(message)
        
        conversation = Conversation.query.get(conv_id)
        if conversation:
            conversation.last_message = content
            conversation.last_message_time = message.created_at
            conversation.message_count += 1
        
        db.session.commit()
        
        emit('new_message', {
            'conversation_id': conv_id,
            'message': message.to_dict(),
            'sender': sender,
            'timestamp': message.created_at.isoformat()
        }, room=f"conv_{conv_id}")
        
    except Exception as e:
        logger.error(f"send_message 处理错误: {str(e)}")
        db.session.rollback()


@socketio.on('typing')
def handle_typing(data):
    """输入状态提示"""
    try:
        conversation_id = data.get('conversation_id')
        is_typing = data.get('is_typing', False)
        user_data = getattr(request.namespace, 'user_data', {})
        
        if not conversation_id:
            return
        
        # 安全转换conversation_id
        try:
            conv_id = int(conversation_id)
        except (ValueError, TypeError):
            logger.error(f"typing: 无效的conversation_id格式: {conversation_id}")
            return
        
        sender_name = '客服' if user_data.get('type') == 'admin' else '用户'
        
        emit('typing_status', {
            'conversation_id': conv_id,
            'is_typing': is_typing,
            'sender': sender_name
        }, room=f"conv_{conv_id}", include_self=False)
        
    except Exception as e:
        logger.error(f"typing 处理错误: {str(e)}")