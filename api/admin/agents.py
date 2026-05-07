from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from middleware.auth import require_admin
from services.agent_service import AgentService
from extensions import db
from models.agent import Agent
from models.tenant import Tenant
from models.message import WelcomeMessage

bp = Blueprint("admin_agents", __name__, url_prefix="/api/admin/agents")
agent_service = AgentService()


def success(data=None):
    return {
        "code": 0,
        "message": "success",
        "data": data if data is not None else {}
    }


def error(message, code=400):
    return {
        "code": code,
        "message": message
    }


def _get_agent_personal_welcomes(tenant_id, agent_id):
    """读取客服个人欢迎语列表（按排序）。"""
    return WelcomeMessage.query.filter_by(
        tenant_id=tenant_id,
        agent_id=agent_id,
        is_active=True
    ).order_by(WelcomeMessage.sort_order.asc(), WelcomeMessage.id.asc()).all()


def _pick_preferred_welcome(items):
    """优先文本欢迎语，若无文本则回退首条。"""
    if not items:
        return None

    for item in items:
        if item.message_type == "text" and item.content:
            return item

    return items[0]


# ===================================
# 1. 获取客服列表
# ===================================
@bp.route("", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Agents"],
    "summary": "获取客服列表"
})
def list_agents():
    """
    获取客服列表
    - admin 可以看到所有租户的客服
    - 可以通过 tenant_id 筛选
    """
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        tenant_id = request.args.get("tenant_id", type=int)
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
        current_app.logger.error(f"获取客服列表失败: {str(e)}")
        return error("get_agents_failed", 500)


# ===================================
# 2. 获取所有租户列表（用于下拉选择）
# ===================================
@bp.route("/tenants", methods=["GET"])
@require_admin
def list_tenants():
    """
    获取所有租户列表（用于客服创建时的下拉选择）
    """
    try:
        tenants = Tenant.query.filter_by(status=1).order_by(Tenant.id.desc()).all()
        # 确保始终返回数组，即使 tenants 为 None
        result = []
        for t in tenants:
            result.append({
                "id": t.id,
                "platform_name": t.platform_name,
                "platform_code": t.platform_code
            })
        return success(result)
    except Exception as e:
        current_app.logger.error(f"获取租户列表失败: {str(e)}")
        # 异常时也返回空数组，而不是 None
        return success([])


# ===================================
# 3. 创建客服
# ===================================
@bp.route("", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Agents"],
    "summary": "创建客服"
})
def create_agent():
    """
    创建新客服
    必填字段：tenant_id, username, password, nickname
    可选字段：ip_whitelist, avatar, welcome_message, max_concurrent, 
             gender, personality, style_tags, active_time_start, 
             active_time_end, priority
    """
    try:
        data = request.json or {}

        # 验证必填字段
        required_fields = ["tenant_id", "username", "password", "nickname"]
        for field in required_fields:
            if field not in data:
                return error(f"missing required field: {field}", 400)

        # 验证密码长度
        if len(data["password"]) < 6:
            return error("password must be at least 6 characters", 400)

        agent = agent_service.create_agent(data, created_by=g.admin_id)

        return success(agent.to_dict())

    except ValueError as e:
        current_app.logger.error(f"参数错误: {str(e)}")
        return error(str(e), 400)
    except Exception as e:
        current_app.logger.error(f"创建客服失败: {str(e)}")
        return error("create_agent_failed", 500)


# ===================================
# 4. 获取客服详情
# ===================================
@bp.route("/<int:agent_id>", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Agents"],
    "summary": "获取客服详情"
})
def get_agent(agent_id):
    """
    获取客服详情
    """
    try:
        agent = agent_service.get_agent(agent_id)

        if not agent:
            return error("agent_not_found", 404)

        agent_data = agent.to_dict()

        personal_welcomes = _get_agent_personal_welcomes(agent.tenant_id, agent.id)

        # 返回完整欢迎语列表（文本/图片/URL）供前端展示。
        agent_data["welcome_messages"] = [
            {
                "id": item.id,
                "content": item.content,
                "message_type": item.message_type,
                "trigger_type": item.trigger_type,
                "sort_order": item.sort_order,
                "is_active": item.is_active,
            }
            for item in personal_welcomes
        ]

        # 兼容旧字段：详情展示仍给一个默认欢迎语文案。
        personal_welcome = _pick_preferred_welcome(personal_welcomes)
        if personal_welcome and personal_welcome.content:
            agent_data["welcome_message"] = personal_welcome.content

        return success(agent_data)

    except Exception as e:
        current_app.logger.error(f"获取客服详情失败: {str(e)}")
        return error("get_agent_failed", 500)


# ===================================
# 5. 更新客服
# ===================================
@bp.route("/<int:agent_id>", methods=["PUT"])
@require_admin
@swag_from({
    "tags": ["Admin Agents"],
    "summary": "更新客服"
})
def update_agent(agent_id):
    """
    更新客服信息
    可更新字段：nickname, ip_whitelist, avatar, welcome_message,
              max_concurrent, gender, personality, style_tags,
              active_time_start, active_time_end, priority, status
    """
    try:
        data = request.json or {}

        # 检查客服是否存在
        agent = agent_service.get_agent(agent_id)
        if not agent:
            return error("agent_not_found", 404)

        # 不允许修改租户归属
        if "tenant_id" in data:
            del data["tenant_id"]
        if "username" in data:
            del data["username"]

        updated_agent = agent_service.update_agent(agent_id, data)

        return success(updated_agent.to_dict())

    except Exception as e:
        current_app.logger.error(f"更新客服失败: {str(e)}")
        return error("update_agent_failed", 500)


# ===================================
# 6. 删除客服
# ===================================
@bp.route("/<int:agent_id>", methods=["DELETE"])
@require_admin
@swag_from({
    "tags": ["Admin Agents"],
    "summary": "删除客服"
})
def delete_agent(agent_id):
    """
    删除客服
    """
    try:
        agent = agent_service.get_agent(agent_id)
        if not agent:
            return error("agent_not_found", 404)

        agent_service.delete_agent(agent_id)

        return success({"deleted": True})

    except Exception as e:
        current_app.logger.error(f"删除客服失败: {str(e)}")
        return error("delete_agent_failed", 500)


# ===================================
# 7. 更新客服状态
# ===================================
@bp.route("/<int:agent_id>/status", methods=["PATCH"])
@require_admin
@swag_from({
    "tags": ["Admin Agents"],
    "summary": "更新客服状态"
})
def update_agent_status(agent_id):
    """
    更新客服状态
    状态值：1=在线, 2=忙碌, 3=离线, 4=禁用
    """
    try:
        agent = agent_service.get_agent(agent_id)
        if not agent:
            return error("agent_not_found", 404)

        data = request.json or {}
        status = data.get("status")

        if status not in [1, 2, 3, 4]:
            return error("invalid_status", 400)

        updated_agent = agent_service.update_status(agent_id, status)

        return success(updated_agent.to_dict())

    except Exception as e:
        current_app.logger.error(f"更新客服状态失败: {str(e)}")
        return error("update_status_failed", 500)


# ===================================
# 8. 批量删除客服
# ===================================
@bp.route("/batch/delete", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Agents"],
    "summary": "批量删除客服"
})
def batch_delete():
    """
    批量删除客服
    """
    try:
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
                if agent:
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
        current_app.logger.error(f"批量删除客服失败: {str(e)}")
        return error("batch_delete_failed", 500)