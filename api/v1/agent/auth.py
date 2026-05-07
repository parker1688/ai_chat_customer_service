# api/v1/agent/auth.py
"""
客服认证API
处理客服登录、信息获取、登出等
"""
from flask import Blueprint, request, jsonify, g
from datetime import datetime, timedelta
import jwt

from middleware.agent_auth import require_agent
from services.agent_service import AgentService
from extensions import db
from config import Config

bp = Blueprint("agent_auth", __name__)
agent_service = AgentService()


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


@bp.route("/login", methods=["POST"])
def login():
    """客服登录"""
    try:
        data = request.json or {}
        username = data.get("username")
        password = data.get("password")

        if not username or not password:
            return error("username and password required", 400)

        # 验证客服
        agent = agent_service.get_agent_by_username(username)
        
        if not agent or not agent.check_password(password):
            return error("invalid credentials", 401)

        if agent.status == 4:  # 4=禁用
            return error("agent is disabled", 403)

        # 生成 token
        token = jwt.encode({
            'agent_id': agent.id,
            'tenant_id': agent.tenant_id,
            'username': agent.username,
            'type': 'agent',
            'exp': datetime.utcnow() + timedelta(hours=12)
        }, Config.JWT_SECRET_KEY, algorithm='HS256')

        # 更新最后登录时间
        agent.last_login = datetime.utcnow()
        agent.status = 1  # 1=在线
        db.session.commit()

        return success({
            "token": token,
            "agent": {
                "id": agent.id,
                "username": agent.username,
                "nickname": agent.nickname,
                "avatar": agent.avatar,
                "tenant_id": agent.tenant_id,
                "tenant_name": agent.tenant.platform_name if agent.tenant else None,
                "status": agent.status,
                "status_text": agent.get_status_text(),
                "max_concurrent": agent.max_concurrent,
                "current_concurrent": agent.current_concurrent,
                "welcome_message": agent.welcome_message,
                "last_login": agent.last_login.isoformat() if agent.last_login else None
            }
        })

    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


@bp.route("/info", methods=["GET"])
@require_agent
def get_info():
    """获取当前客服信息"""
    try:
        agent_id = g.agent_id
        agent = agent_service.get_agent(agent_id)
        
        if not agent:
            return error("agent not found", 404)

        return success({
            "id": agent.id,
            "username": agent.username,
            "nickname": agent.nickname,
            "avatar": agent.avatar,
            "tenant_id": agent.tenant_id,
            "tenant_name": agent.tenant.platform_name if agent.tenant else None,
            "status": agent.status,
            "status_text": agent.get_status_text(),
            "max_concurrent": agent.max_concurrent,
            "current_concurrent": agent.current_concurrent,
            "welcome_message": agent.welcome_message,
            "last_login": agent.last_login.isoformat() if agent.last_login else None
        })

    except Exception as e:
        return error(str(e), 500)


@bp.route("/logout", methods=["POST"])
@require_agent
def logout():
    """客服登出"""
    try:
        agent_id = g.agent_id
        agent = agent_service.get_agent(agent_id)
        
        if agent:
            agent.status = 3  # 3=离线
            db.session.commit()

        return success({"logout": True})

    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


@bp.route("/change-password", methods=["POST"])
@require_agent
def change_password():
    """修改密码"""
    try:
        agent_id = g.agent_id
        data = request.json or {}
        
        old_password = data.get("old_password")
        new_password = data.get("new_password")
        
        if not old_password or not new_password:
            return error("old_password and new_password required", 400)
        
        agent = agent_service.get_agent(agent_id)
        
        if not agent:
            return error("agent not found", 404)
        
        if not agent.check_password(old_password):
            return error("old password is incorrect", 401)
        
        agent.set_password(new_password)
        db.session.commit()
        
        return success({"message": "password updated successfully"})

    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


@bp.route("/verify", methods=["GET"])
@require_agent
def verify_token():
    """验证Token状态"""
    try:
        agent_id = g.agent_id
        agent = agent_service.get_agent(agent_id)
        
        if not agent:
            return error("agent not found", 404)

        return success({
            "valid": True,
            "agent_id": agent.id,
            "tenant_id": agent.tenant_id,
            "username": agent.username
        })

    except Exception as e:
        return error(str(e), 500)