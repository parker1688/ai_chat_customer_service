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
from models.user_avatar_preset import UserAvatarPreset
from datetime import datetime
from extensions import db
import base64
import re
import traceback
import platform

bp = Blueprint("admin_system", __name__, url_prefix="/api/admin/system")
system_service = SystemService()

ALLOWED_AVATAR_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}
MAX_AVATAR_BYTES = 1024 * 1024  # 1MB
AVATAR_WIDTH = 256
AVATAR_HEIGHT = 256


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


def _to_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    return text in ("1", "true", "yes", "y", "on")


def _validate_avatar_data_uri(avatar):
    if not avatar:
        return False, "avatar_required"

    match = re.match(r"^data:(image/[a-zA-Z0-9+.-]+);base64,(.+)$", avatar, re.DOTALL)
    if not match:
        return False, "avatar_must_be_data_uri"

    mime_type = match.group(1).strip().lower()
    if mime_type not in ALLOWED_AVATAR_MIME_TYPES:
        return False, "avatar_invalid_format_only_png_jpeg_webp"

    base64_payload = re.sub(r"\s+", "", match.group(2) or "")
    if not base64_payload:
        return False, "avatar_invalid_base64"

    # 估算解码后字节大小（避免 decode 全部内容）
    estimated_bytes = len(base64_payload) * 3 // 4
    if estimated_bytes > MAX_AVATAR_BYTES:
        return False, "avatar_file_too_large_max_1mb"

    try:
        image_bytes = base64.b64decode(base64_payload, validate=True)
    except Exception:
        return False, "avatar_invalid_base64"

    width, height = _extract_image_dimensions(image_bytes, mime_type)
    if width != AVATAR_WIDTH or height != AVATAR_HEIGHT:
        return False, "avatar_size_must_be_256x256"

    return True, None


def _extract_image_dimensions(image_bytes, mime_type):
    if mime_type == "image/png":
        return _extract_png_dimensions(image_bytes)
    if mime_type == "image/jpeg":
        return _extract_jpeg_dimensions(image_bytes)
    if mime_type == "image/webp":
        return _extract_webp_dimensions(image_bytes)
    return None, None


def _extract_png_dimensions(image_bytes):
    if len(image_bytes) < 24:
        return None, None
    if image_bytes[:8] != b"\x89PNG\r\n\x1a\n":
        return None, None
    width = int.from_bytes(image_bytes[16:20], "big")
    height = int.from_bytes(image_bytes[20:24], "big")
    return width, height


def _extract_jpeg_dimensions(image_bytes):
    if len(image_bytes) < 4 or image_bytes[0:2] != b"\xFF\xD8":
        return None, None

    index = 2
    sof_markers = {
        0xC0, 0xC1, 0xC2, 0xC3,
        0xC5, 0xC6, 0xC7,
        0xC9, 0xCA, 0xCB,
        0xCD, 0xCE, 0xCF,
    }

    while index + 8 < len(image_bytes):
        if image_bytes[index] != 0xFF:
            index += 1
            continue

        marker = image_bytes[index + 1]
        index += 2

        if marker in (0xD8, 0xD9):
            continue

        if index + 2 > len(image_bytes):
            return None, None

        segment_length = int.from_bytes(image_bytes[index:index + 2], "big")
        if segment_length < 2 or index + segment_length > len(image_bytes):
            return None, None

        if marker in sof_markers and segment_length >= 7:
            height = int.from_bytes(image_bytes[index + 3:index + 5], "big")
            width = int.from_bytes(image_bytes[index + 5:index + 7], "big")
            return width, height

        index += segment_length

    return None, None


def _extract_webp_dimensions(image_bytes):
    if len(image_bytes) < 30:
        return None, None
    if image_bytes[0:4] != b"RIFF" or image_bytes[8:12] != b"WEBP":
        return None, None

    chunk_type = image_bytes[12:16]

    if chunk_type == b"VP8X" and len(image_bytes) >= 30:
        width = 1 + int.from_bytes(image_bytes[24:27], "little")
        height = 1 + int.from_bytes(image_bytes[27:30], "little")
        return width, height

    if chunk_type == b"VP8 " and len(image_bytes) >= 30:
        width = int.from_bytes(image_bytes[26:28], "little") & 0x3FFF
        height = int.from_bytes(image_bytes[28:30], "little") & 0x3FFF
        return width, height

    if chunk_type == b"VP8L" and len(image_bytes) >= 25:
        b0, b1, b2, b3 = image_bytes[21:25]
        width = 1 + (((b1 & 0x3F) << 8) | b0)
        height = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
        return width, height

    return None, None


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


@bp.route("/avatars", methods=["GET"])
@require_permission("system:configure")
@swag_from({
    "tags": ["Admin System"],
    "summary": "获取头像预设列表"
})
def list_user_avatar_presets():
    """获取用户默认头像预设列表"""
    try:
        gender = UserAvatarPreset.normalize_gender(request.args.get("gender"))
        is_active = request.args.get("is_active")
        page = max(1, request.args.get("page", type=int, default=1))
        per_page = min(100, max(1, request.args.get("per_page", type=int, default=20)))

        query = UserAvatarPreset.query
        if gender:
            query = query.filter_by(gender=gender)
        if is_active is not None:
            query = query.filter(UserAvatarPreset.is_active == _to_bool(is_active, default=True))

        pager = query.order_by(
            UserAvatarPreset.sort_order.asc(),
            UserAvatarPreset.id.asc()
        ).paginate(page=page, per_page=per_page, error_out=False)

        return success({
            "items": [{
                "id": row.id,
                "gender": row.gender,
                "style": row.style,
                "avatar": row.avatar,
                "is_active": bool(row.is_active),
                "sort_order": row.sort_order,
                "created_at": row.created_at.isoformat() if row.created_at else None
            } for row in pager.items],
            "total": pager.total,
            "page": page,
            "per_page": per_page,
            "pages": pager.pages
        })
    except Exception as e:
        current_app.logger.error(f"获取头像预设列表失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("get_avatar_presets_failed", 500)


@bp.route("/avatars/stats", methods=["GET"])
@require_permission("system:configure")
@swag_from({
    "tags": ["Admin System"],
    "summary": "获取头像预设统计与抽样"
})
def user_avatar_preset_stats():
    """获取头像池统计，并返回按性别随机抽样"""
    try:
        sample_size = min(20, max(1, request.args.get("sample_size", type=int, default=2)))

        total = UserAvatarPreset.query.count()
        active_total = UserAvatarPreset.query.filter_by(is_active=True).count()
        male_total = UserAvatarPreset.query.filter_by(gender="male").count()
        female_total = UserAvatarPreset.query.filter_by(gender="female").count()
        male_active = UserAvatarPreset.query.filter_by(gender="male", is_active=True).count()
        female_active = UserAvatarPreset.query.filter_by(gender="female", is_active=True).count()

        male_samples = UserAvatarPreset.query.filter_by(
            gender="male", is_active=True
        ).order_by(db.func.random()).limit(sample_size).all()

        female_samples = UserAvatarPreset.query.filter_by(
            gender="female", is_active=True
        ).order_by(db.func.random()).limit(sample_size).all()

        return success({
            "stats": {
                "total": total,
                "active_total": active_total,
                "male_total": male_total,
                "female_total": female_total,
                "male_active": male_active,
                "female_active": female_active
            },
            "samples": {
                "male": [{
                    "id": row.id,
                    "style": row.style,
                    "avatar": row.avatar
                } for row in male_samples],
                "female": [{
                    "id": row.id,
                    "style": row.style,
                    "avatar": row.avatar
                } for row in female_samples]
            }
        })
    except Exception as e:
        current_app.logger.error(f"获取头像预设统计失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("get_avatar_preset_stats_failed", 500)


@bp.route("/avatars", methods=["POST"])
@require_permission("system:configure")
@swag_from({
    "tags": ["Admin System"],
    "summary": "新增一个头像预设"
})
def create_user_avatar_preset():
    """新增单个头像预设"""
    try:
        data = request.json or {}
        gender = UserAvatarPreset.normalize_gender(data.get("gender"))
        avatar = (data.get("avatar") or "").strip()
        style = (data.get("style") or "default").strip()[:32] or "default"
        sort_order = data.get("sort_order", 0)
        is_active = _to_bool(data.get("is_active"), default=True)

        if gender not in ("male", "female"):
            return error("invalid_gender", 400)
        ok, error_msg = _validate_avatar_data_uri(avatar)
        if not ok:
            return error(error_msg, 400)

        try:
            sort_order = int(sort_order)
        except Exception:
            return error("invalid_sort_order", 400)

        row = UserAvatarPreset(
            gender=gender,
            avatar=avatar,
            style=style,
            is_active=is_active,
            sort_order=sort_order,
        )
        db.session.add(row)
        db.session.commit()

        return success({
            "id": row.id,
            "gender": row.gender,
            "style": row.style,
            "is_active": bool(row.is_active),
            "sort_order": row.sort_order,
            "created_at": row.created_at.isoformat() if row.created_at else None
        })
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"新增头像预设失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("create_avatar_preset_failed", 500)


@bp.route("/avatars/batch", methods=["POST"])
@require_permission("system:configure")
@swag_from({
    "tags": ["Admin System"],
    "summary": "批量新增头像预设"
})
def batch_create_user_avatar_presets():
    """批量新增头像预设"""
    try:
        data = request.json or {}
        items = data.get("items") or []

        if not isinstance(items, list) or not items:
            return error("items_required", 400)

        created = []
        for item in items:
            gender = UserAvatarPreset.normalize_gender(item.get("gender"))
            avatar = (item.get("avatar") or "").strip()
            style = (item.get("style") or "default").strip()[:32] or "default"
            sort_order = item.get("sort_order", 0)
            is_active = _to_bool(item.get("is_active"), default=True)

            ok, _ = _validate_avatar_data_uri(avatar)
            if gender not in ("male", "female") or not ok:
                continue

            try:
                sort_order = int(sort_order)
            except Exception:
                sort_order = 0

            row = UserAvatarPreset(
                gender=gender,
                avatar=avatar,
                style=style,
                is_active=is_active,
                sort_order=sort_order,
            )
            db.session.add(row)
            created.append(row)

        if not created:
            return error("no_valid_items", 400)

        db.session.commit()

        return success({
            "created_count": len(created),
            "items": [{
                "id": row.id,
                "gender": row.gender,
                "style": row.style,
                "is_active": bool(row.is_active),
                "sort_order": row.sort_order
            } for row in created]
        })
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"批量新增头像预设失败: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return error("batch_create_avatar_presets_failed", 500)
