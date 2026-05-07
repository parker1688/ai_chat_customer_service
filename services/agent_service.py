import random
from datetime import datetime, time as time_type

from extensions import db, redis_client
from core.cache import bump_stats_cache_version
from models import Agent, Conversation, Tenant, TenantAgentConfig


def _parse_time(value):
    """将字符串 'HH:MM' 或 'HH:MM:SS' 转为 datetime.time，已是 time 对象则直接返回"""
    if value is None:
        return None
    if isinstance(value, time_type):
        return value
    parts = str(value).split(":")
    h, m = int(parts[0]), int(parts[1])
    s = int(parts[2]) if len(parts) > 2 else 0
    return time_type(h, m, s)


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
        return db.session.get(Agent, agent_id)

    def get_agent_by_username(self, username):
        """根据用户名获取客服"""
        return Agent.query.filter_by(username=username).first()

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
        tenant = db.session.get(Tenant, data.get("tenant_id"))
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
            active_time_start=_parse_time(data.get("active_time_start")),
            active_time_end=_parse_time(data.get("active_time_end")),
            priority=data.get("priority", 10),
            status=3,  # 默认离线
            created_by=created_by
        )
        
        # 设置密码
        agent.set_password(data["password"])

        db.session.add(agent)
        db.session.commit()
        bump_stats_cache_version(tenant_id=agent.tenant_id)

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
                if field in ('active_time_start', 'active_time_end'):
                    setattr(agent, field, _parse_time(data[field]))
                else:
                    setattr(agent, field, data[field])

        # 密码更新
        if data.get("password"):
            agent.set_password(data["password"])

        # 状态更新
        if data.get("status") is not None:
            agent.status = data["status"]

        agent.updated_at = datetime.utcnow()
        db.session.commit()
        bump_stats_cache_version(tenant_id=agent.tenant_id)

        return agent

    def delete_agent(self, agent_id):
        """删除客服"""
        agent = self.get_agent(agent_id)
        if not agent:
            return False

        db.session.delete(agent)
        db.session.commit()
        bump_stats_cache_version(tenant_id=agent.tenant_id)
        return True

    def update_status(self, agent_id, status):
        """更新客服状态"""
        agent = self.get_agent(agent_id)
        if not agent:
            return None

        agent.status = status
        agent.updated_at = datetime.utcnow()
        db.session.commit()
        bump_stats_cache_version(tenant_id=agent.tenant_id)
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
        """选择客服（修复版）"""
        config = TenantAgentConfig.query.filter_by(tenant_id=tenant_id).first()

        # 会话保持
        if config and config.session_keep and session_id and redis_client:
            cache_key = f"{self.SESSION_KEY}:{session_id}"
            try:
                agent_id = redis_client.get(cache_key)
                if agent_id:
                    agent = self.get_agent(int(agent_id))
                    if agent and agent.status == 1:
                        return agent
            except Exception:
                pass

        # 根据策略选择
        agent = None
        if config and config.strategy == "time_based":
            agent = self.select_by_time(tenant_id)
        elif config and config.strategy == "intent_based":
            agent = self.select_by_intent(tenant_id, intent)
        else:
            # 默认：优先级最高的可接待在线客服
            agent = self.select_random(tenant_id)

        if not agent:
            agent = self.get_default_agent(tenant_id)

        # 缓存会话客服
        if config and config.session_keep and session_id and agent and redis_client:
            try:
                redis_client.setex(
                    f"{self.SESSION_KEY}:{session_id}",
                    3600,
                    agent.id
                )
            except Exception:
                pass

        if agent:
            self.update_usage_stats(agent.id)

        return agent

    def select_by_time(self, tenant_id):
        """按时间选择"""
        now = datetime.utcnow().time()
        agents = Agent.get_available_by_time(tenant_id, now)
        agents = self._filter_assignable_agents(agents)
        return agents[0] if agents else None

    def select_random(self, tenant_id):
        """加权随机选择"""
        agents = self._list_assignable_online_agents(tenant_id)

        if not agents:
            return None

        weights = [agent.priority or 1 for agent in agents]
        return random.choices(agents, weights=weights, k=1)[0]

    def select_by_intent(self, tenant_id, intent):
        """按意图选择"""
        agents = self._list_assignable_online_agents(tenant_id)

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
            default_agent = self.get_agent(config.default_agent_id)
            if default_agent and self._is_agent_assignable(default_agent):
                return default_agent

        agents = self._list_assignable_online_agents(tenant_id)
        return agents[0] if agents else None

    def _is_agent_assignable(self, agent):
        if not agent or agent.status != 1:
            return False
        max_load = max(agent.max_concurrent or 0, 0)
        if max_load <= 0:
            return False

        current_load = Conversation.query.filter_by(
            tenant_id=agent.tenant_id,
            agent_id=agent.id,
            status="active",
        ).count()
        return current_load < max_load

    def _filter_assignable_agents(self, agents):
        return [agent for agent in agents if self._is_agent_assignable(agent)]

    def _list_assignable_online_agents(self, tenant_id):
        agents = Agent.query.filter_by(
            tenant_id=tenant_id,
            status=1,
        ).order_by(Agent.priority.desc()).all()
        return self._filter_assignable_agents(agents)

    def update_usage_stats(self, agent_id):
        """更新使用统计"""
        agent = self.get_agent(agent_id)
        if agent:
            agent.usage_count += 1
            agent.last_used = datetime.utcnow()
            db.session.commit()

    def select_agent_for_user(self, tenant_id, session_id, user_id, question, intent=None):
        """兼容旧调度器调用，内部复用 select_agent。"""
        return self.select_agent(
            tenant_id=tenant_id,
            session_id=session_id,
            user_id=user_id,
            question=question,
            intent=intent,
        )

    def assign_conversation(self, agent_id, conversation_id):
        """将会话分配给客服。"""
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return None

        conversation.agent_id = agent_id
        if conversation.status == "pending":
            conversation.status = "active"
        db.session.commit()
        return conversation

    def get_available_agents(self, tenant_id):
        """获取租户下可接待的在线客服。"""
        agents = Agent.query.filter_by(
            tenant_id=tenant_id,
            status=1,
        ).order_by(Agent.priority.desc()).all()

        available = []
        for agent in agents:
            current_load = Conversation.query.filter_by(
                tenant_id=tenant_id,
                agent_id=agent.id,
                status="active",
            ).count()
            max_load = max(agent.max_concurrent or 0, 0)
            if max_load <= 0:
                continue
            if current_load >= max_load:
                continue

            available.append({
                "agent": agent,
                "current_load": current_load,
                "max_load": max_load,
                "load_ratio": current_load / max_load,
            })

        return available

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
            agent = self.create_agent(data, created_by=None)
            created.append(agent)

        return created


agent_service = AgentService()