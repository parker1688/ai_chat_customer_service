#!/usr/bin/env python
"""
测试数据生成脚本 - 修复版
"""

import sys
import os
import random
import string
from datetime import datetime, timedelta

# 添加项目根目录到 Python 路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import create_app
from extensions import db
from models import (
    Admin, Tenant, Agent, User, Conversation, Message,
    KnowledgeBase, Role, Permission, OperationLog, LoginLog,
    SystemConfig, UserToken, ApiCall
)
from werkzeug.security import generate_password_hash

app = create_app()

def random_string(length=10):
    return ''.join(random.choices(string.ascii_letters + string.digits, k=length))

def random_phone():
    return '1' + ''.join(random.choices('3456789', k=1)) + ''.join(random.choices(string.digits, k=9))

def random_email():
    domains = ['example.com', 'test.com', 'demo.com', 'company.com']
    return f"{random_string(8)}@{random.choice(domains)}"

def random_datetime(start_year=2024):
    start = datetime(start_year, 1, 1)
    end = datetime.now()
    return start + timedelta(seconds=random.randint(0, int((end - start).total_seconds())))

def random_name():
    first_names = ['张', '王', '李', '刘', '陈', '赵', '孙', '周', '吴', '郑']
    last_names = ['伟', '强', '丽', '敏', '静', '涛', '军', '勇', '杰', '娜']
    return random.choice(first_names) + random.choice(last_names)

def random_company():
    prefixes = ['科技', '网络', '信息', '数据', '智能', '云']
    suffixes = ['有限公司', '集团', '科技公司', '工作室']
    return random.choice(prefixes) + random.choice(suffixes)

def random_sentence():
    subjects = ['我们', '他们', '系统', '用户', '客服', '产品']
    verbs = ['需要', '想要', '请求', '咨询', '反馈', '投诉']
    objects = ['帮助', '支持', '信息', '服务', '功能', '问题']
    return f"{random.choice(subjects)}{random.choice(verbs)}{random.choice(objects)}"

def generate_admins(count=3):
    """生成管理员数据"""
    print(f"📝 生成 {count} 个管理员...")
    admins = []
    for i in range(count):
        admin = Admin(
            username=f"admin{i+1}" if i > 0 else "admin",
            password_hash=generate_password_hash('admin123'),
            real_name=random_name(),
            email=random_email(),
            phone=random_phone(),
            role=random.choice(['super_admin', 'business', 'normal']),
            status=1,
            created_at=random_datetime(),
            updated_at=datetime.now()
        )
        admins.append(admin)
    db.session.add_all(admins)
    db.session.commit()
    print(f"✅ 已创建 {count} 个管理员")
    return admins

def generate_roles():
    """生成角色数据"""
    print("📝 生成角色数据...")
    roles_data = [
        {'name': '超级管理员', 'code': 'super_admin', 'description': '系统超级管理员'},
        {'name': '管理员', 'code': 'admin', 'description': '普通管理员'},
        {'name': '运营', 'code': 'operator', 'description': '运营人员'},
        {'name': '财务', 'code': 'finance', 'description': '财务人员'},
        {'name': '客服', 'code': 'support', 'description': '客服人员'}
    ]
    
    roles = []
    for data in roles_data:
        role = Role(
            name=data['name'],
            code=data['code'],
            description=data['description'],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        roles.append(role)
    
    db.session.add_all(roles)
    db.session.commit()
    print(f"✅ 已创建 {len(roles)} 个角色")
    return roles

def generate_tenants(count=5):
    """生成租户数据"""
    print(f"📝 生成 {count} 个租户...")
    
    roles = Role.query.all()
    if not roles:
        roles = generate_roles()
    
    plan_types = ['free', 'pro', 'enterprise']
    statuses = [1, 2, 3]
    
    tenants = []
    for i in range(count):
        start_date = random_datetime(2024)
        end_date = start_date + timedelta(days=random.randint(30, 365))
        
        tenant = Tenant(
            app_id=random_string(16),
            app_secret=random_string(32),
            platform_name=random_company(),
            platform_code=random_string(8).upper(),
            contact_name=random_name(),
            contact_email=random_email(),
            contact_phone=random_phone(),
            merchant_no='M' + random_string(15).upper(),
            api_key=random_string(32),
            api_ip_whitelist='127.0.0.1,192.168.1.1',
            username=f"tenant_{random_string(6)}",
            password_hash=generate_password_hash('tenant123'),
            role_id=random.choice(roles).id if roles else 1,
            plan_type=random.choice(plan_types),
            daily_quota=random.choice([100, 500, 1000, 5000, 10000]),
            monthly_quota=random.choice([3000, 15000, 30000, 150000, 300000]),
            billing_type=random.choice(['prepaid', 'postpaid']),
            unit_price=random.choice([0.01, 0.02, 0.05, 0.1]),
            balance=random.randint(0, 10000) / 100,
            status=random.choice(statuses),
            created_by=1,
            start_date=start_date,
            end_date=end_date,
            remark=f"测试租户{i+1}",
            created_at=start_date,
            updated_at=datetime.now()
        )
        tenants.append(tenant)
    
    db.session.add_all(tenants)
    db.session.commit()
    print(f"✅ 已创建 {len(tenants)} 个租户")
    return tenants

def generate_simple_data():
    """生成简化版测试数据"""
    print("=" * 50)
    print("🚀 开始生成测试数据...")
    print("=" * 50)
    
    with app.app_context():
        # 检查是否已有管理员
        if not Admin.query.first():
            admins = generate_admins(1)
        else:
            admins = Admin.query.all()
            print(f"✅ 已有 {len(admins)} 个管理员")
        
        # 检查是否已有租户
        if not Tenant.query.first():
            tenants = generate_tenants(3)
        else:
            tenants = Tenant.query.all()
            print(f"✅ 已有 {len(tenants)} 个租户")
        
        print("=" * 50)
        print("✅ 测试数据生成完成！")
        print("=" * 50)
        
        print("\n📊 当前数据统计:")
        print(f"   - 管理员: {Admin.query.count()}")
        print(f"   - 角色: {Role.query.count()}")
        print(f"   - 租户: {Tenant.query.count()}")
        print("=" * 50)

if __name__ == '__main__':
    generate_simple_data()
