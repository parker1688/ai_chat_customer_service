from flask import Blueprint, jsonify

bp = Blueprint("v1_stats", __name__)


@bp.route("/stats", methods=["GET"])
def stats():

    return jsonify({
        "code": 0,
        "message": "success",
        "data": {
            "service": "ai-chat-customer-service",
            "status": "running"
        }
    })