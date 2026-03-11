"""
AI配置服务层
"""
from models.system_config import SystemConfig
from extensions import db
import json
from datetime import datetime


class AIConfigService:
    
    def __init__(self):
        pass
    
    def get_models(self):
        """获取AI模型列表"""
        config = SystemConfig.query.filter_by(config_key='ai_models').first()
        if config and config.config_value:
            return json.loads(config.config_value)
        return self._get_default_models()
    
    def _get_default_models(self):
        """获取默认模型配置"""
        return [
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
                    "timeout": 30
                }
            }
        ]
    
    def save_models(self, models):
        """保存模型配置"""
        config = SystemConfig.query.filter_by(config_key='ai_models').first()
        if not config:
            config = SystemConfig(
                category='ai',
                config_key='ai_models',
                config_type='json',
                description='AI模型配置列表'
            )
        
        config.config_value = json.dumps(models, ensure_ascii=False)
        config.updated_at = datetime.utcnow()
        db.session.add(config)
        db.session.commit()
        return True