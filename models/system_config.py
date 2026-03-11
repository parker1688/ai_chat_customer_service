"""
系统配置模型
用于存储系统级别的配置项
"""
from datetime import datetime
from extensions import db


class SystemConfig(db.Model):
    """系统配置表"""
    __tablename__ = 'system_configs'

    id = db.Column(db.Integer, primary_key=True)
    
    # 配置分组
    category = db.Column(db.String(50), nullable=False, index=True)  # basic, security, log, ai, integration, notification
    
    # 配置键值
    config_key = db.Column(db.String(100), nullable=False)
    config_value = db.Column(db.Text)
    config_type = db.Column(db.String(20), default='string')  # string, number, boolean, json
    
    # 配置描述
    description = db.Column(db.String(200))
    
    # 是否可修改
    is_editable = db.Column(db.Boolean, default=True)
    
    # 是否公开（前端可见）
    is_public = db.Column(db.Boolean, default=True)
    
    # 创建/更新时间
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    __table_args__ = (
        db.Index('idx_config_category_key', 'category', 'config_key', unique=True),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'category': self.category,
            'key': self.config_key,
            'value': self.get_typed_value(),
            'type': self.config_type,
            'description': self.description,
            'is_editable': self.is_editable,
            'is_public': self.is_public
        }

    def get_typed_value(self):
        """根据类型转换值"""
        if self.config_type == 'boolean':
            return self.config_value == 'true' or self.config_value == 'True'
        elif self.config_type == 'number':
            try:
                return float(self.config_value) if '.' in self.config_value else int(self.config_value)
            except:
                return 0
        elif self.config_type == 'json':
            import json
            try:
                return json.loads(self.config_value)
            except:
                return {}
        else:
            return self.config_value

    def set_typed_value(self, value):
        """根据类型设置值"""
        if self.config_type == 'boolean':
            self.config_value = 'true' if value else 'false'
        elif self.config_type == 'number':
            self.config_value = str(value)
        elif self.config_type == 'json':
            import json
            self.config_value = json.dumps(value, ensure_ascii=False)
        else:
            self.config_value = str(value)


# 注意：LoginLog 和 OperationLog 已经在 models/operation_log.py 中定义
# 这里不要重复定义，避免冲突