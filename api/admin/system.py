# api/admin/system.py

"""
系统配置管理API
提供系统配置、AI配置、学习配置等功能
"""
from flask import Blueprint, request, g, current_app, jsonify
from flasgger import swag_from
from middleware.auth import require_admin, require_permission
from services.system_service import SystemService
from models.system_config import SystemConfig
from datetime import datetime
from extensions import db
import traceback
import platform

bp = Blueprint("admin_system", __name__, url_prefix="/api/admin/system")
system_service = SystemService()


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


@bp.route("/configs", methods=["GET"])
@require_permission("system:configure")
@swag_from({
    "tags": ["Admin System"],
    "summary": "获取所有系统配置"
})
def get_configs():
    """
    获取所有系统配置
    可以按分类筛选
    """
    try:
        category = request.args.get("category")
        
        query = SystemConfig.query
        
        if category:
            query = query.filter_by(category=category)
        
        configs = query.all()
        
        # 转换为键值对格式
        config_dict = {}
        config_list = []
        
        for config in configs:
            # 同时返回两种格式，方便前端使用
            config_dict[config.config_key] = config.config_value
            config_list.append({
                "id": config.id,
                "key": config.config_key,
                "value": config.config_value,
                "category": config.category,
                "description": config.description,
                "is_public": config.is_public,
                "updated_at": config.updated_at.isoformat() if config.updated_at else None
            })
        
        return success({
            "dict": config_dict,  # 键值对格式
            "list": config_list,   # 列表格式
            "category": category
        })
        
    except Exception as e:
        current_app.logger.error(f"获取系统配置失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("get_configs_failed", 500)


@bp.route("/configs/batch", methods=["PUT"])
@require_permission("system:configure")
@swag_from({
    "tags": ["Admin System"],
    "summary": "批量更新系统配置"
})
def batch_update_configs():
    """
    批量更新系统配置
    接收一个配置对象的键值对
    """
    try:
        data = request.json or {}
        
        if not data:
            return error("no_configs_provided", 400)
        
        updated_count = 0
        results = []
        
        for key, value in data.items():
            config = SystemConfig.query.filter_by(key=key).first()
            
            if config:
                # 更新现有配置
                old_value = config.value
                config.value = value
                config.updated_at = datetime.utcnow()
                config.updated_by = g.admin_id
                
                results.append({
                    "key": key,
                    "old_value": old_value,
                    "new_value": value,
                    "status": "updated"
                })
            else:
                # 创建新配置
                config = SystemConfig(
                    key=key,
                    value=value,
                    category=request.args.get("category", "general"),
                    created_by=g.admin_id,
                    updated_by=g.admin_id
                )
                db.session.add(config)
                
                results.append({
                    "key": key,
                    "value": value,
                    "status": "created"
                })
            
            updated_count += 1
        
        db.session.commit()
        
        return success({
            "updated_count": updated_count,
            "results": results
        })
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"批量更新配置失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("batch_update_configs_failed", 500)


@bp.route("/config/<string:key>", methods=["GET"])
@require_permission("system:configure")
@swag_from({
    "tags": ["Admin System"],
    "summary": "获取单个配置"
})
def get_config(key):
    """获取单个配置项"""
    try:
        config = SystemConfig.query.filter_by(key=key).first()
        
        if not config:
            return error("config_not_found", 404)
        
        return success({
            "key": config.key,
            "value": config.value,
            "category": config.category,
            "description": config.description,
            "is_public": config.is_public,
            "updated_at": config.updated_at.isoformat() if config.updated_at else None
        })
        
    except Exception as e:
        current_app.logger.error(f"获取配置失败: {str(e)}")
        return error("get_config_failed", 500)


@bp.route("/config/<string:key>", methods=["PUT"])
@require_permission("system:configure")
@swag_from({
    "tags": ["Admin System"],
    "summary": "更新单个配置"
})
def update_config(key):
    """更新单个配置项"""
    try:
        data = request.json or {}
        value = data.get("value")
        
        if value is None:
            return error("value_required", 400)
        
        config = SystemConfig.query.filter_by(key=key).first()
        
        if config:
            config.value = value
            config.updated_at = datetime.utcnow()
            config.updated_by = g.admin_id
        else:
            config = SystemConfig(
                key=key,
                value=value,
                category=data.get("category", "general"),
                description=data.get("description"),
                created_by=g.admin_id,
                updated_by=g.admin_id
            )
            db.session.add(config)
        
        db.session.commit()
        
        return success({
            "key": config.key,
            "value": config.value,
            "updated": True
        })
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"更新配置失败: {str(e)}")
        return error("update_config_failed", 500)


@bp.route("/config/<string:key>/reset", methods=["POST"])
@require_permission("system:configure")
@swag_from({
    "tags": ["Admin System"],
    "summary": "重置配置为默认值"
})
def reset_config(key):
    """重置配置为默认值"""
    try:
        config = SystemConfig.query.filter_by(key=key).first()
        
        if not config:
            return error("config_not_found", 404)
        
        # 获取默认值（可以从配置文件中读取）
        default_values = {
            "site_name": "AI客服平台",
            "site_logo": "",
            "icp_number": "",
            "contact_email": "",
            "contact_phone": "",
            "password_min_length": "6",
            "password_require_special": "false",
            "login_retry_limit": "5",
            "session_timeout": "30",
            "captcha_enabled": "false",
            "default_plan": "free",
            "trial_days": "7",
            "enable_registration": "true"
        }
        
        if key in default_values:
            config.value = default_values[key]
            config.updated_at = datetime.utcnow()
            config.updated_by = g.admin_id
            db.session.commit()
            
            return success({
                "key": key,
                "value": config.value,
                "reset": True
            })
        else:
            return error("no_default_value", 400)
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"重置配置失败: {str(e)}")
        return error("reset_config_failed", 500)


@bp.route("/config/init", methods=["POST"])
@require_permission("system:configure")
@swag_from({
    "tags": ["Admin System"],
    "summary": "初始化系统配置"
})
def init_config():
    """初始化系统配置（创建默认配置项）"""
    try:
        # 默认配置列表
        default_configs = [
            # 基础配置
            {"key": "site_name", "value": "AI客服平台", "category": "base", "description": "站点名称"},
            {"key": "site_logo", "value": "", "category": "base", "description": "站点Logo URL"},
            {"key": "icp_number", "value": "", "category": "base", "description": "ICP备案号"},
            {"key": "contact_email", "value": "", "category": "base", "description": "联系邮箱"},
            {"key": "contact_phone", "value": "", "category": "base", "description": "联系电话"},
            
            # 安全配置
            {"key": "password_min_length", "value": "6", "category": "security", "description": "密码最小长度"},
            {"key": "password_require_special", "value": "false", "category": "security", "description": "密码是否需要特殊字符"},
            {"key": "login_retry_limit", "value": "5", "category": "security", "description": "登录失败锁定次数"},
            {"key": "session_timeout", "value": "30", "category": "security", "description": "会话超时时间(分钟)"},
            {"key": "captcha_enabled", "value": "false", "category": "security", "description": "是否启用验证码"},
            
            # 其他配置
            {"key": "default_plan", "value": "free", "category": "other", "description": "默认套餐"},
            {"key": "trial_days", "value": "7", "category": "other", "description": "试用天数"},
            {"key": "enable_registration", "value": "true", "category": "other", "description": "是否允许注册"},
        ]
        
        created_count = 0
        for config_data in default_configs:
            existing = SystemConfig.query.filter_by(key=config_data["key"]).first()
            if not existing:
                config = SystemConfig(
                    key=config_data["key"],
                    value=config_data["value"],
                    category=config_data["category"],
                    description=config_data.get("description"),
                    created_by=g.admin_id,
                    updated_by=g.admin_id
                )
                db.session.add(config)
                created_count += 1
        
        db.session.commit()
        
        return success({
            "created_count": created_count,
            "message": f"成功创建 {created_count} 个配置项"
        })
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"初始化配置失败: {str(e)}")
        return error("init_config_failed", 500)


@bp.route("/status", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin System"],
    "summary": "获取系统状态"
})
def get_system_status():
    """获取系统运行状态"""
    try:
        # 系统信息
        system_info = {
            "platform": platform.platform(),
            "python_version": platform.python_version(),
            "hostname": platform.node()
        }
        
        # 尝试导入 psutil（可能没有安装）
        try:
            import psutil
            has_psutil = True
        except ImportError:
            has_psutil = False
        
        # CPU信息
        cpu_info = {}
        memory_info = {}
        disk_info = {}
        
        if has_psutil:
            try:
                cpu_info = {
                    "percent": psutil.cpu_percent(interval=0.1),
                    "count": psutil.cpu_count(),
                    "frequency": psutil.cpu_freq().current if psutil.cpu_freq() else None
                }
            except:
                cpu_info = {"error": "无法获取CPU信息"}
            
            try:
                memory = psutil.virtual_memory()
                memory_info = {
                    "total": memory.total,
                    "available": memory.available,
                    "percent": memory.percent,
                    "used": memory.used,
                    "free": memory.free
                }
            except:
                memory_info = {"error": "无法获取内存信息"}
            
            try:
                disk = psutil.disk_usage('/')
                disk_info = {
                    "total": disk.total,
                    "used": disk.used,
                    "free": disk.free,
                    "percent": disk.percent
                }
            except:
                disk_info = {"error": "无法获取磁盘信息"}
        else:
            cpu_info = {"info": "psutil未安装，无法获取详细系统指标"}
            memory_info = {"info": "psutil未安装，无法获取详细系统指标"}
            disk_info = {"info": "psutil未安装，无法获取详细系统指标"}
        
        # 服务状态
        services = {
            "api": "running",
            "database": "running"
        }
        
        # 测试数据库连接
        try:
            db.session.execute("SELECT 1").scalar()
            services["database"] = "running"
        except Exception as e:
            services["database"] = f"error: {str(e)}"
        
        # 尝试检查Redis
        try:
            from extensions import redis_client
            if redis_client:
                redis_client.ping()
                services["redis"] = "running"
            else:
                services["redis"] = "not_configured"
        except Exception as e:
            services["redis"] = f"error: {str(e)}"
        
        return success({
            "system": system_info,
            "cpu": cpu_info,
            "memory": memory_info,
            "disk": disk_info,
            "services": services,
            "timestamp": datetime.utcnow().isoformat()
        })
        
    except Exception as e:
        current_app.logger.error(f"获取系统状态失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        # 出错时返回基本信息
        return success({
            "services": {
                "api": "running",
                "database": "running" if db.session.execute("SELECT 1").scalar() else "error"
            },
            "timestamp": datetime.utcnow().isoformat(),
            "error": str(e)
        })
