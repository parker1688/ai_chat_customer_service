"""
AI模型配置管理API
管理AI模型、API密钥、参数配置等
"""
from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from middleware.auth import require_admin
from models.system_config import SystemConfig
from extensions import db
import json
from datetime import datetime

bp = Blueprint("admin_ai_config", __name__, url_prefix="/api/admin/ai")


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


# 默认模型配置
DEFAULT_MODELS = [
    {
        "id": 1,
        "name": "豆包-Pro",
        "provider": "doubao",
        "model": "doubao-pro-32k",
        "is_default": True,
        "status": "active",
        "config": {
            "temperature": 0.7,
            "max_tokens": 2048,
            "timeout": 30,
            "top_p": 0.9,
            "frequency_penalty": 0,
            "presence_penalty": 0
        }
    },
    {
        "id": 2,
        "name": "豆包-Lite",
        "provider": "doubao",
        "model": "doubao-lite-32k",
        "is_default": False,
        "status": "active",
        "config": {
            "temperature": 0.7,
            "max_tokens": 1024,
            "timeout": 20,
            "top_p": 0.9,
            "frequency_penalty": 0,
            "presence_penalty": 0
        }
    },
    {
        "id": 3,
        "name": "DeepSeek-Chat",
        "provider": "deepseek",
        "model": "deepseek-chat",
        "is_default": False,
        "status": "inactive",
        "config": {
            "temperature": 0.8,
            "max_tokens": 4096,
            "timeout": 30,
            "top_p": 0.9,
            "frequency_penalty": 0,
            "presence_penalty": 0
        }
    }
]


@bp.route("/models", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin AI Config"],
    "summary": "获取AI模型列表"
})
def get_models():
    """获取所有可用的AI模型配置"""
    try:
        # 从系统配置中读取模型配置
        models_config = SystemConfig.query.filter_by(config_key='ai_models').first()
        
        if models_config and models_config.config_value:
            models = json.loads(models_config.config_value)
        else:
            # 使用默认配置
            models = DEFAULT_MODELS
            
        return success(models)
    except Exception as e:
        current_app.logger.error(f"获取模型列表失败: {str(e)}")
        return error("get_models_failed", 500)


@bp.route("/models", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin AI Config"],
    "summary": "添加AI模型"
})
def add_model():
    """添加新的AI模型配置"""
    try:
        data = request.json or {}
        
        # 验证必填字段
        required_fields = ['name', 'provider', 'model']
        for field in required_fields:
            if field not in data:
                return error(f"missing required field: {field}", 400)
        
        # 获取现有模型配置
        models_config = SystemConfig.query.filter_by(config_key='ai_models').first()
        
        if models_config and models_config.config_value:
            models = json.loads(models_config.config_value)
        else:
            models = DEFAULT_MODELS.copy()
        
        # 生成新ID
        new_id = max([m.get('id', 0) for m in models]) + 1
        
        # 创建新模型
        new_model = {
            "id": new_id,
            "name": data['name'],
            "provider": data['provider'],
            "model": data['model'],
            "is_default": False,
            "status": data.get('status', 'active'),
            "config": {
                "temperature": data.get('temperature', 0.7),
                "max_tokens": data.get('max_tokens', 2048),
                "timeout": data.get('timeout', 30),
                "top_p": data.get('top_p', 0.9),
                "frequency_penalty": data.get('frequency_penalty', 0),
                "presence_penalty": data.get('presence_penalty', 0)
            }
        }
        
        models.append(new_model)
        
        # 保存到系统配置
        if not models_config:
            models_config = SystemConfig(
                category='ai',
                config_key='ai_models',
                config_type='json',
                description='AI模型配置列表'
            )
        
        models_config.config_value = json.dumps(models, ensure_ascii=False)
        models_config.updated_at = datetime.utcnow()
        
        db.session.add(models_config)
        db.session.commit()
        
        return success(new_model)
    except Exception as e:
        current_app.logger.error(f"添加模型失败: {str(e)}")
        db.session.rollback()
        return error("add_model_failed", 500)


@bp.route("/models/<int:model_id>", methods=["PUT"])
@require_admin
@swag_from({
    "tags": ["Admin AI Config"],
    "summary": "更新AI模型"
})
def update_model(model_id):
    """更新AI模型配置"""
    try:
        data = request.json or {}
        
        # 获取现有模型配置
        models_config = SystemConfig.query.filter_by(config_key='ai_models').first()
        if not models_config or not models_config.config_value:
            return error("models_config_not_found", 404)
        
        models = json.loads(models_config.config_value)
        
        # 查找要更新的模型
        model_to_update = None
        for model in models:
            if model.get('id') == model_id:
                model_to_update = model
                break
        
        if not model_to_update:
            return error("model_not_found", 404)
        
        # 更新字段
        if 'name' in data:
            model_to_update['name'] = data['name']
        if 'provider' in data:
            model_to_update['provider'] = data['provider']
        if 'model' in data:
            model_to_update['model'] = data['model']
        if 'status' in data:
            model_to_update['status'] = data['status']
        
        # 更新配置
        if 'config' in data:
            if 'config' not in model_to_update:
                model_to_update['config'] = {}
            model_to_update['config'].update(data['config'])
        
        # 如果设置为默认，取消其他模型的默认状态
        if data.get('is_default'):
            for model in models:
                model['is_default'] = (model.get('id') == model_id)
            model_to_update['is_default'] = True
        
        # 保存更新
        models_config.config_value = json.dumps(models, ensure_ascii=False)
        models_config.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return success(model_to_update)
    except Exception as e:
        current_app.logger.error(f"更新模型失败: {str(e)}")
        db.session.rollback()
        return error("update_model_failed", 500)


@bp.route("/models/<int:model_id>", methods=["DELETE"])
@require_admin
@swag_from({
    "tags": ["Admin AI Config"],
    "summary": "删除AI模型"
})
def delete_model(model_id):
    """删除AI模型配置"""
    try:
        # 获取现有模型配置
        models_config = SystemConfig.query.filter_by(config_key='ai_models').first()
        if not models_config or not models_config.config_value:
            return error("models_config_not_found", 404)
        
        models = json.loads(models_config.config_value)
        
        # 检查是否为默认模型
        for model in models:
            if model.get('id') == model_id and model.get('is_default'):
                return error("cannot_delete_default_model", 400)
        
        # 过滤掉要删除的模型
        new_models = [m for m in models if m.get('id') != model_id]
        
        if len(new_models) == len(models):
            return error("model_not_found", 404)
        
        # 保存更新
        models_config.config_value = json.dumps(new_models, ensure_ascii=False)
        models_config.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return success({"deleted": True})
    except Exception as e:
        current_app.logger.error(f"删除模型失败: {str(e)}")
        db.session.rollback()
        return error("delete_model_failed", 500)


@bp.route("/models/<int:model_id>/set-default", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin AI Config"],
    "summary": "设置默认模型"
})
def set_default_model(model_id):
    """设置默认AI模型"""
    try:
        # 获取现有模型配置
        models_config = SystemConfig.query.filter_by(config_key='ai_models').first()
        if not models_config or not models_config.config_value:
            return error("models_config_not_found", 404)
        
        models = json.loads(models_config.config_value)
        
        # 查找并更新
        found = False
        for model in models:
            if model.get('id') == model_id:
                model['is_default'] = True
                found = True
            else:
                model['is_default'] = False
        
        if not found:
            return error("model_not_found", 404)
        
        # 保存更新
        models_config.config_value = json.dumps(models, ensure_ascii=False)
        models_config.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return success({"default_model_id": model_id})
    except Exception as e:
        current_app.logger.error(f"设置默认模型失败: {str(e)}")
        db.session.rollback()
        return error("set_default_model_failed", 500)


@bp.route("/config", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin AI Config"],
    "summary": "获取AI全局配置"
})
def get_ai_config():
    """获取AI全局配置（API密钥等）"""
    try:
        config_keys = [
            'doubao_api_key',
            'deepseek_api_key',
            'openai_api_key',
            'default_provider',
            'ai_timeout',
            'ai_max_retries',
            'ai_cache_enabled',
            'ai_cache_ttl'
        ]
        
        configs = {}
        for key in config_keys:
            config = SystemConfig.query.filter_by(config_key=key).first()
            if config:
                configs[key] = config.get_typed_value()
            else:
                # 设置默认值
                defaults = {
                    'default_provider': 'doubao',
                    'ai_timeout': 30,
                    'ai_max_retries': 3,
                    'ai_cache_enabled': True,
                    'ai_cache_ttl': 3600
                }
                configs[key] = defaults.get(key, '')
        
        # 隐藏部分API密钥
        for key in ['doubao_api_key', 'deepseek_api_key', 'openai_api_key']:
            if configs.get(key) and len(configs[key]) > 8:
                configs[key] = configs[key][:4] + '*' * 8 + configs[key][-4:]
        
        return success(configs)
    except Exception as e:
        current_app.logger.error(f"获取AI配置失败: {str(e)}")
        return error("get_ai_config_failed", 500)


@bp.route("/config", methods=["PUT"])
@require_admin
@swag_from({
    "tags": ["Admin AI Config"],
    "summary": "更新AI全局配置"
})
def update_ai_config():
    """更新AI全局配置"""
    try:
        data = request.json or {}
        
        for key, value in data.items():
            # 跳过空值
            if value is None:
                continue
            
            # 查找或创建配置
            config = SystemConfig.query.filter_by(config_key=key).first()
            if not config:
                # 确定配置类型
                if isinstance(value, bool):
                    config_type = 'boolean'
                elif isinstance(value, int):
                    config_type = 'number'
                elif isinstance(value, float):
                    config_type = 'float'
                else:
                    config_type = 'string'
                
                config = SystemConfig(
                    category='ai',
                    config_key=key,
                    config_type=config_type
                )
            
            config.set_typed_value(value)
            config.updated_at = datetime.utcnow()
            
            db.session.add(config)
        
        db.session.commit()
        
        return success({"updated": list(data.keys())})
    except Exception as e:
        current_app.logger.error(f"更新AI配置失败: {str(e)}")
        db.session.rollback()
        return error("update_ai_config_failed", 500)