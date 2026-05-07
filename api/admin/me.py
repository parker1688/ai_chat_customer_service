# api/admin/me.py
from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from middleware.auth import require_admin
from models.admin import Admin
from extensions import db
from werkzeug.security import generate_password_hash, check_password_hash
import traceback
import sys

bp = Blueprint("admin_me", __name__, url_prefix="/api/admin/me")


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


# ===================================
# 权限函数移到所有路由之前
# ===================================
def get_admin_permissions(role):
    """
    根据角色获取权限列表
    """
    # 超级管理员权限
    super_admin_permissions = [
        # 用户管理
        "user:read", "user:update", "user:delete",
        "tenant:create", "tenant:read", "tenant:update", "tenant:delete",
        "tenant:freeze", "tenant:unfreeze",
        "agent:create", "agent:read", "agent:update", "agent:delete",
        "knowledge:create", "knowledge:read", "knowledge:update", "knowledge:delete",
        "conversation:read", "conversation:delete",
        "stats:read", "stats:export",
        "billing:read", "billing:manage",
        "admin:create", "admin:read", "admin:update", "admin:delete",
        "system:configure",
        # 角色权限
        "role:read", "role:create", "role:update", "role:delete",
        "role:assign-permissions",
        # 权限管理
        "permission:read", "permission:assign"
    ]
    
    # 业务管理员权限
    business_permissions = [
        "user:read", "user:update",
        "tenant:read", "tenant:update",
        "agent:create", "agent:read", "agent:update", "agent:delete",
        "knowledge:create", "knowledge:read", "knowledge:update", "knowledge:delete",
        "conversation:read",
        "stats:read",
        "billing:read",
        "role:read"
    ]
    
    # 普通管理员权限
    normal_permissions = [
        "user:read",
        "agent:read", "agent:update",
        "knowledge:read", "knowledge:update",
        "conversation:read",
        "stats:read",
        "role:read"
    ]
    
    if role == "super_admin":
        return super_admin_permissions
    elif role == "business":
        return business_permissions
    else:
        return normal_permissions


@bp.route("/me", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Auth"],
    "summary": "获取当前管理员信息"
})
def get_current_admin():
    """
    获取当前登录管理员的信息
    """
    try:
        # 检查 g 对象是否有 admin_id
        if not hasattr(g, 'admin_id'):
            return error("unauthorized", 401)
            
        admin_id = g.admin_id
        
        if not admin_id:
            return error("invalid_admin_id", 401)
        
        # 查询数据库
        admin = db.session.get(Admin, admin_id)
        
        if not admin:
            return error("admin_not_found", 404)

        # 获取管理员权限
        permissions = get_admin_permissions(admin.role)

        # 构建返回数据 - 使用 getattr 避免字段不存在
        result = {
            "id": admin.id,
            "username": admin.username,
            "role": admin.role,
            "avatar": getattr(admin, 'avatar', None),
            "email": admin.email,
            "phone": admin.phone,
            "last_login": admin.last_login.isoformat() if admin.last_login else None,
            "permissions": permissions,
            "created_at": admin.created_at.isoformat() if admin.created_at else None
        }
        
        return success(result)

    except AttributeError as e:
        current_app.logger.error(f"获取管理员信息属性错误: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("get_admin_info_failed", 500)
        
    except Exception as e:
        current_app.logger.error(f"获取管理员信息失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("get_admin_info_failed", 500)


@bp.route("/me", methods=["PUT"])
@require_admin
@swag_from({
    "tags": ["Admin Auth"],
    "summary": "更新当前管理员信息"
})
def update_current_admin():
    """
    更新当前管理员信息
    """
    try:
        admin_id = g.admin_id
        admin = db.session.get(Admin, admin_id)
        
        if not admin:
            return error("admin_not_found", 404)

        data = request.json or {}

        # 允许更新的字段
        updatable_fields = ["avatar", "email", "phone"]
        for field in updatable_fields:
            if field in data:
                setattr(admin, field, data[field])

        admin.updated_at = db.func.now()
        db.session.commit()

        return success({
            "id": admin.id,
            "username": admin.username,
            "role": admin.role,
            "avatar": getattr(admin, 'avatar', None),
            "email": admin.email,
            "phone": admin.phone
        })

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"更新管理员信息失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("update_admin_failed", 500)


@bp.route("/me/change-password", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Auth"],
    "summary": "修改密码"
})
def change_password():
    """
    修改当前管理员密码
    """
    try:
        admin_id = g.admin_id
        admin = db.session.get(Admin, admin_id)
        
        if not admin:
            return error("admin_not_found", 404)

        data = request.json or {}
        
        old_password = data.get("old_password")
        new_password = data.get("new_password")
        confirm_password = data.get("confirm_password")

        # 验证输入
        if not old_password or not new_password or not confirm_password:
            return error("missing_required_fields", 400)

        if new_password != confirm_password:
            return error("passwords_do_not_match", 400)

        if len(new_password) < 6:
            return error("password_too_short", 400)

        # 验证旧密码
        if not check_password_hash(admin.password_hash, old_password):
            return error("old_password_incorrect", 400)

        # 更新密码
        admin.password_hash = generate_password_hash(new_password)
        admin.updated_at = db.func.now()
        db.session.commit()

        # 记录密码修改日志
        current_app.logger.info(f"管理员密码修改成功: {admin_id}")

        return success({"changed": True})

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"修改密码失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("change_password_failed", 500)


@bp.route("/permissions", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Auth"],
    "summary": "获取当前管理员权限"
})
def get_my_permissions():
    """
    获取当前管理员的权限列表
    """
    try:
        admin_id = g.admin_id
        admin = db.session.get(Admin, admin_id)
        
        if not admin:
            return error("admin_not_found", 404)

        permissions = get_admin_permissions(admin.role)

        return success({
            "role": admin.role,
            "permissions": permissions
        })

    except Exception as e:
        current_app.logger.error(f"获取权限列表失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("get_permissions_failed", 500)