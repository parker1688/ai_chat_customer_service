# scripts/create_test_tenant.py
"""
创建测试租户脚本
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from models import Tenant
from extensions import db

def create_test_tenant():
    """创建测试租户"""
    app = create_app()
    with app.app_context():
        # 检查是否已存在
        tenant = Tenant.query.filter_by(username='test_tenant').first()
        if tenant:
            print(f"租户已存在: ID={tenant.id}, username={tenant.username}")
            print(f"  密码: 123456")
            return
        
        # 创建测试租户
        tenant = Tenant(
            platform_name='测试租户',
            platform_code='TEST001',
            contact_name='测试联系人',
            contact_email='test@test.com',
            contact_phone='13800138000',
            username='test_tenant',
            start_date='2024-01-01',
            end_date='2025-12-31',
            status=1,
            daily_quota=1000,
            plan_type='pro'
        )
        tenant.set_password('123456')
        
        db.session.add(tenant)
        db.session.commit()
        
        print(f"✅ 测试租户创建成功:")
        print(f"   ID: {tenant.id}")
        print(f"   用户名: {tenant.username}")
        print(f"   密码: 123456")
        print(f"   平台名称: {tenant.platform_name}")

if __name__ == '__main__':
    create_test_tenant()