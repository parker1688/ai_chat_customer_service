from flask import Blueprint, jsonify
from models import Message

bp = Blueprint(
    "conversations",
    __name__,
    url_prefix="/api/v1/conversations"
)


@bp.route("/<int:conversation_id>/messages", methods=["GET"])
def get_messages(conversation_id):
    """
    获取会话消息
    """

    messages = Message.query.filter_by(
        conversation_id=conversation_id
    ).order_by(Message.created_at.asc()).all()

    return jsonify({
        "code": 0,
        "data": {
            "items": [m.to_dict() for m in messages],
            "total": len(messages)
        }
    })