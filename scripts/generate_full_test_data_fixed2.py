#!/usr/bin/env python
"""
完整测试数据生成脚本 - 修复版2（去掉 roles 的 status 字段）
"""

import sys
import os
import random
import string
from datetime import datetime, timedelta
from sqlalchemy import text

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import create_app
from extensions import db
from models import (
    Admin, Tenant, Agent, User, Conversation, Message,
    KnowledgeBase, Role, ApiCall, LoginLog, OperationLog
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

def random_ip():
    return f"{random.randint(1,255)}.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,255)}"

def random_name():
    first_names = ['张', '王', '李', '刘', '陈', '赵', '孙', '周', '吴', '郑']
    last_names = ['伟', '强', '丽', '敏', '静', '涛', '军', '勇', '杰', '娜']
    return random.choice(first_names) + random.choice(last_names)

def random_company():
    prefixes = ['科技', '网络', '信息', '数据', '智能', '云']
    suffixes = ['有限公司', '集团', '科技公司', '工作室']
    return random.choice(prefixes) + random.choice(suffixes)

def random_text():
    return "这是一条测试数据，用于填充数据库。"

def random_datetime(start_year=2024):
    start = datetime(start_year, 1, 1)
    end = datetime.now()
    return start + timedelta(seconds=random.randint(0, int((end - start).total_seconds())))

def random_user_agent():
    agents = [
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Mozilla/5.0 (iPhone; CPU iPhone OS 14_0 like Mac OS X) AppleWebKit/605.1.15',
        'Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36'
    ]
    return random.choice(agents)

def generate_admins(count=2):
    """生成管理员数据"""
    print(f"📝 生成 {count} 个管理员...")
    admins = []
    admins.append(Admin(
        username='admin',
        password_hash=generate_password_hash('admin123'),
        real_name='超级管理员',
        email='admin@example.com',
        phone='13800138000',
        role='super_admin',
        status=1,
        last_login=datetime.now(),
        last_login_ip='127.0.0.1',
        created_at=datetime.now(),
        updated_at=datetime.now()
    ))
    
    for i in range(1, count):
        admin = Admin(
            username=f"admin{i+1}",
            password_hash=generate_password_hash('admin123'),
            real_name=random_name(),
            email=random_email(),
            phone=random_phone(),
            role=random.choice(['business', 'normal']),
            status=1,
            last_login=random_datetime(),
            last_login_ip=random_ip(),
            created_at=random_datetime(),
            updated_at=datetime.now()
        )
        admins.append(admin)
    
    db.session.add_all(admins)
    db.session.commit()
    print(f"✅ 已创建 {len(admins)} 个管理员")
    return admins

def generate_roles():
    """生成角色数据 - 去掉 status 字段"""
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

def generate_tenants(roles, count=3):
    """生成租户数据"""
    print(f"📝 生成 {count} 个租户...")
    tenants = []
    
    for i in range(count):
        start_date = datetime.now() - timedelta(days=random.randint(30, 365))
        end_date = start_date + timedelta(days=random.randint(365, 730))
        
        tenant = Tenant(
            app_id=random_string(16),
            app_secret=random_string(32),
            platform_name=random_company(),
            platform_code=f"TEN{random_string(6).upper()}",
            contact_name=random_name(),
            contact_email=random_email(),
            contact_phone=random_phone(),
            merchant_no=f"M{random_string(15).upper()}",
            api_key=random_string(32),
            api_ip_whitelist=f"{random_ip()},{random_ip()}",
            username=f"tenant_{random_string(6)}",
            password_hash=generate_password_hash('tenant123'),
            role_id=random.choice(roles).id if roles else None,
            plan_type=random.choice(['free', 'pro', 'enterprise']),
            status=random.choice([1, 2]),
            daily_quota=random.choice([1000, 5000, 10000, 50000]),
            monthly_quota=random.choice([30000, 150000, 300000]),
            billing_type=random.choice(['prepaid', 'postpaid']),
            unit_price=random.choice([0.01, 0.02, 0.05]),
            balance=random.randint(0, 10000) / 100,
            start_date=start_date.date(),
            end_date=end_date.date(),
            remark=f"测试租户{i+1}",
            created_by=1,
            created_at=start_date,
            updated_at=datetime.now()
        )
        tenants.append(tenant)
    
    db.session.add_all(tenants)
    db.session.commit()
    print(f"✅ 已创建 {len(tenants)} 个租户")
    return tenants

def generate_agents(tenants, admins, count_per_tenant=3):
    """生成客服数据"""
    print(f"📝 为每个租户生成 {count_per_tenant} 个客服...")
    agents = []
    
    for tenant in tenants:
        for i in range(count_per_tenant):
            agent = Agent(
                username=f"agent_{random_string(6)}",
                password_hash=generate_password_hash('agent123'),
                nickname=f"客服{random_name()}",
                tenant_id=tenant.id,
                status=random.choice([1, 2]),
                ip_whitelist=random_ip(),
                avatar=f"https://i.pravatar.cc/150?u={random_string(8)}",
                welcome_message=f"您好，我是客服{i+1}，请问有什么可以帮助您？",
                max_concurrent=random.choice([3, 5, 10]),
                current_concurrent=random.randint(0, 5),
                gender=random.choice(['male', 'female']),
                personality={'style': random.choice(['热情', '专业', '耐心'])},
                style_tags=','.join(random.sample(['专业', '耐心', '高效', '友善'], k=2)),
                active_time_start=datetime.strptime('09:00', '%H:%M').time(),
                active_time_end=datetime.strptime('18:00', '%H:%M').time(),
                priority=random.randint(1, 5),
                usage_count=random.randint(10, 1000),
                avg_rating=round(random.uniform(3.5, 5.0), 1),
                last_used=random_datetime(),
                last_login=random_datetime(),
                last_login_ip=random_ip(),
                created_at=random_datetime(),
                updated_at=datetime.now(),
                created_by=random.choice(admins).id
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
            last_seen = first_seen + timedelta(days=random.randint(1, 30))
            
            user = User(
                tenant_id=tenant.id,
                user_id=f"user_{random_string(8)}",
                original_user_id=f"orig_{random_string(8)}",
                api_key=random_string(32) if random.random() > 0.3 else None,
                api_key_expires_at=datetime.now() + timedelta(days=30) if random.random() > 0.5 else None,
                nickname=f"用户{i+1}",
                avatar=f"https://i.pravatar.cc/150?u={random_string(8)}",
                email=random_email(),
                phone=random_phone(),
                extra_info={'source': random.choice(['web', 'app', 'wechat'])},
                tags=','.join(random.sample(['新用户', '活跃', 'VIP', '投诉'], k=random.randint(1, 3))),
                profile={'level': random.choice(['L1', 'L2', 'L3'])},
                user_level=random.choice(['normal', 'vip', 'gold']),
                total_conversations=random.randint(1, 50),
                total_messages=random.randint(10, 500),
                avg_response_time=random.randint(5, 60),
                total_recharge=random.randint(0, 5000) / 100,
                total_withdraw=random.randint(0, 2000) / 100,
                last_recharge_time=first_seen + timedelta(days=random.randint(1, 10)) if random.random() > 0.3 else None,
                last_withdraw_time=first_seen + timedelta(days=random.randint(1, 10)) if random.random() > 0.2 else None,
                game_id=f"game_{random_string(8)}" if random.random() > 0.5 else None,
                game_level=random.randint(1, 100) if random.random() > 0.5 else None,
                game_server=f"S{random.randint(1, 10)}" if random.random() > 0.5 else None,
                first_seen=first_seen,
                last_seen=last_seen,
                last_message_time=last_seen - timedelta(hours=random.randint(1, 24)),
                is_online=random.choice([True, False]),
                status=random.choice(['active', 'inactive', 'banned'])
            )
            users.append(user)
    
    db.session.add_all(users)
    db.session.commit()
    print(f"✅ 已创建 {len(users)} 个用户")
    return users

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
            last_message_time = created_at + timedelta(minutes=random.randint(5, 60))
            
            conv = Conversation(
                tenant_id=tenant.id,
                agent_id=random.choice(tenant_agents).id if random.random() > 0.2 else None,
                user_id=random.choice(tenant_users).user_id,
                session_id=f"session_{random_string(20)}",
                question=f"用户咨询问题{i+1}",
                answer=f"客服回答内容{i+1}",
                intent_type=random.choice(intents),
                intent_confidence=random.uniform(0.7, 1.0),
                response_time=random.randint(1000, 30000),
                user_rating=random.choice([1, 2, 3, 4, 5, None]),
                user_feedback=random_text()[:50] if random.random() > 0.7 else None,
                resolved=random.choice([True, False]),
                need_human=random.choice([True, False]),
                created_at=created_at,
                status=random.choice(statuses),
                user_info={'browser': 'Chrome', 'ip': random_ip()},
                last_message=random_text()[:100],
                last_message_time=last_message_time,
                last_user_activity=last_message_time - timedelta(minutes=random.randint(1, 10)),
                message_count=random.randint(2, 20)
            )
            conversations.append(conv)
    
    db.session.add_all(conversations)
    db.session.commit()
    print(f"✅ 已创建 {len(conversations)} 个对话")
    return conversations

def generate_messages(conversations):
    """生成消息数据"""
    print(f"📝 为每个对话生成消息...")
    messages = []
    
    for conv in conversations:
        msg_count = random.randint(3, 10)
        for i in range(msg_count):
            direction = random.choice(['user', 'agent'])
            msg = Message(
                conversation_id=conv.id,
                direction=direction,
                sender_id=conv.user_id if direction == 'user' else str(conv.agent_id) if conv.agent_id else 'system',
                sender_name=random_name(),
                sender_avatar=f"https://i.pravatar.cc/150?u={random_string(8)}",
                content=f"消息内容{i+1}: {random_text()}",
                content_type='text',
                attachments=[{'type': 'image', 'url': 'http://example.com/image.jpg'}] if random.random() > 0.8 else None,
                status='sent',
                created_at=conv.created_at + timedelta(seconds=random.randint(10, 300) * i)
            )
            messages.append(msg)
    
    db.session.add_all(messages)
    db.session.commit()
    print(f"✅ 已创建 {len(messages)} 条消息")

def generate_api_calls(tenants, count_per_tenant=20):
    """生成API调用记录"""
    print(f"📝 生成API调用记录...")
    
    api_names = ['chat.send', 'user.login', 'knowledge.search', 'stats.get', 'conversation.list']
    calls = []
    
    for tenant in tenants:
        for i in range(count_per_tenant):
            call = ApiCall(
                tenant_id=tenant.id,
                api_name=random.choice(api_names),
                tokens_used=random.randint(10, 1000),
                cost=random.uniform(0.01, 1.0),
                response_time=random.randint(10, 500),
                status_code=random.choice([200, 200, 200, 201, 400, 401, 404]),
                cached=random.choice([True, False]),
                created_at=random_datetime()
            )
            calls.append(call)
    
    db.session.add_all(calls)
    db.session.commit()
    print(f"✅ 已创建 {len(calls)} 条API调用记录")

def generate_login_logs(admins, tenants, count=30):
    """生成登录日志"""
    print(f"📝 生成登录日志...")
    logs = []
    
    # 管理员登录日志
    for admin in admins:
        for i in range(random.randint(5, 10)):
            log = LoginLog(
                username=admin.username,
                user_type='admin',
                user_id=admin.id,
                login_time=random_datetime(),
                ip_address=random_ip(),
                user_agent=random_user_agent(),
                device=random.choice(['PC', 'Mac', 'iPhone', 'Android']),
                browser=random.choice(['Chrome', 'Firefox', 'Safari']),
                os=random.choice(['Windows', 'macOS', 'iOS', 'Android']),
                status=random.choice(['success', 'failed']),
                fail_reason='密码错误' if random.random() > 0.8 else None,
                session_id=f"session_{random_string(32)}",
                token=f"token_{random_string(64)}" if random.random() > 0.3 else None,
                location=f"{random.choice(['北京', '上海', '广州', '深圳'])}"
            )
            logs.append(log)
    
    # 租户登录日志
    for tenant in tenants:
        for i in range(random.randint(3, 8)):
            log = LoginLog(
                username=tenant.username,
                user_type='tenant',
                user_id=tenant.id,
                login_time=random_datetime(),
                ip_address=random_ip(),
                user_agent=random_user_agent(),
                device=random.choice(['PC', 'Mac', 'iPhone', 'Android']),
                browser=random.choice(['Chrome', 'Firefox', 'Safari']),
                os=random.choice(['Windows', 'macOS', 'iOS', 'Android']),
                status='success',
                session_id=f"session_{random_string(32)}",
                token=f"token_{random_string(64)}",
                location=f"{random.choice(['北京', '上海', '广州', '深圳'])}"
            )
            logs.append(log)
    
    db.session.add_all(logs)
    db.session.commit()
    print(f"✅ 已创建 {len(logs)} 条登录日志")

def generate_operation_logs(admins, tenants, count=50):
    """生成操作日志"""
    print(f"📝 生成操作日志...")
    
    modules = ['user', 'tenant', 'agent', 'conversation', 'knowledge']
    actions = ['create', 'update', 'delete', 'view', 'export']
    logs = []
    
    for i in range(count):
        operator = random.choice(['admin', 'tenant'])
        operator_id = random.choice(admins).id if operator == 'admin' else random.choice(tenants).id
        
        log = OperationLog(
            operator=f"{operator}_{random_name()}",
            operator_type=operator,
            operator_id=operator_id,
            operation_time=random_datetime(),
            module=random.choice(modules),
            action=random.choice(actions),
            resource_type=random.choice(modules),
            resource_id=random.randint(1, 100),
            resource_name=f"资源{random.randint(1, 100)}",
            description=f"执行了{random.choice(actions)}操作",
            detail={'params': {'id': random.randint(1, 100)}},
            ip_address=random_ip(),
            user_agent=random_user_agent(),
            status=random.choice(['success', 'failed']),
            error_message='操作失败' if random.random() > 0.9 else None,
            request_method=random.choice(['GET', 'POST', 'PUT', 'DELETE']),
            request_path=f"/api/{random.choice(modules)}/{random.randint(1,100)}",
            request_id=f"req_{random_string(16)}"
        )
        logs.append(log)
    
    db.session.add_all(logs)
    db.session.commit()
    print(f"✅ 已创建 {len(logs)} 条操作日志")

def generate_all():
    """生成所有测试数据"""
    print("=" * 50)
    print("🚀 开始生成完整测试数据...")
    print("=" * 50)
    
    with app.app_context():
        # 清空现有数据（按外键依赖顺序）
        print("🧹 清空现有数据...")
        db.session.execute(text('TRUNCATE TABLE operation_logs CASCADE'))
        db.session.execute(text('TRUNCATE TABLE login_logs CASCADE'))
        db.session.execute(text('TRUNCATE TABLE api_calls CASCADE'))
        db.session.execute(text('TRUNCATE TABLE messages CASCADE'))
        db.session.execute(text('TRUNCATE TABLE conversations CASCADE'))
        db.session.execute(text('TRUNCATE TABLE users CASCADE'))
        db.session.execute(text('TRUNCATE TABLE agents CASCADE'))
        db.session.execute(text('TRUNCATE TABLE knowledge_base CASCADE'))
        db.session.execute(text('TRUNCATE TABLE tenants CASCADE'))
        db.session.execute(text('TRUNCATE TABLE roles CASCADE'))
        db.session.execute(text('TRUNCATE TABLE admins CASCADE'))
        db.session.commit()
        
        # 生成基础数据
        admins = generate_admins(2)
        roles = generate_roles()
        tenants = generate_tenants(roles, 3)
        
        # 生成业务数据
        agents = generate_agents(tenants, admins, 3)
        users = generate_users(tenants, 8)
        conversations = generate_conversations(tenants, users, agents, 10)
        
        if conversations:
            generate_messages(conversations)
        
        generate_api_calls(tenants, 15)
        generate_login_logs(admins, tenants, 30)
        generate_operation_logs(admins, tenants, 40)
        
        print("=" * 50)
        print("✅ 完整测试数据生成完成！")
        print("=" * 50)
        
        print("\n📊 数据统计:")
        print(f"   - 管理员: {Admin.query.count()}")
        print(f"   - 角色: {Role.query.count()}")
        print(f"   - 租户: {Tenant.query.count()}")
        print(f"   - 客服: {Agent.query.count()}")
        print(f"   - 用户: {User.query.count()}")
        print(f"   - 对话: {Conversation.query.count()}")
        print(f"   - 消息: {Message.query.count()}")
        print("=" * 50)

if __name__ == '__main__':
    generate_all()
