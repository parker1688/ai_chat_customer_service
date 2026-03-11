"""
租户客服管理API
租户只能管理自己租户下的客服
"""
from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from middleware.auth import require_auth
from services.agent_service import AgentService
from extensions import db

bp = Blueprint("tenant_agents", __name__, url_prefix="/api/v1/tenant/agents")
agent_service = AgentService()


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
@require_auth
@swag_from({
    "tags": ["Tenant Agents"],
    "summary": "获取租户自己的客服列表"
})
def list_agents():
    """
    获取租户自己的客服列表
    租户只能看到自己租户下的客服
    """
    try:
        tenant_id = g.tenant_id
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        status = request.args.get("status", type=int)
        search = request.args.get("search")

        pagination = agent_service.get_agents(
            tenant_id=tenant_id,
            status=status,
            search=search,
            page=page,
            per_page=per_page
        )

        return success({
            "items": [agent.to_dict() for agent in pagination.items],
            "total": pagination.total,
            "page": page,
            "per_page": per_page,
            "pages": pagination.pages
        })

    except Exception as e:
        current_app.logger.error(f"获取租户客服列表失败: {str(e)}")
        return error("get_agents_failed", 500)


@bp.route("/<int:agent_id>", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Agents"],
    "summary": "获取租户客服详情"
})
def get_agent(agent_id):
    """
    获取租户客服详情
    只能查看自己租户下的客服
    """
    try:
        tenant_id = g.tenant_id
        agent = agent_service.get_agent(agent_id)

        if not agent or agent.tenant_id != tenant_id:
            return error("agent_not_found", 404)

        return success(agent.to_dict())

    except Exception as e:
        current_app.logger.error(f"获取租户客服详情失败: {str(e)}")
        return error("get_agent_failed", 500)


@bp.route("", methods=["POST"])
@require_auth
@swag_from({
    "tags": ["Tenant Agents"],
    "summary": "创建租户客服"
})
def create_agent():
    """
    创建租户自己的客服
    必填字段：username, password, nickname
    可选字段：ip_whitelist, avatar, welcome_message, max_concurrent, 
             gender, personality, style_tags, active_time_start, 
             active_time_end, priority
    """
    try:
        tenant_id = g.tenant_id
        data = request.json or {}

        # 验证必填字段
        required_fields = ["username", "password", "nickname"]
        for field in required_fields:
            if field not in data:
                return error(f"missing required field: {field}", 400)

        # 验证密码长度
        if len(data["password"]) < 6:
            return error("password must be at least 6 characters", 400)

        # 检查用户名是否已存在（同租户内）
        from models import Agent
        existing = Agent.query.filter_by(
            tenant_id=tenant_id,
            username=data["username"]
        ).first()
        if existing:
            return error("username already exists", 400)

        # 添加租户ID
        data["tenant_id"] = tenant_id

        agent = agent_service.create_agent(data, created_by=0)  # 租户创建，created_by设为0

        return success(agent.to_dict())

    except ValueError as e:
        current_app.logger.error(f"参数错误: {str(e)}")
        return error(str(e), 400)
    except Exception as e:
        current_app.logger.error(f"创建租户客服失败: {str(e)}")
        return error("create_agent_failed", 500)


@bp.route("/<int:agent_id>", methods=["PUT"])
@require_auth
@swag_from({
    "tags": ["Tenant Agents"],
    "summary": "更新租户客服"
})
def update_agent(agent_id):
    """
    更新租户自己的客服信息
    可更新字段：nickname, ip_whitelist, avatar, welcome_message,
              max_concurrent, gender, personality, style_tags,
              active_time_start, active_time_end, priority
    """
    try:
        tenant_id = g.tenant_id
        data = request.json or {}

        # 检查客服是否存在且属于该租户
        agent = agent_service.get_agent(agent_id)
        if not agent or agent.tenant_id != tenant_id:
            return error("agent_not_found", 404)

        # 不允许修改租户归属和用户名
        if "tenant_id" in data:
            del data["tenant_id"]
        if "username" in data:
            del data["username"]

        updated_agent = agent_service.update_agent(agent_id, data)

        return success(updated_agent.to_dict())

    except Exception as e:
        current_app.logger.error(f"更新租户客服失败: {str(e)}")
        return error("update_agent_failed", 500)


@bp.route("/<int:agent_id>", methods=["DELETE"])
@require_auth
@swag_from({
    "tags": ["Tenant Agents"],
    "summary": "删除租户客服"
})
def delete_agent(agent_id):
    """
    删除租户自己的客服
    """
    try:
        tenant_id = g.tenant_id

        # 检查客服是否存在且属于该租户
        agent = agent_service.get_agent(agent_id)
        if not agent or agent.tenant_id != tenant_id:
            return error("agent_not_found", 404)

        agent_service.delete_agent(agent_id)

        return success({"deleted": True})

    except Exception as e:
        current_app.logger.error(f"删除租户客服失败: {str(e)}")
        return error("delete_agent_failed", 500)


@bp.route("/<int:agent_id>/status", methods=["PATCH"])
@require_auth
@swag_from({
    "tags": ["Tenant Agents"],
    "summary": "更新租户客服状态"
})
def update_agent_status(agent_id):
    """
    更新租户自己的客服状态
    状态值：1=在线, 2=忙碌, 3=离线, 4=禁用
    """
    try:
        tenant_id = g.tenant_id

        # 检查客服是否存在且属于该租户
        agent = agent_service.get_agent(agent_id)
        if not agent or agent.tenant_id != tenant_id:
            return error("agent_not_found", 404)

        data = request.json or {}
        status = data.get("status")

        if status not in [1, 2, 3, 4]:
            return error("invalid_status", 400)

        updated_agent = agent_service.update_status(agent_id, status)

        return success(updated_agent.to_dict())

    except Exception as e:
        current_app.logger.error(f"更新租户客服状态失败: {str(e)}")
        return error("update_status_failed", 500)


@bp.route("/batch/delete", methods=["POST"])
@require_auth
@swag_from({
    "tags": ["Tenant Agents"],
    "summary": "批量删除租户客服"
})
def batch_delete():
    """
    批量删除租户自己的客服
    """
    try:
        tenant_id = g.tenant_id
        ids = request.json.get("agent_ids", [])

        if not ids:
            return error("agent_ids is required", 400)

        if len(ids) > 100:
            return error("too many agent_ids, max 100", 400)

        success_count = 0
        failed_ids = []

        for agent_id in ids:
            try:
                agent = agent_service.get_agent(agent_id)
                if agent and agent.tenant_id == tenant_id:
                    agent_service.delete_agent(agent_id)
                    success_count += 1
                else:
                    failed_ids.append(agent_id)
            except Exception as e:
                failed_ids.append(agent_id)
                current_app.logger.error(f"批量删除客服 {agent_id} 失败: {str(e)}")

        return success({
            "success_count": success_count,
            "failed_ids": failed_ids,
            "total": len(ids)
        })

    except Exception as e:
        current_app.logger.error(f"批量删除租户客服失败: {str(e)}")
        return error("batch_delete_failed", 500)