# middleware/permission.py
from functools import wraps
from flask import g, jsonify
from extensions import db
from models.role import Role
from models.permission import Permission

def require_permission(permission_code):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # 从g对象获取当前管理员
            admin = getattr(g, 'admin', None)
            if not admin:
                return jsonify({"code": 401, "message": "未授权"}), 401
            
            # 超级管理员拥有所有权限
            if admin.role == 'super_admin':
                return f(*args, **kwargs)
            
            # 获取管理员的角色
            role = db.session.get(Role, admin.role_id)
            if not role:
                return jsonify({"code": 403, "message": "没有权限"}), 403
            
            # 检查是否有指定权限
            has_permission = any(p.code == permission_code for p in role.role_permissions)
            if not has_permission:
                return jsonify({"code": 403, "message": "没有权限"}), 403
            
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def has_permission(permission_code):
    """检查当前管理员是否有指定权限（用于模板或条件判断）"""
    admin = getattr(g, 'admin', None)
    if not admin:
        return False
    
    if admin.role == 'super_admin':
        return True
    
    role = db.session.get(Role, admin.role_id)
    if not role:
        return False
    
    return any(p.code == permission_code for p in role.role_permissions)