from flask import Blueprint, jsonify, request
from middleware.auth import require_admin
from models.permission import Permission
from extensions import db

bp = Blueprint("permissions", __name__, url_prefix="/api/admin/permissions")


@bp.route("", methods=["GET"])
@require_admin
def list_permissions():
    """
    获取所有权限列表
    支持按模块筛选：?module=system
    """
    module = request.args.get("module")
    query = Permission.query
    if module:
        query = query.filter_by(module=module)

    items = query.order_by(Permission.module, Permission.id).all()

    return jsonify({
        "code": 0,
        "data": [p.to_dict() for p in items]
    })


@bp.route("", methods=["POST"])
@require_admin
def create_permission():
    """
    创建权限
    """
    data = request.json or {}
    name = data.get("name")
    code = data.get("code")
    module = data.get("module")

    if not all([name, code, module]):
        return jsonify({"code": 400, "message": "name, code, module are required"}), 400

    exists = Permission.query.filter(
        (Permission.code == code) | (Permission.name == name)
    ).first()
    if exists:
        return jsonify({"code": 400, "message": "permission_exists"}), 400

    perm = Permission(
        name=name,
        code=code,
        module=module,
        description=data.get("description")
    )
    db.session.add(perm)
    db.session.commit()

    return jsonify({"code": 0, "data": perm.to_dict()})


@bp.route("/<int:pid>", methods=["PUT"])
@require_admin
def update_permission(pid):
    """
    更新权限
    """
    perm = Permission.query.get_or_404(pid)
    data = request.json or {}

    for field in ("name", "code", "module", "description"):
        if field in data:
            setattr(perm, field, data[field])

    db.session.commit()

    return jsonify({"code": 0, "data": perm.to_dict()})


@bp.route("/<int:pid>", methods=["DELETE"])
@require_admin
def delete_permission(pid):
    """
    删除权限
    """
    perm = Permission.query.get_or_404(pid)
    db.session.delete(perm)
    db.session.commit()

    return jsonify({"code": 0})