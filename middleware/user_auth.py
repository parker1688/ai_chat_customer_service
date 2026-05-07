"""
用户认证中间件
验证用户API Key和对话Token
"""
from functools import wraps
from flask import request, jsonify, g
from models import User, UserToken, Conversation
from extensions import db


def verify_user_api(f):
    """
    验证用户API Key（24小时有效期）
    用于用户初始化会话等操作
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        api_key = request.headers.get('X-User-API-Key')
        
        if not api_key:
            return jsonify({
                "code": 401,
                "message": "Missing user API key"
            }), 401
        
        # 查找用户
        user = User.query.filter_by(api_key=api_key).first()
        
        if not user:
            return jsonify({
                "code": 401,
                "message": "Invalid user API key"
            }), 401
        
        # 检查API Key是否过期
        if not user.verify_api_key(api_key):
            # API Key过期，但用户活跃时可以自动续期
            if user.can_extend_api_key():
                user.extend_api_key()
                db.session.commit()
            else:
                return jsonify({
                    "code": 401,
                    "message": "User API key expired, please re-initialize",
                    "require_reinit": True
                }), 401
        
        # 检查用户状态
        if user.status != 'active':
            return jsonify({
                "code": 403,
                "message": "User is blocked"
            }), 403
        
        # 存入全局
        g.user = user
        g.user_id = user.id
        g.tenant_id = user.tenant_id
        
        return f(*args, **kwargs)
    
    return decorated


def verify_conversation_token(f):
    """
    验证对话Token（后端统一判定：滑动过期 + 绝对过期）
    用于发送消息等会话内操作
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('X-Conversation-Token')

        # 兼容 query/body 传 token，避免运算符优先级导致 query token 被忽略。
        if not token:
            token = request.args.get('token')
        if not token and request.is_json:
            payload = request.get_json(silent=True) or {}
            token = payload.get('token')
        
        if not token:
            return jsonify({
                "code": 401,
                "message": "Missing conversation token"
            }), 401
        
        # 查找token
        user_token = UserToken.query.filter_by(token=token).first()
        
        if not user_token:
            return jsonify({
                "code": 401,
                "message": "Invalid conversation token"
            }), 401
        
        # 检查token是否有效
        if not user_token.is_valid():
            # token 已过期，后端即时回写会话状态，避免管理端仍显示进行中。
            conversation = db.session.get(Conversation, user_token.conversation_id)
            if conversation and conversation.status == 'active':
                conversation.status = 'offline'
                db.session.commit()
            return jsonify({
                "code": 401,
                "message": "Conversation token expired",
                "need_refresh": True
            }), 401
        
        # 获取用户信息
        user = user_token.user
        
        # 检查用户状态
        if user.status != 'active':
            return jsonify({
                "code": 403,
                "message": "User is blocked"
            }), 403
        
        # 记录使用
        user_token.use(request.remote_addr)
        
        # 更新用户活动时间
        user.update_activity()
        
        # 存入全局
        g.user = user
        g.user_id = user.id
        g.tenant_id = user.tenant_id
        g.conversation_id = user_token.conversation_id
        g.user_token = user_token
        
        return f(*args, **kwargs)
    
    return decorated


def optional_user_auth(f):
    """
    可选的用户认证（有token就验证，没有也可以继续）
    用于一些公共接口
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('X-Conversation-Token')
        
        if token:
            user_token = UserToken.query.filter_by(token=token).first()
            if user_token and user_token.is_valid():
                g.user = user_token.user
                g.user_id = user_token.user.id
                g.tenant_id = user_token.user.tenant_id
                g.conversation_id = user_token.conversation_id
                g.user_token = user_token
        
        return f(*args, **kwargs)
    
    return decorated