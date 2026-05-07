from flask import Blueprint, request, g, current_app, jsonify
from datetime import datetime

from middleware.auth import require_admin
from services.log_service import LogService
from extensions import db

bp = Blueprint("admin_logs", __name__, url_prefix="/api/admin/logs")
log_service = LogService()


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


# ===================================
# 登录日志
# ===================================

@bp.route("/login", methods=["GET"])
@require_admin
def get_login_logs():
    """
    获取登录日志列表
    """
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        username = request.args.get("username")
        status = request.args.get("status")
        request_id = request.args.get("request_id")
        
        # 日期范围
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        
        if start_date:
            start_date = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
        if end_date:
            end_date = datetime.fromisoformat(end_date.replace('Z', '+00:00'))

        result = log_service.get_login_logs(
            page=page,
            per_page=per_page,
            username=username,
            status=status,
            start_date=start_date,
            end_date=end_date,
            request_id=request_id
        )

        return success(result)

    except Exception as e:
        current_app.logger.error(f"获取登录日志失败: {str(e)}")
        return error("get_login_logs_failed", 500)


@bp.route("/login/stats", methods=["GET"])
@require_admin
def get_login_stats():
    """
    获取登录统计
    """
    try:
        days = int(request.args.get("days", 7))
        result = log_service.get_login_stats(days)
        return success(result)
    except Exception as e:
        current_app.logger.error(f"获取登录统计失败: {str(e)}")
        return error("get_login_stats_failed", 500)


@bp.route("/login/clean", methods=["POST"])
@require_admin
def clean_login_logs():
    """
    清理旧登录日志
    """
    try:
        data = request.json or {}
        days = data.get("days", 30)  # 默认保留30天
        
        from models.operation_log import LoginLog
        from datetime import datetime, timedelta
        
        cutoff_date = datetime.utcnow() - timedelta(days=days)
        
        deleted = LoginLog.query.filter(LoginLog.login_time < cutoff_date).delete()
        db.session.commit()
        
        # 记录操作日志
        from services.log_service import LogService
        LogService.log_operation(
            operator=g.username,
            operator_type='admin',
            operator_id=g.admin_id,
            module='log',
            action='clean',
            resource_type='login_log',
            description=f'清理{days}天前的登录日志，共{deleted}条'
        )
        
        return success({"deleted_count": deleted})
    except Exception as e:
        current_app.logger.error(f"清理登录日志失败: {str(e)}")
        return error("clean_login_logs_failed", 500)


# ===================================
# 操作日志
# ===================================

@bp.route("/operation", methods=["GET"])
@require_admin
def get_operation_logs():
    """
    获取操作日志列表
    """
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        operator = request.args.get("operator")
        module = request.args.get("module")
        action = request.args.get("action")
        resource_type = request.args.get("resource_type")
        status = request.args.get("status")
        request_id = request.args.get("request_id")
        
        # 日期范围
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        
        if start_date:
            start_date = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
        if end_date:
            end_date = datetime.fromisoformat(end_date.replace('Z', '+00:00'))

        result = log_service.get_operation_logs(
            page=page,
            per_page=per_page,
            operator=operator,
            module=module,
            action=action,
            resource_type=resource_type,
            status=status,
            start_date=start_date,
            end_date=end_date,
            request_id=request_id
        )

        return success(result)

    except Exception as e:
        current_app.logger.error(f"获取操作日志失败: {str(e)}")
        return error("get_operation_logs_failed", 500)


@bp.route("/operation/stats", methods=["GET"])
@require_admin
def get_operation_stats():
    """
    获取操作统计
    """
    try:
        days = int(request.args.get("days", 7))
        result = log_service.get_operation_stats(days)
        return success(result)
    except Exception as e:
        current_app.logger.error(f"获取操作统计失败: {str(e)}")
        return error("get_operation_stats_failed", 500)


@bp.route("/modules", methods=["GET"])
@require_admin
def get_modules():
    """
    获取所有模块列表
    """
    try:
        from models.operation_log import OperationLog
        from sqlalchemy import distinct
        
        # 查询所有非空的模块
        modules = db.session.query(distinct(OperationLog.module)).filter(OperationLog.module != None).all()
        return success([m[0] for m in modules if m[0]])
    except Exception as e:
        current_app.logger.error(f"获取模块列表失败: {str(e)}")
        return error("get_modules_failed", 500)


@bp.route("/actions", methods=["GET"])
@require_admin
def get_actions():
    """
    获取所有操作类型列表
    """
    try:
        from models.operation_log import OperationLog
        from sqlalchemy import distinct
        
        module = request.args.get("module")
        query = db.session.query(distinct(OperationLog.action)).filter(OperationLog.action != None)
        
        if module:
            query = query.filter(OperationLog.module == module)
            
        actions = query.all()
        return success([a[0] for a in actions if a[0]])
    except Exception as e:
        current_app.logger.error(f"获取操作类型失败: {str(e)}")
        return error("get_actions_failed", 500)