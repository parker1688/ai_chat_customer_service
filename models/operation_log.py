"""
操作日志模型
记录管理员的所有操作
"""
from datetime import datetime
from extensions import db


class LoginLog(db.Model):
    """登录日志表"""
    __tablename__ = 'login_logs'

    id = db.Column(db.Integer, primary_key=True)
    
    # 用户信息
    username = db.Column(db.String(100), nullable=False, index=True)
    user_type = db.Column(db.String(20), nullable=False)  # admin, tenant, agent
    user_id = db.Column(db.Integer, nullable=False)
    
    # 登录信息
    login_time = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    ip_address = db.Column(db.String(50))
    user_agent = db.Column(db.String(500))
    device = db.Column(db.String(100))  # 设备类型
    browser = db.Column(db.String(100))  # 浏览器
    os = db.Column(db.String(100))  # 操作系统
    
    # 状态
    status = db.Column(db.String(20), default='success')  # success, failed, locked
    fail_reason = db.Column(db.String(200))  # 失败原因
    
    # 会话信息
    session_id = db.Column(db.String(128))
    token = db.Column(db.String(500))
    request_id = db.Column(db.String(64), index=True)
    
    # 位置信息（可选）
    location = db.Column(db.String(200))
    
    __table_args__ = (
        db.Index('idx_login_logs_user', 'user_type', 'user_id'),
        db.Index('idx_login_logs_time', 'login_time'),
        db.Index('idx_login_logs_ip', 'ip_address'),
        db.Index('idx_login_logs_request_id', 'request_id'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'user_type': self.user_type,
            'user_id': self.user_id,
            'login_time': self.login_time.isoformat() if self.login_time else None,
            'ip_address': self.ip_address,
            'user_agent': self.user_agent,
            'device': self.device,
            'browser': self.browser,
            'os': self.os,
            'status': self.status,
            'fail_reason': self.fail_reason,
            'session_id': self.session_id,
            'request_id': self.request_id,
            'location': self.location
        }


class OperationLog(db.Model):
    """操作日志表"""
    __tablename__ = 'operation_logs'

    id = db.Column(db.Integer, primary_key=True)
    
    # 操作人信息
    operator = db.Column(db.String(100), nullable=False, index=True)
    operator_type = db.Column(db.String(20), nullable=False)  # admin, tenant, agent, system
    operator_id = db.Column(db.Integer, nullable=False)
    
    # 操作信息
    operation_time = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    module = db.Column(db.String(50), nullable=False)  # 模块：用户管理、租户管理、客服管理等
    action = db.Column(db.String(50), nullable=False)  # 操作类型：add, update, delete, login, logout, export
    resource_type = db.Column(db.String(50))  # 资源类型：user, tenant, agent, knowledge等
    resource_id = db.Column(db.Integer)  # 资源ID
    resource_name = db.Column(db.String(200))  # 资源名称
    
    # 操作详情
    description = db.Column(db.String(500))
    detail = db.Column(db.JSON)  # 详细数据，存储操作前后的数据变化
    ip_address = db.Column(db.String(50))
    user_agent = db.Column(db.String(500))
    
    # 结果
    status = db.Column(db.String(20), default='success')  # success, failed
    error_message = db.Column(db.String(500))
    
    # 请求信息
    request_method = db.Column(db.String(10))
    request_path = db.Column(db.String(200))
    request_id = db.Column(db.String(64))  # 关联请求ID
    
    __table_args__ = (
        db.Index('idx_operation_logs_operator', 'operator_type', 'operator_id'),
        db.Index('idx_operation_logs_time', 'operation_time'),
        db.Index('idx_operation_logs_module', 'module', 'action'),
        db.Index('idx_operation_logs_resource', 'resource_type', 'resource_id'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'operator': self.operator,
            'operator_type': self.operator_type,
            'operator_id': self.operator_id,
            'operation_time': self.operation_time.isoformat() if self.operation_time else None,
            'module': self.module,
            'action': self.action,
            'resource_type': self.resource_type,
            'resource_id': self.resource_id,
            'resource_name': self.resource_name,
            'description': self.description,
            'detail': self.detail,
            'ip_address': self.ip_address,
            'user_agent': self.user_agent,
            'status': self.status,
            'error_message': self.error_message,
            'request_method': self.request_method,
            'request_path': self.request_path,
            'request_id': self.request_id
        }