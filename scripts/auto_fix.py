#!/usr/bin/env python
"""
自动诊断和修复脚本
检查数据库并自动创建所有缺失的表和字段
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
    """自动发现所有模型"""
    models = []
    import models
    
    # 获取 models 包中所有的 .py 文件
    for _, module_name, is_pkg in pkgutil.iter_modules(models.__path__):
        if not is_pkg and not module_name.startswith('__'):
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

def check_and_fix_database():
    """检查并修复数据库"""
    app = create_app()
    with app.app_context():
        print("\n" + "=" * 60)
        print("🔍 开始数据库自动诊断")
        print("=" * 60)
        
        # 1. 获取所有模型
        print("\n📊 1. 扫描所有模型...")
        models = get_all_models()
        print(f"\n   共发现 {len(models)} 个模型")
        
        # 2. 获取当前数据库表
        inspector = inspect(db.engine)
        existing_tables = set(inspector.get_table_names())
        print(f"\n📋 2. 当前数据库中有 {len(existing_tables)} 个表:")
        for table in sorted(existing_tables):
            print(f"   - {table}")
        
        # 3. 检查缺失的表
        print("\n🔧 3. 检查缺失的表...")
        required_tables = set()
        table_model_map = {}
        for model in models:
            table_name = model.__tablename__
            required_tables.add(table_name)
            table_model_map[table_name] = model
        
        missing_tables = required_tables - existing_tables
        
        if missing_tables:
            print(f"   ⚠️ 发现 {len(missing_tables)} 个缺失的表:")
            for table in sorted(missing_tables):
                print(f"     - {table} (属于模型 {table_model_map[table].__name__})")
            
            # 创建缺失的表
            print("\n   🛠️ 正在创建缺失的表...")
            db.create_all()  # 这会创建所有缺失的表
            print("   ✅ 表创建完成")
        else:
            print("   ✅ 所有表都已存在")
        
        # 4. 检查每个表的字段
        print("\n🔍 4. 检查表字段...")
        inspector = inspect(db.engine)  # 重新获取 inspector
        existing_tables = set(inspector.get_table_names())
        
        field_issues = 0
        for table_name in sorted(existing_tables):
            if table_name in table_model_map:
                model = table_model_map[table_name]
                
                # 获取模型定义的字段
                model_columns = set()
                for column in model.__table__.columns:
                    model_columns.add(column.name)
                
                # 获取数据库中的字段
                db_columns = set()
                for column in inspector.get_columns(table_name):
                    db_columns.add(column['name'])
                
                # 检查缺失的字段
                missing_columns = model_columns - db_columns
                if missing_columns:
                    field_issues += 1
                    print(f"   ⚠️ 表 {table_name} 缺失字段: {missing_columns}")
                    
                    # 尝试添加缺失的字段
                    for col_name in missing_columns:
                        column = next((c for c in model.__table__.columns if c.name == col_name), None)
                        if column:
                            try:
                                # 获取列类型
                                col_type = str(column.type)
                                nullable = "NULL" if column.nullable else "NOT NULL"
                                
                                # 构建 ALTER TABLE 语句
                                alter_sql = f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}"
                                db.session.execute(text(alter_sql))
                                db.session.commit()
                                print(f"      ✅ 已添加字段: {col_name}")
                            except Exception as e:
                                db.session.rollback()
                                print(f"      ❌ 添加字段失败: {e}")
                else:
                    print(f"   ✅ 表 {table_name} 字段完整")
        
        if field_issues == 0:
            print("\n   ✅ 所有表的字段都完整")
        
        # 5. 检查并修复角色-权限关联表
        print("\n🔗 5. 检查关联表...")
        inspector = inspect(db.engine)
        existing_tables = set(inspector.get_table_names())
        
        if 'role_permissions' not in existing_tables:
            print("   ⚠️ role_permissions 表不存在，正在创建...")
            db.create_all()
            print("   ✅ role_permissions 表已创建")
        else:
            print("   ✅ role_permissions 表已存在")
        
        # 6. 检查并初始化基础数据
        print("\n📦 6. 检查基础数据...")
        
        # 检查权限表是否有数据
        try:
            from models.permission import Permission
            perm_count = Permission.query.count()
            if perm_count == 0:
                print("   ⚠️ 权限表为空，正在初始化权限...")
                try:
                    from scripts.init_permissions import init_permissions
                    init_permissions()
                    print("   ✅ 权限初始化完成")
                except Exception as e:
                    print(f"   ❌ 权限初始化失败: {e}")
            else:
                print(f"   ✅ 权限表已有 {perm_count} 条数据")
        except Exception as e:
            print(f"   ❌ 检查权限表失败: {e}")
        
        # 检查角色表是否有数据
        try:
            from models.role import Role
            role_count = Role.query.count()
            if role_count == 0:
                print("   ⚠️ 角色表为空，正在初始化角色...")
                try:
                    from scripts.init_roles import init_roles
                    init_roles()
                    print("   ✅ 角色初始化完成")
                except Exception as e:
                    print(f"   ❌ 角色初始化失败: {e}")
            else:
                print(f"   ✅ 角色表已有 {role_count} 条数据")
        except Exception as e:
            print(f"   ❌ 检查角色表失败: {e}")
        
        # 7. 最终验证
        print("\n🎯 7. 最终验证...")
        inspector = inspect(db.engine)
        final_tables = inspector.get_table_names()
        
        # 验证关键表
        critical_tables = ['permissions', 'roles', 'role_permissions', 'users', 'admins', 'tenants']
        all_good = True
        for table in critical_tables:
            if table in final_tables:
                print(f"   ✅ {table} 存在")
            else:
                print(f"   ❌ {table} 不存在")
                all_good = False
        
        print("\n" + "=" * 60)
        if all_good:
            print("✅ 所有检查通过！数据库结构完整")
        else:
            print("⚠️ 部分检查未通过，请查看上面的错误信息")
        print("=" * 60)

if __name__ == "__main__":
    check_and_fix_database()
