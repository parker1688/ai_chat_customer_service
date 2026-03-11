import time
from flask import request, g, current_app


def before_request():

    g.start_time = time.time()


def after_request(response):

    duration = int((time.time() - g.start_time) * 1000)

    current_app.logger.info({
        "request_id": getattr(g, "request_id", ""),
        "method": request.method,
        "path": request.path,
        "status": response.status_code,
        "duration_ms": duration,
        "ip": request.remote_addr
    })

    return response


def init_logging(app):

    app.before_request(before_request)
    app.after_request(after_request)