#!/usr/bin/env python
"""
一键自动修复脚本 - 自动检测并修复所有数据库问题
"""
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import create_app
from extensions import db
from sqlalchemy import inspect, text
import importlib
import pkgutil

def get_all_models():
    """自动发现所有模型 - 改进版"""
    models = []
    import models
    
    # 遍历 models 目录下的所有 .py 文件
    models_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'models')
    
    for filename in os.listdir(models_dir):
        if filename.endswith('.py') and not filename.startswith('__'):
            module_name = filename[:-3]  # 去掉 .py
            try:
                # 动态导入模块
                module = importlib.import_module(f'models.{module_name}')
                
                # 遍历模块中的所有属性
                for attr_name in dir(module):
                    if attr_name.startswith('__'):
                        continue
                    
                    attr = getattr(module, attr_name)
                    
                    # 检查是否是 SQLAlchemy 模型类
                    if (hasattr(attr, '__tablename__') and 
                        hasattr(attr, '__table__') and 
                        hasattr(attr, 'query')):
                        models.append(attr)
                        print(f"   ✅ 发现模型: {attr.__name__} -> 表: {attr.__tablename__}")
                        
            except Exception as e:
                print(f"   ⚠️ 加载模块 {module_name} 失败: {e}")
    
    return models

def fix_database():
    """一键修复数据库"""
    app = create_app()
    with app.app_context():
        print("\n" + "=" * 60)
        print("🔧 一键数据库自动修复工具")
        print("=" * 60)
        
        # 1. 创建所有表（这是最关键的一步）
        print("\n📦 1. 创建所有数据库表...")
        db.create_all()
        print("   ✅ 基础表创建完成")
        
        # 2. 验证表是否创建成功
        inspector = inspect(db.engine)
        tables = inspector.get_table_names()
        print(f"\n📋 2. 当前数据库中有 {len(tables)} 个表:")
        for table in sorted(tables):
            print(f"   - {table}")
        
        # 3. 检查关键表
        print("\n🔍 3. 检查关键表...")
        critical_tables = ['permissions', 'roles', 'role_permissions', 'users', 'admins', 'tenants']
        for table in critical_tables:
            if table in tables:
                print(f"   ✅ {table} 存在")
            else:
                print(f"   ⚠️ {table} 不存在，正在创建...")
                db.create_all()  # 再次尝试创建
                if table in inspect(db.engine).get_table_names():
                    print(f"   ✅ {table} 已创建")
        
        # 4. 初始化权限数据（如果表为空）
        print("\n📊 4. 检查并初始化基础数据...")
        
        try:
            from models.permission import Permission
            perm_count = Permission.query.count()
            if perm_count == 0:
                print("   ⚠️ 权限表为空，正在初始化...")
                try:
                    # 直接执行 SQL 插入基础权限
                    base_permissions = [
                        ('查看租户', 'tenant:view', 'tenants'),
                        ('创建租户', 'tenant:create', 'tenants'),
                        ('编辑租户', 'tenant:edit', 'tenants'),
                        ('删除租户', 'tenant:delete', 'tenants'),
                        ('查看用户', 'user:view', 'users'),
                        ('编辑用户', 'user:edit', 'users'),
                        ('查看客服', 'agent:view', 'agents'),
                        ('查看会话', 'conversation:view', 'conversations'),
                        ('查看知识', 'knowledge:view', 'knowledge'),
                        ('查看统计', 'stats:view', 'stats'),
                        ('查看系统配置', 'system:view', 'system'),
                        ('查看管理员', 'admin:view', 'admins'),
                        ('查看角色', 'role:view', 'roles'),
                    ]
                    
                    for name, code, module in base_permissions:
                        perm = Permission(name=name, code=code, module=module)
                        db.session.add(perm)
                    
                    db.session.commit()
                    print(f"   ✅ 已初始化 {len(base_permissions)} 个基础权限")
                except Exception as e:
                    print(f"   ❌ 权限初始化失败: {e}")
            else:
                print(f"   ✅ 权限表已有 {perm_count} 条数据")
        except Exception as e:
            print(f"   ⚠️ 检查权限表失败: {e}")
        
        # 5. 初始化角色数据
        try:
            from models.role import Role
            role_count = Role.query.count()
            if role_count == 0:
                print("   ⚠️ 角色表为空，正在初始化...")
                try:
                    from models.permission import Permission
                    all_perms = Permission.query.all()
                    
                    # 创建超级管理员
                    super_admin = Role(
                        name='超级管理员',
                        code='super_admin',
                        description='拥有所有权限'
                    )
                    super_admin.role_permissions = all_perms
                    db.session.add(super_admin)
                    
                    # 创建普通管理员
                    admin = Role(
                        name='管理员',
                        code='admin',
                        description='普通管理员'
                    )
                    db.session.add(admin)
                    
                    db.session.commit()
                    print(f"   ✅ 已初始化 {Role.query.count()} 个角色")
                except Exception as e:
                    print(f"   ❌ 角色初始化失败: {e}")
            else:
                print(f"   ✅ 角色表已有 {role_count} 条数据")
        except Exception as e:
            print(f"   ⚠️ 检查角色表失败: {e}")
        
        # 6. 最终验证
        print("\n🎯 5. 最终验证...")
        inspector = inspect(db.engine)
        final_tables = inspector.get_table_names()
        
        all_good = True
        for table in critical_tables:
            if table in final_tables:
                print(f"   ✅ {table} 存在")
            else:
                print(f"   ❌ {table} 不存在")
                all_good = False
        
        print("\n" + "=" * 60)
        if all_good:
            print("✅ 修复完成！所有关键表都已存在")
        else:
            print("⚠️ 部分表仍缺失，请检查错误信息")
        print("=" * 60)
        
        return all_good

if __name__ == "__main__":
    success = fix_database()
    sys.exit(0 if success else 1)
