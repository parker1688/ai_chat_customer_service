#!/usr/bin/env python
"""
完整版测试数据生成脚本 - 生成所有表的数据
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
    SystemConfig, ApiCall
)
from werkzeug.security import generate_password_hash

try:
    from faker import Faker
    fake = Faker('zh_CN')
    HAS_FAKER = True
except ImportError:
    HAS_FAKER = False
    print("⚠️  faker 未安装，将使用简单随机数据")
    print("   安装: pip install faker")

app = create_app()

def random_string(length=10):
    return ''.join(random.choices(string.ascii_letters + string.digits, k=length))

def random_phone():
    if HAS_FAKER:
        return fake.phone_number()
    return '1' + ''.join(random.choices('3456789', k=1)) + ''.join(random.choices(string.digits, k=9))

def random_email():
    if HAS_FAKER:
        return fake.email()
    domains = ['example.com', 'test.com', 'demo.com']
    return f"{random_string(8)}@{random.choice(domains)}"

def random_name():
    if HAS_FAKER:
        return fake.name()
    first_names = ['张', '王', '李', '刘', '陈', '赵', '孙', '周', '吴', '郑']
    last_names = ['伟', '强', '丽', '敏', '静', '涛', '军', '勇', '杰', '娜']
    return random.choice(first_names) + random.choice(last_names)

def random_company():
    if HAS_FAKER:
        return fake.company()
    prefixes = ['科技', '网络', '信息', '数据', '智能', '云']
    suffixes = ['有限公司', '集团', '科技公司', '工作室']
    return random.choice(prefixes) + random.choice(suffixes)

def random_text():
    if HAS_FAKER:
        return fake.text()
    return "这是一条测试数据，用于填充数据库。"

def random_datetime(start_year=2024):
    start = datetime(start_year, 1, 1)
    end = datetime.now()
    return start + timedelta(seconds=random.randint(0, int((end - start).total_seconds())))

def generate_users(tenants, count_per_tenant=10):
    """生成用户数据"""
    print(f"📝 为每个租户生成 {count_per_tenant} 个用户...")
    users = []
    for tenant in tenants:
        for i in range(count_per_tenant):
            first_seen = random_datetime()
            user = User(
                tenant_id=tenant.id,
                user_id=f"user_{random_string(8)}",
                nickname=f"用户{i+1}",
                avatar=f"https://i.pravatar.cc/150?u={random_string(8)}",
                phone=random_phone(),
                email=random_email(),
                first_seen=first_seen,
                last_seen=first_seen + timedelta(days=random.randint(1, 30)),
                total_conversations=random.randint(1, 20),
                tags=','.join(random.sample(['新用户', '活跃', 'VIP', '投诉', '高频'], k=random.randint(1, 3))),
                metadata={'source': random.choice(['web', 'app', 'wechat'])}
            )
            users.append(user)
    db.session.add_all(users)
    db.session.commit()
    print(f"✅ 已创建 {len(users)} 个用户")
    return users

def generate_agents(tenants, count_per_tenant=3):
    """生成客服数据"""
    print(f"📝 为每个租户生成 {count_per_tenant} 个客服...")
    agents = []
    for tenant in tenants:
        for i in range(count_per_tenant):
            agent = Agent(
                tenant_id=tenant.id,
                name=random_name(),
                email=random_email(),
                phone=random_phone(),
                avatar=f"https://i.pravatar.cc/150?u={random_string(8)}",
                status=random.choice([1, 2]),
                max_concurrent=random.choice([3, 5, 10]),
                created_at=random_datetime(),
                updated_at=datetime.now()
            )
            agents.append(agent)
    db.session.add_all(agents)
    db.session.commit()
    print(f"✅ 已创建 {len(agents)} 个客服")
    return agents

def generate_conversations(tenants, users, agents, count_per_tenant=15):
    """生成对话数据"""
    print(f"📝 为每个租户生成 {count_per_tenant} 个对话...")
    
    statuses = ['active', 'resolved', 'pending', 'closed']
    intents = ['咨询', '投诉', '建议', '售后', '其他']
    
    conversations = []
    for tenant in tenants:
        tenant_users = [u for u in users if u.tenant_id == tenant.id]
        tenant_agents = [a for a in agents if a.tenant_id == tenant.id]
        
        if not tenant_users or not tenant_agents:
            continue
            
        for i in range(count_per_tenant):
            created_at = random_datetime()
            resolved = random.choice([True, False])
            need_human = random.choice([True, False])
            
            conv = Conversation(
                tenant_id=tenant.id,
                agent_id=random.choice(tenant_agents).id,
                user_id=random.choice(tenant_users).user_id,
                session_id=f"session_{random_string(10)}",
                question=random_text()[:100],
                answer=random_text()[:200],
                intent_type=random.choice(intents),
                intent_confidence=random.uniform(0.6, 1.0),
                response_time=random.randint(1000, 30000),
                user_rating=random.choice([1, 2, 3, 4, 5, None]),
                user_feedback=random_text()[:50] if random.random() > 0.7 else None,
                resolved=resolved,
                need_human=need_human,
                created_at=created_at,
                status=random.choice(statuses),
                user_info={'browser': 'Chrome', 'ip': '127.0.0.1'}
            )
            conversations.append(conv)
    
    db.session.add_all(conversations)
    db.session.commit()
    print(f"✅ 已创建 {len(conversations)} 个对话")
    return conversations

def generate_messages(conversations, count_per_conv=5):
    """生成消息数据"""
    print(f"📝 为每个对话生成消息...")
    
    messages = []
    for conv in conversations:
        msg_count = random.randint(3, count_per_conv)
        for i in range(msg_count):
            direction = random.choice(['user', 'agent'])
            msg = Message(
                conversation_id=conv.id,
                direction=direction,
                sender_id=conv.user_id if direction == 'user' else str(conv.agent_id),
                sender_name=random_name(),
                content=random_text(),
                content_type='text',
                status='sent',
                created_at=conv.created_at + timedelta(seconds=random.randint(10, 600) * (i+1))
            )
            messages.append(msg)
    
    db.session.add_all(messages)
    db.session.commit()
    print(f"✅ 已创建 {len(messages)} 条消息")

def generate_knowledge_base(tenants, count_per_tenant=8):
    """生成知识库数据"""
    print(f"📝 为每个租户生成 {count_per_tenant} 条知识...")
    
    categories = ['充值', '提现', '活动', '规则', '安全', '其他']
    
    items = []
    for tenant in tenants:
        for i in range(count_per_tenant):
            item = KnowledgeBase(
                tenant_id=tenant.id,
                category=random.choice(categories),
                keywords=','.join(random.sample(['充值', '提现', '密码', '账号', '绑定'], k=random.randint(2, 4))),
                response=random_text()[:200],
                title=f"常见问题{i+1}",
                content=random_text(),
                created_by=1,
                use_count=random.randint(0, 50),
                is_active=True,
                created_at=random_datetime(),
                updated_at=datetime.now()
            )
            items.append(item)
    
    db.session.add_all(items)
    db.session.commit()
    print(f"✅ 已创建 {len(items)} 条知识")

def generate_api_calls(tenants, count_per_tenant=20):
    """生成API调用记录"""
    print(f"📝 生成API调用记录...")
    
    endpoints = ['/api/v1/chat', '/api/v1/auth', '/api/v1/tenant', '/api/v1/stats']
    methods = ['GET', 'POST', 'PUT', 'DELETE']
    
    calls = []
    for tenant in tenants:
        for i in range(count_per_tenant):
            call = ApiCall(
                tenant_id=tenant.id,
                endpoint=random.choice(endpoints),
                method=random.choice(methods),
                status_code=random.choice([200, 200, 200, 201, 400, 401, 404]),
                response_time=random.randint(10, 500),
                created_at=random_datetime()
            )
            calls.append(call)
    
    db.session.add_all(calls)
    db.session.commit()
    print(f"✅ 已创建 {len(calls)} 条API调用记录")

def generate_all_data():
    """生成所有测试数据"""
    print("=" * 50)
    print("🚀 开始生成完整测试数据...")
    print("=" * 50)
    
    with app.app_context():
        # 获取现有数据
        admins = Admin.query.all()
        tenants = Tenant.query.all()
        roles = Role.query.all()
        
        print(f"📊 现有数据:")
        print(f"   - 管理员: {len(admins)}")
        print(f"   - 角色: {len(roles)}")
        print(f"   - 租户: {len(tenants)}")
        print("-" * 50)
        
        # 生成用户
        users = generate_users(tenants, 8)
        
        # 生成客服
        agents = generate_agents(tenants, 3)
        
        # 生成对话
        conversations = generate_conversations(tenants, users, agents, 10)
        
        # 生成消息
        if conversations:
            generate_messages(conversations, 6)
        
        # 生成知识库
        generate_knowledge_base(tenants, 5)
        
        # 生成API调用
        generate_api_calls(tenants, 15)
        
        print("=" * 50)
        print("✅ 完整测试数据生成完成！")
        print("=" * 50)
        
        print("\n📊 最终数据统计:")
        print(f"   - 管理员: {Admin.query.count()}")
        print(f"   - 角色: {Role.query.count()}")
        print(f"   - 租户: {Tenant.query.count()}")
        print(f"   - 用户: {User.query.count()}")
        print(f"   - 客服: {Agent.query.count()}")
        print(f"   - 对话: {Conversation.query.count()}")
        print(f"   - 消息: {Message.query.count()}")
        print(f"   - 知识库: {KnowledgeBase.query.count()}")
        print("=" * 50)

if __name__ == '__main__':
    generate_all_data()
