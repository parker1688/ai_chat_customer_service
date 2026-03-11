import random
from datetime import datetime

from extensions import db, redis_client
from models import Agent, Tenant, TenantAgentConfig


class AgentService:

    SESSION_KEY = "chat:session:agent"

    # =============================
    # 客服管理
    # =============================

    def get_agents(self, tenant_id=None, status=None, search=None, page=1, per_page=20):
        """
        获取客服列表
        - 如果 tenant_id 为 None，则获取所有租户的客服（admin用）
        - 如果指定 tenant_id，则只获取该租户的客服
        """
        query = Agent.query

        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        
        if status is not None:
            query = query.filter_by(status=status)
        
        if search:
            query = query.filter(
                db.or_(
                    Agent.username.ilike(f"%{search}%"),
                    Agent.nickname.ilike(f"%{search}%"),
                    Agent.tenant.has(Tenant.platform_name.ilike(f"%{search}%"))
                )
            )

        pagination = query.order_by(Agent.id.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )

        return pagination

    def get_agent(self, agent_id):
        """获取单个客服"""
        return Agent.query.get(agent_id)

    def create_agent(self, data, created_by):
        """
        创建客服
        data 需要包含: tenant_id, username, password, nickname
        可选: ip_whitelist, avatar, welcome_message, max_concurrent, gender, personality, style_tags
        """
        # 检查用户名是否已存在
        if Agent.query.filter_by(username=data.get("username")).first():
            raise ValueError("用户名已存在")

        # 检查租户是否存在
        tenant = Tenant.query.get(data.get("tenant_id"))
        if not tenant:
            raise ValueError("租户不存在")

        agent = Agent(
            tenant_id=data["tenant_id"],
            username=data["username"],
            nickname=data.get("nickname", data["username"]),
            ip_whitelist=data.get("ip_whitelist"),
            avatar=data.get("avatar"),
            welcome_message=data.get("welcome_message", "您好，我是客服助手，有什么可以帮您的吗？"),
            max_concurrent=data.get("max_concurrent", 10),
            gender=data.get("gender"),
            personality=data.get("personality", {}),
            style_tags=data.get("style_tags", []),
            active_time_start=data.get("active_time_start"),
            active_time_end=data.get("active_time_end"),
            priority=data.get("priority", 10),
            status=3,  # 默认离线
            created_by=created_by
        )
        
        # 设置密码
        agent.set_password(data["password"])

        db.session.add(agent)
        db.session.commit()

        return agent

    def update_agent(self, agent_id, data):
        """更新客服信息"""
        agent = self.get_agent(agent_id)
        if not agent:
            return None

        # 可更新的字段
        updatable_fields = [
            'nickname', 'ip_whitelist', 'avatar', 'welcome_message',
            'max_concurrent', 'gender', 'personality', 'style_tags',
            'active_time_start', 'active_time_end', 'priority'
        ]

        for field in updatable_fields:
            if field in data:
                setattr(agent, field, data[field])

        # 密码更新
        if data.get("password"):
            agent.set_password(data["password"])

        # 状态更新
        if data.get("status") is not None:
            agent.status = data["status"]

        agent.updated_at = datetime.utcnow()
        db.session.commit()

        return agent

    def delete_agent(self, agent_id):
        """删除客服"""
        agent = self.get_agent(agent_id)
        if not agent:
            return False

        db.session.delete(agent)
        db.session.commit()
        return True

    def update_status(self, agent_id, status):
        """更新客服状态"""
        agent = self.get_agent(agent_id)
        if not agent:
            return None

        agent.status = status
        agent.updated_at = datetime.utcnow()
        db.session.commit()
        return agent

    # =============================
    # 客服认证
    # =============================

    def verify_credentials(self, username, password, client_ip=None):
        """验证客服登录凭证，并检查IP白名单"""
        agent = Agent.query.filter_by(username=username).first()
        
        if not agent:
            return None
            
        if not agent.check_password(password):
            return None
            
        if agent.status == 4:  # 禁用
            return None
            
        # 验证IP白名单
        if not agent.verify_ip(client_ip):
            raise ValueError(f"IP {client_ip} 不在白名单中")
            
        return agent

    def record_login(self, agent_id, ip):
        """记录登录信息"""
        agent = self.get_agent(agent_id)
        if agent:
            agent.last_login = datetime.utcnow()
            agent.last_login_ip = ip
            db.session.commit()

    # =============================
    # 客服选择（原有功能）
    # =============================

    def select_agent(self, tenant_id, session_id, user_id, question, intent=None):
        """选择客服（原有逻辑）"""
        config = TenantAgentConfig.query.filter_by(tenant_id=tenant_id).first()

        if not config:
            return self.get_default_agent(tenant_id)

        # 会话保持
        if config.session_keep:
            cache_key = f"{self.SESSION_KEY}:{session_id}"
            agent_id = redis_client.client.get(cache_key)
            if agent_id:
                return self.get_agent(int(agent_id))

        # 根据策略选择
        if config.strategy == "time_based":
            agent = self.select_by_time(tenant_id)
        elif config.strategy == "intent_based":
            agent = self.select_by_intent(tenant_id, intent)
        else:
            agent = self.select_random(tenant_id)

        if not agent:
            agent = self.get_default_agent(tenant_id)

        # 缓存会话客服
        if config.session_keep and agent:
            redis_client.client.setex(
                f"{self.SESSION_KEY}:{session_id}",
                3600,
                agent.id
            )

        if agent:
            self.update_usage_stats(agent.id)

        return agent

    def select_by_time(self, tenant_id):
        """按时间选择"""
        now = datetime.utcnow().time()
        agents = Agent.get_available_by_time(tenant_id, now)
        return agents[0] if agents else None

    def select_random(self, tenant_id):
        """加权随机选择"""
        agents = Agent.query.filter_by(
            tenant_id=tenant_id,
            status=1
        ).all()

        if not agents:
            return None

        weights = [agent.priority or 1 for agent in agents]
        return random.choices(agents, weights=weights, k=1)[0]

    def select_by_intent(self, tenant_id, intent):
        """按意图选择"""
        agents = Agent.query.filter_by(
            tenant_id=tenant_id,
            status=1
        ).all()

        if not intent:
            return self.select_random(tenant_id)

        for agent in agents:
            if agent.style_tags and intent in agent.style_tags:
                return agent

        return self.select_random(tenant_id)

    def get_default_agent(self, tenant_id):
        """获取默认客服"""
        config = TenantAgentConfig.query.filter_by(tenant_id=tenant_id).first()
        if config and config.default_agent_id:
            return self.get_agent(config.default_agent_id)

        return Agent.query.filter_by(
            tenant_id=tenant_id,
            status=1
        ).order_by(Agent.priority.desc()).first()

    def update_usage_stats(self, agent_id):
        """更新使用统计"""
        agent = self.get_agent(agent_id)
        if agent:
            agent.usage_count += 1
            agent.last_used = datetime.utcnow()
            db.session.commit()

    # =============================
    # 初始化
    # =============================

    def create_default_agents(self, tenant_id):
        """创建默认客服"""
        agents = [
            {
                "username": f"agent_{tenant_id}_01",
                "nickname": "小助手",
                "gender": "female",
                "priority": 10,
                "style_tags": ["通用"]
            },
            {
                "username": f"agent_{tenant_id}_02",
                "nickname": "专业客服",
                "gender": "male",
                "priority": 8,
                "style_tags": ["充值", "提现", "账单"]
            },
            {
                "username": f"agent_{tenant_id}_03",
                "nickname": "游戏助手",
                "gender": "female",
                "priority": 6,
                "style_tags": ["游戏规则", "玩法"]
            }
        ]

        created = []
        default_password = "123456"  # 默认密码，建议创建后修改

        for data in agents:
            data["tenant_id"] = tenant_id
            data["password"] = default_password
            data["nickname"] = data.pop("nickname", data["username"])
            agent = self.create_agent(data, created_by=1)
            created.append(agent)

        return created