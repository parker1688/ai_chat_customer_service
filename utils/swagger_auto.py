from flask import jsonify


def generate_swagger(app):
    """
    自动根据 Flask routes 生成 swagger.json
    """

    paths = {}

    for rule in app.url_map.iter_rules():

        # 跳过静态文件
        if rule.endpoint == "static":
            continue

        path = rule.rule

        # swagger path 格式
        path = path.replace("<int:", "{").replace("<string:", "{").replace("<", "{").replace(">", "}")

        methods = rule.methods - {"HEAD", "OPTIONS"}

        path_item = {}

        for method in methods:
            method = method.lower()

            path_item[method] = {
                "summary": rule.endpoint,
                "responses": {
                    "200": {
                        "description": "Success"
                    }
                }
            }

        paths[path] = path_item

    swagger_spec = {
        "swagger": "2.0",
        "info": {
            "title": "AI Chat Customer Service API",
            "description": "AI Chat Customer Service SaaS API",
            "version": "1.0"
        },
        "basePath": "/",
        "schemes": ["http"],
        "paths": paths
    }

    return swagger_spec


def register_auto_swagger(app):

    @app.route("/swagger.json")
    def swagger_json():
        return jsonify(generate_swagger(app))