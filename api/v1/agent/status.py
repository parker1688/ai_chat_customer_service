# api/v1/agent/status.py
"""
客服状态API - 用于检查客服在线状态和负载
"""
from flask import Blueprint, jsonify, g, request
from datetime import datetime

from middleware.agent_auth import require_agent
from services.agent_service import AgentService
from models import Conversation
from extensions import db

bp = Blueprint("agent_status", __name__)
agent_service = AgentService()


def infer_message_type(content):
    value = (content or "").strip()
    lower = value.lower()

    # 本地文件插入后会是 data:image/...;base64,xxxx
    if lower.startswith("data:image/"):
        return "image"

    if lower.startswith("http://") or lower.startswith("https://"):
        import re
        if re.search(r"(\.png|\.jpg|\.jpeg|\.gif|\.webp|\.svg|\.bmp)(\?.*)?$", value, re.IGNORECASE):
            return "image"
        return "url"

    return "text"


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


@bp.route("/check", methods=["GET"])
@require_agent
def check_status():
    """
    检查当前客服状态
    - 需要客服认证（Bearer Token）
    - 返回客服的实时状态和负载信息
    """
    try:
        agent_id = g.agent_id
        tenant_id = g.tenant_id
        
        agent = agent_service.get_agent(agent_id)
        if not agent:
            return error("agent not found", 404)
        
        # 获取当前活跃会话数
        active_count = Conversation.query.filter_by(
            tenant_id=tenant_id,
            agent_id=agent_id,
            status='active'
        ).count()
        
        # 获取等待中的会话数
        pending_count = Conversation.query.filter_by(
            tenant_id=tenant_id,
            agent_id=agent_id,
            status='pending'
        ).count()
        
        # 更新当前接待数
        agent.current_concurrent = active_count
        db.session.commit()
        
        return success({
            "agent_id": agent.id,
            "username": agent.username,
            "nickname": agent.nickname,
            "status": agent.status,
            "status_text": agent.get_status_text(),
            "current_concurrent": active_count,
            "max_concurrent": agent.max_concurrent,
            "pending_count": pending_count,
            "load_ratio": active_count / agent.max_concurrent if agent.max_concurrent > 0 else 0,
            "can_accept": active_count < agent.max_concurrent,
            "last_login": agent.last_login.isoformat() if agent.last_login else None,
            "last_used": agent.last_used.isoformat() if agent.last_used else None
        })
        
    except Exception as e:
        return error(str(e), 500)


@bp.route("/tenant/available", methods=["GET"])
@require_agent
def get_tenant_available_agents():
    """
    获取租户下所有可用客服（管理员用）
    - 需要客服认证（Bearer Token）
    - 返回租户下所有在线且有容量的客服
    """
    try:
        tenant_id = g.tenant_id
        
        available = agent_service.get_available_agents(tenant_id)
        
        return success({
            "total": len(available),
            "agents": [{
                "id": item['agent'].id,
                "username": item['agent'].username,
                "nickname": item['agent'].nickname,
                "avatar": item['agent'].avatar,
                "current_load": item['current_load'],
                "max_load": item['max_load'],
                "load_ratio": item['load_ratio'],
                "priority": item['agent'].priority,
                "style_tags": item['agent'].style_tags
            } for item in available]
        })
        
    except Exception as e:
        return error(str(e), 500)


@bp.route("/tenant/stats", methods=["GET"])
@require_agent
def get_tenant_agent_stats():
    """
    获取租户客服统计
    - 需要客服认证（Bearer Token）
    - 返回租户下所有客服的统计信息
    """
    try:
        tenant_id = g.tenant_id
        
        # 所有客服
        all_agents = agent_service.get_agents(tenant_id=tenant_id).items
        
        stats = {
            "total": len(all_agents),
            "online": 0,
            "busy": 0,
            "offline": 0,
            "disabled": 0,
            "available_capacity": 0,
            "total_capacity": 0,
            "current_load": 0
        }
        
        for agent in all_agents:
            # 状态统计
            if agent.status == 1:
                stats["online"] += 1
            elif agent.status == 2:
                stats["busy"] += 1
            elif agent.status == 3:
                stats["offline"] += 1
            elif agent.status == 4:
                stats["disabled"] += 1
            
            # 容量统计
            active_count = Conversation.query.filter_by(
                tenant_id=tenant_id,
                agent_id=agent.id,
                status='active'
            ).count()
            
            stats["total_capacity"] += agent.max_concurrent
            stats["current_load"] += active_count
            if active_count < agent.max_concurrent:
                stats["available_capacity"] += (agent.max_concurrent - active_count)
        
        return success(stats)
        
    except Exception as e:
        return error(str(e), 500)


@bp.route("/update", methods=["POST"])
@require_agent
def update_status():
    """
    客服手动更新状态
    - 需要客服认证（Bearer Token）
    - 可更新为：在线(1)、忙碌(2)、离线(3)
    """
    try:
        agent_id = g.agent_id
        data = request.json or {}
        
        new_status = data.get("status")
        if new_status not in [1, 2, 3]:
            return error("invalid status, must be 1(online), 2(busy), 3(offline)", 400)
        
        agent = agent_service.update_status(agent_id, new_status)
        if not agent:
            return error("agent not found", 404)
        
        return success({
            "agent_id": agent.id,
            "status": agent.status,
            "status_text": agent.get_status_text()
        })

    except Exception as e:
        return error(str(e), 500)


# ==========================================
# 客服个人资料 (Profile)
# ==========================================
@bp.route("/profile", methods=["GET"])
@require_agent
def get_profile():
    """获取当前客服的个人资料"""
    try:
        from models import Agent
        agent = db.session.get(Agent, g.agent_id)
        if not agent:
            return error("agent not found", 404)
        return success({
            "id": agent.id,
            "username": agent.username,
            "nickname": agent.nickname,
            "avatar": agent.avatar,
            "status": agent.status,
            "status_text": agent.get_status_text(),
            "welcome_message": agent.welcome_message
        })
    except Exception as e:
        return error(str(e), 500)


@bp.route("/profile", methods=["PUT"])
@require_agent
def update_profile():
    """更新当前客服的个人资料（昵称、头像、在线状态）"""
    try:
        from models import Agent
        agent = db.session.get(Agent, g.agent_id)
        if not agent:
            return error("agent not found", 404)
        data = request.json or {}
        if "nickname" in data and str(data["nickname"]).strip():
            agent.nickname = str(data["nickname"]).strip()[:64]
        if "avatar" in data:
            agent.avatar = data["avatar"]
        if "status" in data and int(data["status"]) in [1, 2, 3]:
            agent.status = int(data["status"])
        db.session.commit()
        return success({
            "id": agent.id,
            "nickname": agent.nickname,
            "avatar": agent.avatar,
            "status": agent.status,
            "status_text": agent.get_status_text()
        })
    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


# ==========================================
# 客服欢迎语管理 (Welcome Messages)
# ==========================================
@bp.route("/welcome", methods=["GET"])
@require_agent
def list_welcome():
    """获取当前客服的欢迎语列表"""
    try:
        from models.message import WelcomeMessage
        items = WelcomeMessage.query.filter_by(
            tenant_id=g.tenant_id,
            agent_id=g.agent_id,
            is_active=True
        ).order_by(WelcomeMessage.sort_order.asc()).all()
        return success([w.to_dict() for w in items])
    except Exception as e:
        return error(str(e), 500)


@bp.route("/welcome", methods=["POST"])
@require_agent
def create_welcome():
    """新增欢迎语（支持 text / image / url 三种类型）"""
    try:
        from models.message import WelcomeMessage
        data = request.json or {}
        content = str(data.get("content", "")).strip()
        message_type = data.get("message_type")
        if not content:
            return error("content is required", 400)
        if not message_type:
            message_type = infer_message_type(content)
        if message_type not in ("text", "image", "url"):
            return error("message_type must be text/image/url", 400)
        max_order = db.session.query(db.func.max(WelcomeMessage.sort_order)).filter_by(
            tenant_id=g.tenant_id, agent_id=g.agent_id
        ).scalar() or 0
        w = WelcomeMessage(
            tenant_id=g.tenant_id,
            agent_id=g.agent_id,
            content=content,
            message_type=message_type,
            trigger_type="always",
            sort_order=max_order + 1,
            is_active=True
        )
        db.session.add(w)
        db.session.commit()
        return success(w.to_dict())
    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


@bp.route("/welcome/<int:wid>", methods=["PUT"])
@require_agent
def update_welcome(wid):
    """更新欢迎语"""
    try:
        from models.message import WelcomeMessage
        w = WelcomeMessage.query.filter_by(id=wid, agent_id=g.agent_id).first()
        if not w:
            return error("not found", 404)
        data = request.json or {}
        if "content" in data:
            w.content = str(data["content"]).strip()
            if not data.get("message_type"):
                w.message_type = infer_message_type(w.content)
        if "message_type" in data and data["message_type"] in ("text", "image", "url"):
            w.message_type = data["message_type"]
        if "sort_order" in data:
            w.sort_order = int(data["sort_order"])
        db.session.commit()
        return success(w.to_dict())
    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)


@bp.route("/welcome/<int:wid>", methods=["DELETE"])
@require_agent
def delete_welcome(wid):
    """删除欢迎语"""
    try:
        from models.message import WelcomeMessage
        w = WelcomeMessage.query.filter_by(id=wid, agent_id=g.agent_id).first()
        if not w:
            return error("not found", 404)
        db.session.delete(w)
        db.session.commit()
        return success({"deleted": True})
    except Exception as e:
        db.session.rollback()
        return error(str(e), 500)