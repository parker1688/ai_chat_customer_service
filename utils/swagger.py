from flask_swagger import swagger
from flask import jsonify


def register_swagger_spec(app):

    @app.route("/swagger.json")
    def swagger_spec():

        swag = swagger(app)

        swag["info"] = {
            "title": "AI Chat Customer Service API",
            "version": "1.0",
            "description": "AI Chat Customer Service SaaS API Documentation"
        }

        swag["basePath"] = "/"

        return jsonify(swag)