from utils.api_response import error


def register_error_handlers(app):

    @app.errorhandler(404)
    def not_found(e):
        return error("Not Found", 404)

    @app.errorhandler(403)
    def forbidden(e):
        return error("Forbidden", 403)

    @app.errorhandler(500)
    def server_error(e):
        return error("Internal Server Error", 500)