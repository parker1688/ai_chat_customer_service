"""
租户用户管理API
租户只能管理自己租户下的用户
"""
from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from middleware.auth import require_auth
from services.user_service import UserService
from extensions import db

bp = Blueprint("tenant_users", __name__, url_prefix="/api/v1/tenant/users")
user_service = UserService()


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
    "tags": ["Tenant Users"],
    "summary": "获取租户自己的用户列表"
})
def list_users():
    """
    获取租户自己的用户列表
    租户只能看到自己租户下的用户
    """
    try:
        tenant_id = g.tenant_id  # 从token获取租户ID
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        search = request.args.get("search")
        status = request.args.get("status")
        level = request.args.get("level")
        tags = request.args.get("tags")
        sort_by = request.args.get("sort_by", "last_seen")
        sort_order = request.args.get("sort_order", "desc")

        # 参数验证
        if page < 1:
            return error("page must be greater than 0", 400)
        if per_page < 1 or per_page > 100:
            return error("per_page must be between 1 and 100", 400)

        result = user_service.get_users(
            tenant_id=tenant_id,
            search=search,
            status=status,
            level=level,
            tags=tags,
            page=page,
            per_page=per_page,
            sort_by=sort_by,
            sort_order=sort_order
        )

        return success(result)

    except Exception as e:
        current_app.logger.error(f"获取租户用户列表失败: {str(e)}")
        return error("get_users_failed", 500)


@bp.route("/<int:user_id>", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "获取租户用户详情"
})
def get_user(user_id):
    """
    获取租户用户详情
    只能查看自己租户下的用户
    """
    try:
        tenant_id = g.tenant_id
        user = user_service.get_user(user_id)

        if not user or user.tenant_id != tenant_id:
            return error("user_not_found", 404)

        return success(user.to_dict())

    except Exception as e:
        current_app.logger.error(f"获取租户用户详情失败: {str(e)}")
        return error("get_user_failed", 500)


@bp.route("/<int:user_id>", methods=["PUT"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "更新租户用户信息"
})
def update_user(user_id):
    """
    更新租户用户信息
    只能更新自己租户下的用户
    """
    try:
        tenant_id = g.tenant_id
        data = request.json or {}
        
        # 检查用户是否存在且属于该租户
        user = user_service.get_user(user_id)
        if not user or user.tenant_id != tenant_id:
            return error("user_not_found", 404)
        
        # 只允许更新部分字段
        allowed_fields = ['nickname', 'email', 'phone', 'game_id', 'game_level', 'game_server']
        filtered_data = {k: v for k, v in data.items() if k in allowed_fields}
        
        updated_user = user_service.update_user(user_id, filtered_data)

        return success(updated_user.to_dict())

    except Exception as e:
        current_app.logger.error(f"更新租户用户失败: {str(e)}")
        return error("update_user_failed", 500)


@bp.route("/<int:user_id>/tags", methods=["POST"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "添加用户标签"
})
def add_user_tag(user_id):
    """
    给租户自己的用户添加标签
    """
    try:
        tenant_id = g.tenant_id
        data = request.json or {}
        tag = data.get("tag")

        if not tag:
            return error("tag is required", 400)

        # 检查用户是否存在且属于该租户
        user = user_service.get_user(user_id)
        if not user or user.tenant_id != tenant_id:
            return error("user_not_found", 404)

        success = user_service.add_tag(user_id, tag)

        if not success:
            return error("add_tag_failed", 500)

        user = user_service.get_user(user_id)
        return success({"tags": user.tags})

    except Exception as e:
        current_app.logger.error(f"添加标签失败: {str(e)}")
        return error("add_tag_failed", 500)


@bp.route("/<int:user_id>/tags/<tag>", methods=["DELETE"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "移除用户标签"
})
def remove_user_tag(user_id, tag):
    """
    移除租户自己的用户标签
    """
    try:
        tenant_id = g.tenant_id
        
        # 检查用户是否存在且属于该租户
        user = user_service.get_user(user_id)
        if not user or user.tenant_id != tenant_id:
            return error("user_not_found", 404)

        success = user_service.remove_tag(user_id, tag)

        if not success:
            return error("remove_tag_failed", 500)

        user = user_service.get_user(user_id)
        return success({"tags": user.tags})

    except Exception as e:
        current_app.logger.error(f"移除标签失败: {str(e)}")
        return error("remove_tag_failed", 500)


@bp.route("/stats", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "获取租户用户统计"
})
def get_user_stats():
    """
    获取租户自己的用户统计信息
    """
    try:
        tenant_id = g.tenant_id
        days = int(request.args.get("days", 30))

        stats = user_service.get_user_stats(tenant_id, days)

        return success(stats)

    except Exception as e:
        current_app.logger.error(f"获取租户用户统计失败: {str(e)}")
        return error("get_user_stats_failed", 500)


@bp.route("/tags/stats", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "获取租户标签统计"
})
def get_tags_stats():
    """
    获取租户自己所有标签的统计
    """
    try:
        tenant_id = g.tenant_id

        stats = user_service.get_tags_stats(tenant_id)

        return success(stats)

    except Exception as e:
        current_app.logger.error(f"获取租户标签统计失败: {str(e)}")
        return error("get_tags_stats_failed", 500)


@bp.route("/search", methods=["GET"])
@require_auth
@swag_from({
    "tags": ["Tenant Users"],
    "summary": "搜索租户用户"
})
def search_users():
    """
    搜索租户自己的用户（用于下拉选择器）
    """
    try:
        tenant_id = g.tenant_id
        keyword = request.args.get("keyword", "")

        from models.user import User
        from sqlalchemy import or_

        users = User.query.filter(
            User.tenant_id == tenant_id,
            or_(
                User.user_id.ilike(f"%{keyword}%"),
                User.nickname.ilike(f"%{keyword}%"),
                User.email.ilike(f"%{keyword}%"),
                User.phone.ilike(f"%{keyword}%")
            )
        ).limit(20).all()

        return success([{
            "id": u.id,
            "user_id": u.user_id,
            "nickname": u.nickname,
            "avatar": u.avatar
        } for u in users])

    except Exception as e:
        current_app.logger.error(f"搜索租户用户失败: {str(e)}")
        return error("search_users_failed", 500)