from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from middleware.auth import require_admin
from extensions import redis_client
from datetime import datetime

bp = Blueprint("admin_logout", __name__, url_prefix="/api/admin/logout")


def success(data=None):
    return {
        "code": 0,
        "message": "success",
        "data": data or {}
    }


def error(message, code=400):
    return {
        "code": code,
        "message": message
    }


@bp.route("/logout", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Auth"],
    "summary": "管理员登出"
})
def logout():
    """
    管理员登出
    将当前token加入黑名单
    """
    try:
        # 获取请求头中的token
        auth_header = request.headers.get('Authorization')
        if auth_header and auth_header.startswith('Bearer '):
            token = auth_header.split(' ')[1]
            
            # 将token加入黑名单（有效期12小时）
            redis_client.setex(
                f"admin:blacklist:{token}",
                43200,  # 12小时
                "1"
            )
            
            current_app.logger.info(f"管理员登出成功: {g.admin_id}")

        return success({"logout": True})

    except Exception as e:
        current_app.logger.error(f"管理员登出失败: {str(e)}")
        return error("logout_failed", 500)


@bp.route("/logout/all", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Auth"],
    "summary": "登出所有设备"
})
def logout_all():
    """
    登出所有设备
    使该管理员的所有token失效
    """
    try:
        # 生成一个版本号，所有旧token都将失效
        version = int(datetime.now().timestamp())
        
        # 保存版本号到数据库或Redis
        redis_client.setex(
            f"admin:token_version:{g.admin_id}",
            43200,  # 12小时
            version
        )
        
        current_app.logger.info(f"管理员登出所有设备: {g.admin_id}")

        return success({"logout_all": True})

    except Exception as e:
        current_app.logger.error(f"登出所有设备失败: {str(e)}")
        return error("logout_all_failed", 500)