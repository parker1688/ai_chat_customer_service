"""
聊天管理服务 - 增强版
包含会话管理、消息处理、常用语、欢迎语等功能
"""
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Any
from flask import current_app

from extensions import db
from models import Conversation, Message, QuickReply, WelcomeMessage, User
from utils.sensitive_words import sensitive_filter
from utils.security import XSSFilter, SecurityUtils
from services.ai_router import chat as ai_chat
from services.knowledge_service import KnowledgeService


class ChatAdminService:
    """聊天管理服务"""
    
    def __init__(self):
        self.knowledge_service = KnowledgeService()
    
    # ===================================
    # 会话管理
    # ===================================
    
    def get_conversations(self, tenant_id: int = None, status: str = None,
                          search: str = None, start_date: datetime = None,
                          end_date: datetime = None, page: int = 1,
                          per_page: int = 20) -> Dict:
        """
        获取会话列表
        
        Args:
            tenant_id: 租户ID
            status: 会话状态
            search: 搜索关键词
            start_date: 开始日期
            end_date: 结束日期
            page: 页码
            per_page: 每页数量
            
        Returns:
            分页结果
        """
        query = Conversation.query
        
        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        
        if status:
            if status == 'unresolved':
                query = query.filter_by(resolved=False)
            elif status != 'all':
                query = query.filter_by(status=status)
        
        if search:
            query = query.filter(
                db.or_(
                    Conversation.user_id.ilike(f'%{search}%'),
                    Conversation.question.ilike(f'%{search}%'),
                    Conversation.answer.ilike(f'%{search}%')
                )
            )
        
        if start_date:
            query = query.filter(Conversation.created_at >= start_date)
        
        if end_date:
            query = query.filter(Conversation.created_at <= end_date)
        
        # 按最后消息时间排序
        query = query.order_by(Conversation.last_message_time.desc().nulls_last())
        
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        items = []
        for conv in pagination.items:
            conv_dict = conv.to_dict()
            
            # 获取未读消息数（如果方向是user且status不是sent）
            unread_count = Message.query.filter_by(
                conversation_id=conv.id,
                direction='user',
                status='sent'
            ).count()
            
            conv_dict['unread_count'] = unread_count
            items.append(conv_dict)
        
        return {
            'items': items,
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        }
    
    def get_conversation_detail(self, conversation_id: int) -> Optional[Dict]:
        """
        获取会话详情
        
        Args:
            conversation_id: 会话ID
            
        Returns:
            会话详情
        """
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return None
        
        return conversation.to_detail_dict()
    
    def get_conversation_messages(self, conversation_id: int,
                                  page: int = 1, per_page: int = 50) -> Optional[Dict]:
        """
        获取会话消息列表
        
        Args:
            conversation_id: 会话ID
            page: 页码
            per_page: 每页数量
            
        Returns:
            分页消息列表
        """
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return None
        
        # 获取消息
        query = Message.query.filter_by(conversation_id=conversation_id)
        query = query.order_by(Message.created_at.asc())
        
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        # 标记用户消息为已读
        Message.query.filter_by(
            conversation_id=conversation_id,
            direction='user',
            status='sent'
        ).update({'status': 'read'})
        db.session.commit()
        
        return {
            'items': [msg.to_dict() for msg in pagination.items],
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        }
    
    def update_conversation_status(self, conversation_id: int,
                                   status: str) -> Optional[Conversation]:
        """
        更新会话状态
        
        Args:
            conversation_id: 会话ID
            status: 新状态
            
        Returns:
            更新后的会话
        """
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return None
        
        conversation.status = status
        if status == 'closed':
            conversation.ended_at = datetime.utcnow()
        
        db.session.commit()
        return conversation
    
    def get_or_create_conversation(self, tenant_id: int, original_user_id: str,
                                  user_info: dict = None, agent_id: int = None) -> Conversation:
        """
        获取或创建会话
        
        Args:
            tenant_id: 租户ID
            original_user_id: 原始用户ID
            user_info: 用户信息
            agent_id: 客服ID
            
        Returns:
            会话对象
        """
        # 获取或创建用户
        user = User.get_or_create(
            tenant_id=tenant_id,
            original_user_id=original_user_id,
            user_info=user_info
        )
        
        # 查找活动会话
        conversation = Conversation.query.filter_by(
            tenant_id=tenant_id,
            user_id=user.user_id,
            status='active'
        ).order_by(Conversation.created_at.desc()).first()
        
        if not conversation:
            # 创建新会话
            from services.agent_service import AgentService
            agent_service = AgentService()
            
            # 如果没有指定客服，自动分配
            if not agent_id:
                agent = agent_service.select_agent(
                    tenant_id=tenant_id,
                    session_id=None,
                    user_id=user.user_id,
                    question=None
                )
                agent_id = agent.id if agent else None
            
            conversation = Conversation(
                tenant_id=tenant_id,
                agent_id=agent_id,
                user_id=user.user_id,
                session_id=self._generate_session_id(tenant_id, user.user_id),
                status='active',
                user_info={
                    'nickname': user.nickname,
                    'avatar': user.avatar,
                    **user.extra_info
                }
            )
            db.session.add(conversation)
            db.session.commit()
        
        return conversation
    
    def _generate_session_id(self, tenant_id: int, user_id: str) -> str:
        """生成会话ID"""
        import hashlib
        import uuid
        raw = f"{tenant_id}:{user_id}:{uuid.uuid4()}"
        return hashlib.md5(raw.encode()).hexdigest()
    
    # ===================================
    # 消息处理
    # ===================================
    
    def send_user_message(self, conversation_id: int, content: str,
                          content_type: str = 'text') -> Optional[Dict]:
        """
        用户发送消息
        
        Args:
            conversation_id: 会话ID
            content: 消息内容
            content_type: 内容类型
            
        Returns:
            消息对象
        """
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return None
        
        # 安全过滤
        if content_type == 'text':
            # 敏感词过滤
            content = sensitive_filter.filter(content)
            # XSS过滤
            content = XSSFilter.escape_text(content)
        
        # 创建消息
        message = Message(
            conversation_id=conversation_id,
            direction='user',
            sender_id=conversation.user_id,
            sender_name=conversation.user_info.get('nickname') if conversation.user_info else None,
            sender_avatar=conversation.user_info.get('avatar') if conversation.user_info else None,
            content=content,
            content_type=content_type,
            status='sent'
        )
        db.session.add(message)
        
        # 更新会话
        conversation.last_message = content
        conversation.last_message_time = datetime.utcnow()
        conversation.message_count += 1
        
        # 更新用户统计
        if conversation.user:
            conversation.user.update_activity()
            conversation.user.increment_stats()
        
        db.session.commit()
        
        return message.to_dict()
    
    def send_agent_message(self, conversation_id: int, agent_id: int,
                        content: str, content_type: str = 'text') -> Optional[Dict]:
        """
        客服发送消息 - 修复版
    
        Args:
            conversation_id: 会话ID
            agent_id: 客服ID
            content: 消息内容
            content_type: 内容类型
        
        Returns:
            消息对象
        """
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return None
    
        # 从Agent表获取客服信息
        from models import Agent
        agent = db.session.get(Agent, agent_id)
    
        # 安全过滤
        if content_type == 'text':
            # 敏感词过滤（客服也要过滤）
            from utils.sensitive_words import sensitive_filter
            content = sensitive_filter.filter(content)
    
        # 获取客服名称
        agent_name = None
        if agent:
            agent_name = getattr(agent, 'nickname', None) or \
                        getattr(agent, 'username', None) or \
                        getattr(agent, 'name', None) or \
                        f'客服{agent_id}'
        else:
            agent_name = f'客服{agent_id}'
    
        # 获取客服头像
        agent_avatar = None
        if agent and hasattr(agent, 'avatar'):
            agent_avatar = agent.avatar
    
        # 创建消息
        message = Message(
            conversation_id=conversation_id,
            direction='agent',
            sender_id=str(agent_id),
            sender_name=agent_name,
            sender_avatar=agent_avatar,
            content=content,
            content_type=content_type,
            status='sent'
        )
        db.session.add(message)
    
        # 更新会话
        conversation.last_message = content
        conversation.last_message_time = datetime.utcnow()
        conversation.message_count += 1
    
        # 如果会话是pending状态，改为active
        if conversation.status == 'pending':
            conversation.status = 'active'
    
        db.session.commit()
    
        # 返回消息时添加 need_notify 字段
        msg_dict = message.to_dict()
        msg_dict['need_notify'] = True  # 客服消息需要播放提示音
        msg_dict['direction'] = 'agent'
        print(f"🔍 send_agent_message 成功: msg_id={message.id}, conv_id={conversation_id}")
        return msg_dict
    
    def send_ai_message(self, conversation_id: int, content: str,
                    content_type: str = 'text') -> Optional[Dict]:
        """
        AI发送消息
    
        Args:
            conversation_id: 会话ID
            content: 消息内容
            content_type: 内容类型
        
        Returns:
            消息对象
        """
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return None
    
        # 获取会话关联客服头像
        _ai_agent_avatar = None
        _ai_agent_name = 'AI客服'
        if conversation.agent_id:
            from models.agent import Agent as _AgentModel
            _ai_agent = db.session.get(_AgentModel, conversation.agent_id)
            if _ai_agent:
                _ai_agent_avatar = _ai_agent.avatar
                _ai_agent_name = _ai_agent.nickname or _ai_agent.username or 'AI客服'

        # 创建消息
        message = Message(
            conversation_id=conversation_id,
            direction='agent',
            sender_id='ai',
            sender_name=_ai_agent_name,
            sender_avatar=_ai_agent_avatar,
            content=content,
            content_type=content_type,
            status='sent'
        )
        db.session.add(message)
    
        # 更新会话
        conversation.last_message = content
        conversation.last_message_time = datetime.utcnow()
        conversation.message_count += 1
    
        db.session.commit()
    
        # 返回消息时添加 need_notify 字段
        msg_dict = message.to_dict()
        msg_dict['need_notify'] = True  # AI消息需要播放提示音
        msg_dict['direction'] = 'agent'
        return msg_dict
    
    def process_ai_response(self, conversation_id: int, user_message: str) -> Dict:
        """
        处理AI回复
        
        Args:
            conversation_id: 会话ID
            user_message: 用户消息
            
        Returns:
            AI回复内容
        """
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return {'error': '会话不存在'}
        
        # 先搜索知识库
        knowledge_results = self.knowledge_service.search(
            tenant_id=conversation.tenant_id,
            query=user_message,
            top_k=3
        )
        
        if knowledge_results:
            # 有知识库结果，使用知识库内容
            context = "\n".join([k['response'] for k in knowledge_results])
            prompt = f"请根据以下知识库内容回答用户问题：\n\n知识库：{context}\n\n用户问题：{user_message}"
            
            # 调用AI生成回答
            from services.llm_service import LLMService
            llm = LLMService()
            
            # 获取历史消息
            history = Message.query.filter_by(conversation_id=conversation_id)\
                .order_by(Message.created_at.asc())\
                .limit(10).all()
            
            history_messages = [
                {'role': 'user' if msg.direction == 'user' else 'assistant',
                 'content': msg.content}
                for msg in history
            ]
            
            answer = llm.chat_with_history(history_messages, prompt)
            
            if not answer:
                # AI失败，使用知识库直接回复
                answer = knowledge_results[0]['response']
        else:
            # 无知识库，直接调用AI
            from services.llm_service import LLMService
            llm = LLMService()
            
            answer = llm.chat(user_message)
            
            if not answer:
                # AI失败，返回默认回复
                answer = "知识库没有相关信息，请尝试联系人工客服。"
        
        # 保存AI回复
        self.send_ai_message(conversation_id, answer)
        
        return {
            'content': answer,
            'sender': 'AI客服',
            'knowledge_used': bool(knowledge_results)
        }
    
    # ===================================
    # 用户反馈
    # ===================================
    
    def save_feedback(self, conversation_id: int, rating: int,
                     feedback: str = None, resolved: bool = None) -> bool:
        """
        保存用户反馈
        
        Args:
            conversation_id: 会话ID
            rating: 评分
            feedback: 反馈内容
            resolved: 是否解决
            
        Returns:
            是否成功
        """
        conversation = db.session.get(Conversation, conversation_id)
        if not conversation:
            return False
        
        # 安全过滤
        if feedback:
            from utils.sensitive_words import sensitive_filter
            feedback = sensitive_filter.filter(feedback)
        
        conversation.user_rating = rating
        conversation.user_feedback = feedback
        if resolved is not None:
            conversation.resolved = resolved
            if resolved:
                conversation.status = 'resolved'
        
        db.session.commit()
        return True
    
    # ===================================
    # 常用语管理
    # ===================================
    
    def get_quick_replies(self, tenant_id: int = None, agent_id: int = None,
                          category: str = None) -> List[QuickReply]:
        """
        获取常用语列表
        
        Args:
            tenant_id: 租户ID
            agent_id: 客服ID
            category: 分类
            
        Returns:
            常用语列表
        """
        query = QuickReply.query.filter_by(is_active=True)
        
        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        
        if agent_id:
            query = query.filter(
                db.or_(
                    QuickReply.agent_id == agent_id,
                    QuickReply.agent_id == None
                )
            )
        
        if category:
            query = query.filter_by(category=category)
        
        return query.order_by(QuickReply.sort_order.asc()).all()
    
    def get_user_quick_replies(self, tenant_id: int, agent_id: int = None,
                              category: str = 'common') -> List[Dict]:
        """
        获取用户端常用语
        
        Args:
            tenant_id: 租户ID
            agent_id: 客服ID
            category: 分类
            
        Returns:
            常用语列表
        """
        replies = self.get_quick_replies(tenant_id, agent_id, category)
        return [{'title': r.title, 'content': r.content} for r in replies[:10]]
    
    def create_quick_reply(self, data: dict, created_by: int) -> Optional[QuickReply]:
        """
        创建常用语
        
        Args:
            data: 数据
            created_by: 创建人ID
            
        Returns:
            创建的常用语
        """
        # 安全过滤
        if data.get('content'):
            from utils.sensitive_words import sensitive_filter
            data['content'] = sensitive_filter.filter(data['content'])
        if data.get('title'):
            from utils.security import XSSFilter
            data['title'] = XSSFilter.escape_text(data['title'])
        
        reply = QuickReply(
            tenant_id=data['tenant_id'],
            agent_id=data.get('agent_id'),
            title=data['title'],
            content=data['content'],
            shortcut=data.get('shortcut'),
            category=data.get('category', 'common'),
            sort_order=data.get('sort_order', 0)
        )
        
        db.session.add(reply)
        db.session.commit()
        
        return reply
    
    def update_quick_reply(self, reply_id: int, data: dict) -> Optional[QuickReply]:
        """
        更新常用语
        
        Args:
            reply_id: 常用语ID
            data: 更新数据
            
        Returns:
            更新后的常用语
        """
        reply = db.session.get(QuickReply, reply_id)
        if not reply:
            return None
        
        # 安全过滤
        if data.get('content'):
            from utils.sensitive_words import sensitive_filter
            data['content'] = sensitive_filter.filter(data['content'])
        if data.get('title'):
            from utils.security import XSSFilter
            data['title'] = XSSFilter.escape_text(data['title'])
        
        for key, value in data.items():
            if hasattr(reply, key):
                setattr(reply, key, value)
        
        reply.updated_at = datetime.utcnow()
        db.session.commit()
        
        return reply
    
    def delete_quick_reply(self, reply_id: int) -> bool:
        """
        删除常用语
        
        Args:
            reply_id: 常用语ID
            
        Returns:
            是否成功
        """
        reply = db.session.get(QuickReply, reply_id)
        if not reply:
            return False
        
        db.session.delete(reply)
        db.session.commit()
        return True
    
    # ===================================
    # 欢迎语管理
    # ===================================
    
    def get_welcome_messages(self, tenant_id: int = None, agent_id: int = None) -> List[WelcomeMessage]:
        """
        获取欢迎语列表
        
        Args:
            tenant_id: 租户ID
            agent_id: 客服ID
            
        Returns:
            欢迎语列表
        """
        query = WelcomeMessage.query.filter_by(is_active=True)
        
        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        
        if agent_id:
            query = query.filter(
                db.or_(
                    WelcomeMessage.agent_id == agent_id,
                    WelcomeMessage.agent_id == None
                )
            )
        
        return query.order_by(WelcomeMessage.sort_order.asc()).all()
    
    def get_user_welcome_messages(self, tenant_id: int, agent_id: int = None) -> List[str]:
        """
        获取用户端欢迎语
        
        Args:
            tenant_id: 租户ID
            agent_id: 客服ID
            
        Returns:
            欢迎语内容列表
        """
        welcomes = self.get_welcome_messages(tenant_id, agent_id)
        
        # 按触发类型筛选
        result = []
        for w in welcomes:
            if w.trigger_type == 'first_visit':
                result.append(w.content)
            elif w.trigger_type == 'always':
                result.append(w.content)
            # 其他触发条件可以在这里处理
        
        return result
    
    def create_welcome_message(self, data: dict, created_by: int) -> Optional[WelcomeMessage]:
        """
        创建欢迎语
        
        Args:
            data: 数据
            created_by: 创建人ID
            
        Returns:
            创建的欢迎语
        """
        # 安全过滤
        if data.get('content'):
            from utils.sensitive_words import sensitive_filter
            data['content'] = sensitive_filter.filter(data['content'])
        
        welcome = WelcomeMessage(
            tenant_id=data['tenant_id'],
            agent_id=data.get('agent_id'),
            content=data['content'],
            trigger_type=data.get('trigger_type', 'first_visit'),
            trigger_value=data.get('trigger_value'),
            sort_order=data.get('sort_order', 0)
        )
        
        db.session.add(welcome)
        db.session.commit()
        
        return welcome
    
    def update_welcome_message(self, welcome_id: int, data: dict) -> Optional[WelcomeMessage]:
        """
        更新欢迎语
        
        Args:
            welcome_id: 欢迎语ID
            data: 更新数据
            
        Returns:
            更新后的欢迎语
        """
        welcome = db.session.get(WelcomeMessage, welcome_id)
        if not welcome:
            return None
        
        # 安全过滤
        if data.get('content'):
            from utils.sensitive_words import sensitive_filter
            data['content'] = sensitive_filter.filter(data['content'])
        
        for key, value in data.items():
            if hasattr(welcome, key):
                setattr(welcome, key, value)
        
        welcome.updated_at = datetime.utcnow()
        db.session.commit()
        
        return welcome
    
    def delete_welcome_message(self, welcome_id: int) -> bool:
        """
        删除欢迎语
        
        Args:
            welcome_id: 欢迎语ID
            
        Returns:
            是否成功
        """
        welcome = db.session.get(WelcomeMessage, welcome_id)
        if not welcome:
            return False
        
        db.session.delete(welcome)
        db.session.commit()
        return True
    
    # ===================================
    # 用户离线检测
    # ===================================
    
    def check_user_offline(self, timeout_minutes: int = 5):
        """
        检查用户离线状态
        
        Args:
            timeout_minutes: 超时时间（分钟）
        """
        timeout = datetime.utcnow() - timedelta(minutes=timeout_minutes)
        
        # 查找超时用户
        offline_users = User.query.filter(
            User.is_online == True,
            User.last_seen < timeout
        ).all()
        
        for user in offline_users:
            user.is_online = False
            db.session.add(user)
            
            # 关闭该用户的活动会话
            active_convs = Conversation.query.filter_by(
                tenant_id=user.tenant_id,
                user_id=user.user_id,
                status='active'
            ).all()
            
            for conv in active_convs:
                conv.status = 'offline'
                db.session.add(conv)
        
        if offline_users:
            db.session.commit()
            print(f"已将 {len(offline_users)} 个用户标记为离线")
    
    def update_user_activity(self, user_id: str, tenant_id: int):
        """
        更新用户活动时间
        
        Args:
            user_id: 用户ID
            tenant_id: 租户ID
        """
        user = User.query.filter_by(
            tenant_id=tenant_id,
            user_id=user_id
        ).first()
        
        if user:
            user.last_seen = datetime.utcnow()
            user.is_online = True
            db.session.commit()