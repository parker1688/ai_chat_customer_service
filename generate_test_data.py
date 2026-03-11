#!/usr/bin/env python
"""
测试数据生成脚本 - 为所有表生成测试数据
使用方法: docker exec -it ai_chat_app python scripts/generate_test_data.py
"""

import random
import string
from datetime import datetime, timedelta
from faker import Faker
from werkzeug.security import generate_password_hash

from app import create_app
from extensions import db
from models import (
    Admin, Tenant, Agent, User, Conversation, Message,
    KnowledgeBase, Role, Permission, OperationLog, LoginLog,
    SystemConfig, UserToken, Invoice, PricePlan, ApiCall,
    LearningSample, LearningTask, QuickReply, WelcomeMessage
)

app = create_app()
fake = Faker('zh_CN')

def random_string(length=10):
    return ''.join(random.choices(string.ascii_letters + string.digits, k=length))

def random_phone():
    return '1' + ''.join(random.choices('3456789', k=1)) + ''.join(random.choices(string.digits, k=9))

def random_email():
    return fake.email()

def random_datetime(start_year=2024):
    start = datetime(start_year, 1, 1)
    end = datetime.now()
    return start + timedelta(seconds=random.randint(0, int((end - start).total_seconds())))

def generate_admins(count=3):
    """生成管理员数据"""
    print(f"📝 生成 {count} 个管理员...")
    admins = []
    for i in range(count):
        admin = Admin(
            username=f"admin{i+1}" if i > 0 else "admin",
            password_hash=generate_password_hash('admin123'),
            real_name=fake.name(),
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

def generate_permissions():
    """生成权限数据"""
    print("📝 生成权限数据...")
    
    modules = ['tenant', 'agent', 'knowledge', 'conversation', 'stats', 'billing', 'admin', 'system']
    actions = ['create', 'read', 'update', 'delete', 'export', 'import']
    
    permissions = []
    for module in modules:
        for action in actions:
            perm = Permission(
                name=f"{module}:{action}",
                code=f"{module}:{action}",
                module=module,
                description=f"{module}模块{action}权限",
                created_at=datetime.now(),
                updated_at=datetime.now()
            )
            permissions.append(perm)
    
    db.session.add_all(permissions)
    db.session.commit()
    print(f"✅ 已创建 {len(permissions)} 个权限")
    return permissions

def generate_tenants(count=5):
    """生成租户数据"""
    print(f"📝 生成 {count} 个租户...")
    
    roles = Role.query.all()
    if not roles:
        roles = generate_roles()
    
    plan_types = ['free', 'pro', 'enterprise']
    statuses = [1, 2, 3]  # 1:正常 2:冻结 3:过期
    
    tenants = []
    for i in range(count):
        start_date = random_datetime(2024)
        end_date = start_date + timedelta(days=random.randint(30, 365))
        
        tenant = Tenant(
            app_id=random_string(16),
            app_secret=random_string(32),
            platform_name=fake.company(),
            platform_code=random_string(8).upper(),
            contact_name=fake.name(),
            contact_email=random_email(),
            contact_phone=random_phone(),
            merchant_no='M' + random_string(15).upper(),
            api_key=random_string(32),
            api_ip_whitelist=','.join([fake.ipv4() for _ in range(random.randint(1, 3))]),
            username=f"tenant_{random_string(6)}",
            password_hash=generate_password_hash('tenant123'),
            role_id=random.choice(roles).id,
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
            remark=fake.sentence(),
            created_at=start_date,
            updated_at=datetime.now()
        )
        tenants.append(tenant)
    
    db.session.add_all(tenants)
    db.session.commit()
    print(f"✅ 已创建 {len(tenants)} 个租户")
    return tenants

def generate_agents(tenants, count_per_tenant=3):
    """生成客服数据"""
    print(f"📝 为每个租户生成 {count_per_tenant} 个客服...")
    
    statuses = [1, 2]  # 1:在线 2:离线
    agents = []
    
    for tenant in tenants:
        for i in range(count_per_tenant):
            agent = Agent(
                tenant_id=tenant.id,
                name=fake.name(),
                email=random_email(),
                phone=random_phone(),
                avatar=fake.image_url(),
                status=random.choice(statuses),
                max_concurrent=random.choice([3, 5, 10]),
                created_at=random_datetime(),
                updated_at=datetime.now()
            )
            agents.append(agent)
    
    db.session.add_all(agents)
    db.session.commit()
    print(f"✅ 已创建 {len(agents)} 个客服")
    return agents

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
                nickname=fake.name(),
                avatar=fake.image_url(),
                phone=random_phone(),
                email=random_email(),
                first_seen=first_seen,
                last_seen=first_seen + timedelta(days=random.randint(1, 30)),
                total_conversations=random.randint(1, 50),
                tags=','.join(fake.words(nb=random.randint(1, 3))),
                metadata={'source': random.choice(['web', 'app', 'wechat'])}
            )
            users.append(user)
    
    db.session.add_all(users)
    db.session.commit()
    print(f"✅ 已创建 {len(users)} 个用户")
    return users

def generate_conversations(tenants, users, agents, count_per_tenant=20):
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
            response_time = random.randint(1000, 30000)  # ms
            
            conv = Conversation(
                tenant_id=tenant.id,
                agent_id=random.choice(tenant_agents).id,
                user_id=random.choice(tenant_users).user_id,
                session_id=random_string(20),
                question=fake.sentence(),
                answer=fake.text(),
                intent_type=random.choice(intents),
                intent_confidence=random.uniform(0.6, 1.0),
                response_time=response_time,
                user_rating=random.choice([1, 2, 3, 4, 5, None]),
                user_feedback=fake.sentence() if random.random() > 0.7 else None,
                resolved=resolved,
                need_human=need_human,
                created_at=created_at,
                status=random.choice(statuses),
                user_info={'browser': fake.user_agent(), 'ip': fake.ipv4()}
            )
            conversations.append(conv)
    
    db.session.add_all(conversations)
    db.session.commit()
    print(f"✅ 已创建 {len(conversations)} 个对话")
    return conversations

def generate_messages(conversations, count_per_conv=5):
    """生成消息数据"""
    print(f"📝 为每个对话生成 {count_per_conv} 条消息...")
    
    directions = ['user', 'agent', 'system']
    content_types = ['text', 'image', 'file']
    
    messages = []
    for conv in conversations:
        for i in range(random.randint(2, count_per_conv)):
            direction = random.choice(directions)
            msg = Message(
                conversation_id=conv.id,
                direction=direction,
                sender_id=conv.user_id if direction == 'user' else str(conv.agent_id),
                sender_name=fake.name(),
                sender_avatar=fake.image_url(),
                content=fake.sentence() if random.random() > 0.3 else fake.text(),
                content_type=random.choice(content_types),
                attachments=[{'url': fake.image_url(), 'name': fake.file_name()}] if random.random() > 0.8 else None,
                status='sent',
                created_at=conv.created_at + timedelta(seconds=random.randint(10, 3600))
            )
            messages.append(msg)
    
    db.session.add_all(messages)
    db.session.commit()
    print(f"✅ 已创建 {len(messages)} 条消息")

def generate_knowledge_base(tenants, count_per_tenant=10):
    """生成知识库数据"""
    print(f"📝 为每个租户生成 {count_per_tenant} 条知识...")
    
    categories = ['recharge', 'withdraw', 'activity', 'game_rules', 'binding', 'security', 'other']
    
    knowledge_items = []
    for tenant in tenants:
        for i in range(count_per_tenant):
            content = fake.text()
            item = KnowledgeBase(
                tenant_id=tenant.id,
                category=random.choice(categories),
                keywords=','.join(fake.words(nb=random.randint(2, 5))),
                response=content[:200] + '...' if len(content) > 200 else content,
                title=fake.sentence()[:50],
                content=content,
                created_by=1,
                use_count=random.randint(0, 100),
                last_used=random_datetime() if random.random() > 0.5 else None,
                is_active=random.choice([True, False]),
                created_at=random_datetime(),
                updated_at=datetime.now()
            )
            knowledge_items.append(item)
    
    db.session.add_all(knowledge_items)
    db.session.commit()
    print(f"✅ 已创建 {len(knowledge_items)} 条知识")

def generate_api_calls(tenants, count_per_tenant=50):
    """生成API调用记录"""
    print(f"📝 为每个租户生成 {count_per_tenant} 条API调用记录...")
    
    endpoints = ['/api/v1/chat', '/api/v1/auth', '/api/v1/tenant', '/api/v1/stats']
    methods = ['GET', 'POST', 'PUT', 'DELETE']
    statuses = [200, 200, 200, 200, 201, 400, 401, 403, 404, 500]  # 加权
    
    calls = []
    for tenant in tenants:
        for i in range(count_per_tenant):
            created_at = random_datetime()
            call = ApiCall(
                tenant_id=tenant.id,
                endpoint=random.choice(endpoints),
                method=random.choice(methods),
                status_code=random.choice(statuses),
                response_time=random.randint(10, 1000),
                created_at=created_at
            )
            calls.append(call)
    
    db.session.add_all(calls)
    db.session.commit()
    print(f"✅ 已创建 {len(calls)} 条API调用记录")

def generate_logs(admins, tenants, count=100):
    """生成操作日志和登录日志"""
    print(f"📝 生成操作日志和登录日志...")
    
    actions = ['create', 'update', 'delete', 'login', 'logout', 'export', 'import']
    target_types = ['tenant', 'agent', 'user', 'conversation', 'knowledge', 'system']
    
    for i in range(count):
        # 操作日志
        op_log = OperationLog(
            admin_id=random.choice(admins).id,
            action=random.choice(actions),
            target_type=random.choice(target_types),
            target_id=random.randint(1, 100),
            details={'params': random_string(10)},
            ip=fake.ipv4(),
            user_agent=fake.user_agent(),
            created_at=random_datetime()
        )
        db.session.add(op_log)
        
        # 登录日志
        login_log = LoginLog(
            admin_id=random.choice(admins).id,
            username=random.choice(admins).username,
            ip=fake.ipv4(),
            user_agent=fake.user_agent(),
            status=random.choice(['success', 'failed']),
            fail_reason='密码错误' if random.random() > 0.8 else None,
            created_at=random_datetime()
        )
        db.session.add(login_log)
    
    db.session.commit()
    print(f"✅ 已生成 {count} 条操作日志和登录日志")

def generate_system_configs():
    """生成系统配置"""
    print("📝 生成系统配置...")
    
    configs_data = [
        {'key': 'site_name', 'value': 'AI客服平台', 'category': 'base', 'description': '站点名称'},
        {'key': 'site_logo', 'value': '', 'category': 'base', 'description': '站点Logo'},
        {'key': 'contact_email', 'value': 'admin@example.com', 'category': 'base', 'description': '联系邮箱'},
        {'key': 'password_min_length', 'value': '6', 'category': 'security', 'description': '密码最小长度'},
        {'key': 'session_timeout', 'value': '30', 'category': 'security', 'description': '会话超时(分钟)'},
        {'key': 'default_plan', 'value': 'free', 'category': 'other', 'description': '默认套餐'}
    ]
    
    configs = []
    for data in configs_data:
        config = SystemConfig(
            key=data['key'],
            value=data['value'],
            category=data['category'],
            description=data['description'],
            created_by=1,
            updated_by=1,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        configs.append(config)
    
    db.session.add_all(configs)
    db.session.commit()
    print(f"✅ 已创建 {len(configs)} 条系统配置")

def generate_quick_replies(tenants, agents):
    """生成快捷回复"""
    print("📝 生成快捷回复...")
    
    categories = ['common', 'greeting', 'closing', 'thanks', 'sorry']
    replies = []
    
    for tenant in tenants:
        tenant_agents = [a for a in agents if a.tenant_id == tenant.id]
        for i in range(5):
            reply = QuickReply(
                tenant_id=tenant.id,
                agent_id=random.choice(tenant_agents).id if random.random() > 0.3 else None,
                title=f"快捷回复{i+1}",
                content=fake.sentence(),
                shortcut=f"/{fake.word()}",
                category=random.choice(categories),
                sort_order=i,
                use_count=random.randint(0, 100),
                is_active=True,
                created_at=datetime.now(),
                updated_at=datetime.now()
            )
            replies.append(reply)
    
    db.session.add_all(replies)
    db.session.commit()
    print(f"✅ 已创建 {len(replies)} 条快捷回复")

def generate_welcome_messages(tenants):
    """生成欢迎语"""
    print("📝 生成欢迎语...")
    
    trigger_types = ['first_visit', 'always', 'after_offline']
    messages = []
    
    for tenant in tenants:
        for i in range(3):
            msg = WelcomeMessage(
                tenant_id=tenant.id,
                content=fake.sentence(),
                trigger_type=random.choice(trigger_types),
                trigger_value=str(random.randint(10, 60)) if random.random() > 0.5 else None,
                sort_order=i,
                is_active=True,
                created_at=datetime.now(),
                updated_at=datetime.now()
            )
            messages.append(msg)
    
    db.session.add_all(messages)
    db.session.commit()
    print(f"✅ 已创建 {len(messages)} 条欢迎语")

def generate_all():
    """生成所有测试数据"""
    print("=" * 50)
    print("🚀 开始生成测试数据...")
    print("=" * 50)
    
    with app.app_context():
        # 清空现有数据（可选）
        # print("⚠️  清空现有数据...")
        # for table in [ApiCall, Message, Conversation, User, Agent, Tenant, 
        #              KnowledgeBase, OperationLog, LoginLog, QuickReply, WelcomeMessage]:
        #     db.session.execute(table.__table__.delete())
        # db.session.commit()
        
        # 生成基础数据
        admins = generate_admins(3)
        roles = generate_roles()
        permissions = generate_permissions()
        
        # 生成租户相关数据
        tenants = generate_tenants(5)
        agents = generate_agents(tenants, 3)
        users = generate_users(tenants, 8)
        conversations = generate_conversations(tenants, users, agents, 15)
        generate_messages(conversations, 6)
        
        # 生成其他数据
        generate_knowledge_base(tenants, 8)
        generate_api_calls(tenants, 30)
        generate_logs(admins, tenants, 50)
        generate_system_configs()
        generate_quick_replies(tenants, agents)
        generate_welcome_messages(tenants)
        
        print("=" * 50)
        print("✅ 所有测试数据生成完成！")
        print("=" * 50)
        print("\n📊 数据统计:")
        print(f"   - 管理员: {len(admins)}")
        print(f"   - 角色: {len(roles)}")
        print(f"   - 权限: {len(permissions)}")
        print(f"   - 租户: {len(tenants)}")
        print(f"   - 客服: {len(agents)}")
        print(f"   - 用户: {len(users)}")
        print(f"   - 对话: {len(conversations)}")
        print("=" * 50)

if __name__ == '__main__':
    generate_all()