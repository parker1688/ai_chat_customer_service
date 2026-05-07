from flask import Blueprint, jsonify
from middleware.auth import require_admin

bp = Blueprint("admin_test", __name__, url_prefix="/api/admin/test")

@bp.route("/ping", methods=["GET"])
@require_admin
def ping():
    return jsonify({"code": 0, "data": "pong"})

@bp.route("/auth", methods=["GET"])
@require_admin
def auth_test():
    return jsonify({"code": 0, "data": "auth ok"})
