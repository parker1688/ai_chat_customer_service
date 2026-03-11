import uuid
from flask import request, g


HEADER_NAME = "X-Request-ID"


def before_request():

    request_id = request.headers.get(HEADER_NAME)

    if not request_id:
        request_id = str(uuid.uuid4())

    g.request_id = request_id


def after_request(response):

    response.headers[HEADER_NAME] = getattr(g, "request_id", "")

    return response


def init_request_id(app):

    app.before_request(before_request)
    app.after_request(after_request)