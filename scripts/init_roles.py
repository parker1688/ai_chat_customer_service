#!/usr/bin/env python
"""
初始化角色数据
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from extensions import db
from models.role import Role
from models.permission import Permission

def init_roles():
    """初始化角色数据"""
    app = create_app()
    with app.app_context():
        # 先获取所有权限
        all_permissions = Permission.query.all()
        
        # 定义默认角色 - 注意：去掉了 status 字段
        default_roles = [
            {
                "name": "超级管理员",
                "code": "super_admin",
                "description": "拥有所有权限",
                "is_super": True
            },
            {
                "name": "平台管理员",
                "code": "platform_admin",
                "description": "管理平台配置和租户",
                "permissions": ["tenant:view", "tenant:create", "tenant:edit", "tenant:delete", 
                               "system:view", "system:edit"]
            },
            {
                "name": "业务管理员",
                "code": "business_admin",
                "description": "管理业务数据和统计",
                "permissions": ["stats:view", "stats:export", "knowledge:view", "knowledge:create", 
                               "knowledge:edit", "conversation:view"]
            },
            {
                "name": "客服人员",
                "code": "agent",
                "description": "处理用户会话",
                "permissions": ["conversation:view", "chat:send", "history:read", "knowledge:view"]
            },
            {
                "name": "观察者",
                "code": "viewer",
                "description": "只读权限",
                "permissions": ["tenant:view", "stats:view", "conversation:view", "knowledge:view"]
            }
        ]
        
        created_count = 0
        for role_data in default_roles:
            role = Role.query.filter_by(code=role_data["code"]).first()
            if not role:
                # 创建角色时不要传 status 字段
                role = Role(
                    name=role_data["name"],
                    code=role_data["code"],
                    description=role_data["description"]
                )
                db.session.add(role)
                db.session.flush()
                
                # 分配权限
                if role_data.get("is_super", False):
                    # 超级管理员拥有所有权限
                    role.role_permissions = all_permissions
                    print(f"✅ 创建超级管理员角色，分配了 {len(all_permissions)} 个权限")
                else:
                    # 根据权限代码列表分配权限
                    perm_codes = role_data.get("permissions", [])
                    perms = Permission.query.filter(Permission.code.in_(perm_codes)).all()
                    role.role_permissions = perms
                    print(f"✅ 创建角色: {role_data['name']}，分配了 {len(perms)} 个权限")
                
                created_count += 1
            else:
                print(f"⏭️ 角色已存在: {role_data['name']}")
        
        db.session.commit()
        print(f"🎉 角色初始化完成，共创建 {created_count} 个新角色")

if __name__ == "__main__":
    init_roles()
