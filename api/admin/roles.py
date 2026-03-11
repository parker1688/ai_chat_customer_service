# api/admin/roles.py
from flask import Blueprint, request, jsonify
from middleware.auth import require_admin, require_permission
from models.role import Role
from models.permission import Permission
from extensions import db

bp = Blueprint("roles", __name__, url_prefix="/api/admin/roles")


# 获取角色列表
@bp.route("", methods=["GET"])
@require_permission("role:read")
def list_roles():
    roles = Role.query.all()
    return jsonify({
        "code": 0,
        "data": [role.to_dict() for role in roles]
    })


# 创建角色
@bp.route("", methods=["POST"])
@require_permission("role:create")
def create_role():
    data = request.json
    role = Role(
        name=data["name"],
        code=data["code"],
        description=data.get("description", "")
    )
    db.session.add(role)
    db.session.commit()
    return jsonify({"code": 0, "data": role.to_dict()})


# 更新角色
@bp.route("/<int:id>", methods=["PUT"])
@require_permission("role:update")
def update_role(id):
    role = Role.query.get_or_404(id)
    data = request.json
    role.name = data.get("name", role.name)
    role.description = data.get("description", role.description)
    db.session.commit()
    return jsonify({"code": 0, "data": role.to_dict()})


# 删除角色
@bp.route("/<int:id>", methods=["DELETE"])
@require_permission("role:delete")
def delete_role(id):
    role = Role.query.get_or_404(id)
    db.session.delete(role)
    db.session.commit()
    return jsonify({"code": 0})


# 获取角色的权限
@bp.route("/<int:id>/permissions", methods=["GET"])
@require_permission("role:read")
def get_role_permissions(id):
    role = Role.query.get_or_404(id)
    return jsonify({
        "code": 0,
        "data": [p.to_dict() for p in role.role_permissions]
    })


# 更新角色的权限
@bp.route("/<int:id>/permissions", methods=["PUT"])
@require_permission("role:update")
def update_role_permissions(id):
    role = Role.query.get_or_404(id)
    data = request.json
    permission_ids = data.get("permission_ids", [])
    
    # 清除原有权限
    role.role_permissions = []
    
    # 添加新权限
    if permission_ids:
        permissions = Permission.query.filter(Permission.id.in_(permission_ids)).all()
        role.role_permissions = permissions
    
    db.session.commit()
    
    return jsonify({
        "code": 0,
        "data": [p.to_dict() for p in role.role_permissions]
    })