import os
from flask import request


def _get_allowed_origins():
    raw = os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    return {item.strip() for item in raw.split(",") if item.strip()}


def after_request(response):
    origin = request.headers.get("Origin", "")
    allowed_origins = _get_allowed_origins()
    if origin and ("*" in allowed_origins or origin in allowed_origins):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type,Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET,POST,PUT,DELETE,OPTIONS"

    return response


def init_cors(app):

    app.after_request(after_request)