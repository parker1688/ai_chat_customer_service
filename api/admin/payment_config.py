"""
支付方式配置API
"""
from flask import Blueprint, request, g, current_app
from middleware.auth import require_admin
from extensions import db
from models.payment_config import PaymentConfig
from datetime import datetime

bp = Blueprint("admin_payment_config", __name__, url_prefix="/api/admin/payment/config")


def success(data=None):
    return {"code": 0, "message": "success", "data": data if data is not None else {}}


def error(message, code=400):
    return {"code": code, "message": message}


@bp.route("", methods=["GET"])
@require_admin
def get_payment_configs():
    """获取所有支付方式配置"""
    try:
        configs = PaymentConfig.query.order_by(PaymentConfig.sort_order).all()
        result = [c.to_dict() for c in configs] if configs else []
        return success(result)
    except Exception as e:
        current_app.logger.error(f"获取支付配置失败: {str(e)}")
        return success([])


@bp.route("", methods=["POST"])
@require_admin
def create_payment_config():
    """创建支付方式配置"""
    try:
        data = request.json or {}
        
        required_fields = ["name", "display_name"]
        for field in required_fields:
            if field not in data:
                return error(f"missing required field: {field}", 400)
        
        config = PaymentConfig(
            name=data["name"],
            display_name=data["display_name"],
            icon=data.get("icon"),
            is_enabled=data.get("is_enabled", True),
            sort_order=data.get("sort_order", 0),
            qr_code_url=data.get("qr_code_url"),
            pay_link=data.get("pay_link"),
            account=data.get("account"),
            merchant_id=data.get("merchant_id"),
            description=data.get("description")
        )
        db.session.add(config)
        db.session.commit()
        
        return success(config.to_dict())
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"创建支付配置失败: {str(e)}")
        return error("create_payment_config_failed", 500)


@bp.route("/<int:config_id>", methods=["PUT"])
@require_admin
def update_payment_config(config_id):
    """更新支付方式配置"""
    try:
        config = db.session.get(PaymentConfig, config_id)
        if not config:
            return error("config_not_found", 404)
        
        data = request.json or {}
        
        if "display_name" in data:
            config.display_name = data["display_name"]
        if "icon" in data:
            config.icon = data["icon"]
        if "is_enabled" in data:
            config.is_enabled = data["is_enabled"]
        if "sort_order" in data:
            config.sort_order = data["sort_order"]
        if "qr_code_url" in data:
            config.qr_code_url = data["qr_code_url"]
        if "pay_link" in data:
            config.pay_link = data["pay_link"]
        if "account" in data:
            config.account = data["account"]
        if "merchant_id" in data:
            config.merchant_id = data["merchant_id"]
        if "description" in data:
            config.description = data["description"]
        
        config.updated_at = datetime.utcnow()
        db.session.commit()
        
        return success(config.to_dict())
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"更新支付配置失败: {str(e)}")
        return error("update_payment_config_failed", 500)


@bp.route("/<int:config_id>", methods=["DELETE"])
@require_admin
def delete_payment_config(config_id):
    """删除支付方式配置"""
    try:
        config = db.session.get(PaymentConfig, config_id)
        if not config:
            return error("config_not_found", 404)
        
        db.session.delete(config)
        db.session.commit()
        
        return success({"deleted": True})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"删除支付配置失败: {str(e)}")
        return error("delete_payment_config_failed", 500)


@bp.route("/enabled", methods=["GET"])
def get_enabled_payment_configs():
    """获取启用的支付方式配置（租户端调用）"""
    try:
        configs = PaymentConfig.query.filter_by(is_enabled=True).order_by(PaymentConfig.sort_order).all()
        return success([c.to_dict() for c in configs])
    except Exception as e:
        current_app.logger.error(f"获取启用支付配置失败: {str(e)}")
        return success([])