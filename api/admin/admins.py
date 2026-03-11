from flask import Blueprint, jsonify
from models.admin import Admin
from middleware.auth import require_permission

bp = Blueprint(
    "admin_admins",
    __name__, url_prefix="/api/admin/admins")


@bp.route("", methods=["GET"])
@require_permission("admin:read")
def list_admins():

    rows = Admin.query.all()

    return jsonify({
        "code": 0,
        "data": [a.to_dict() for a in rows]
    })