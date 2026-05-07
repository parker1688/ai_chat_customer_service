from flask import jsonify


def success(data=None, message="success"):
    return jsonify({
        "code": 0,
        "message": message,
        "data": data
    })


def error(message="error", code=400, data=None):
    return jsonify({
        "code": code,
        "message": message,
        "data": data
    })


def page(items, total):
    return jsonify({
        "code": 0,
        "message": "success",
        "data": {
            "list": items,
            "total": total
        }
    })