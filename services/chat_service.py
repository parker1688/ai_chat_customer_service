"""
聊天服务 - 三级响应流程
流程: 知识库匹配 → 豆包AI生成 → 转人工客服
"""
import uuid
import time
import hashlib
import json
from datetime import datetime
from typing import Dict, Any, Optional, List

from flask import current_app
from sqlalchemy import text

from extensions import db
from core.cache import CacheManager, bump_stats_cache_version
from core.metrics import chat_latency
from core.router.circuit_breaker import circuit_breaker_registry
from core.router.fallback import FallbackHandler
from core.monitor import metrics_collector
from models import Conversation
from models.agent import Agent, AgentStatus
from services.tenant_service import TenantService
from services.agent_service import AgentService
from services.intent_service import IntentService
from services.knowledge_service import KnowledgeService
from services.llm_service import LLMService
from services.rag_service import rag_service
from tasks.learning import run_learning_task as learning_task, collect_samples_task

import logging
logger = logging.getLogger(__name__)


class ChatService:
    """
    聊天服务 - 三级响应流程
    流程: 知识库匹配(精准) → 豆包AI生成(RAG增强) → 转人工客服
    """

    def __init__(self):
        """初始化所有依赖服务"""
        # 缓存管理
        self.cache = CacheManager()
        
        # 核心服务
        self.tenant_service = TenantService()
        self.agent_service = AgentService()
        self.intent_service = IntentService()
        self.knowledge_service = KnowledgeService()
        self.llm_service = LLMService()

        # 熔断器和降级处理器缓存
        self.circuit_breakers = {}
        self.fallback_handlers = {}
        
        # =========================================
        # 从 Flask 配置读取参数
        # =========================================
        try:
            from flask import current_app
            
            # 知识库匹配阈值
            self.knowledge_match_threshold = current_app.config.get('KNOWLEDGE_MATCH_THRESHOLD', 0.8)
            self.knowledge_min_score = current_app.config.get('KNOWLEDGE_MIN_SCORE', 0.6)
            
            # 置信度阈值
            self.ai_confidence_threshold = current_app.config.get('AI_CONFIDENCE_THRESHOLD', 0.7)
            self.low_confidence_threshold = current_app.config.get('LOW_CONFIDENCE_THRESHOLD', 0.5)
            
            # 转人工关键词
            keywords_str = current_app.config.get('HUMAN_TRANSFER_KEYWORDS', '人工,客服,投诉,转接,真人,人工服务')
            self.human_transfer_keywords = [kw.strip() for kw in keywords_str.split(',') if kw.strip()]
            
            # 配额配置
            self.quota_tokens = current_app.config.get('QUOTA_TOKENS_PER_CHAT', 50)
            self.quota_cost = current_app.config.get('QUOTA_COST_PER_CHAT', 1)
            
            # 缓存配置
            self.cache_ttl = current_app.config.get('AI_CACHE_TTL', 300)
            
        except RuntimeError:
            # 不在应用上下文中时使用默认值
            self.knowledge_match_threshold = 0.8
            self.knowledge_min_score = 0.6
            self.ai_confidence_threshold = 0.7
            self.low_confidence_threshold = 0.5
            self.human_transfer_keywords = ['人工', '客服', '投诉', '转接', '真人', '人工服务']
            self.quota_tokens = 50
            self.quota_cost = 1
            self.cache_ttl = 300
        
        # 学习配置
        self.auto_learn = True
        self.learn_on_low_score = True
        self.learn_threshold = 3
        self.learn_on_ai_low_confidence = True

        # 性能配置
        self.ai_timeout = 10
        self.max_retries = 2

        self.logger = logging.getLogger(__name__)

    # =====================================
    # 会话活动时间更新
    # =====================================
    
    def update_conversation_activity(self, conversation_id: int) -> None:
        """更新会话的最后活动时间"""
        try:
            conversation = db.session.get(Conversation, conversation_id)
            if conversation:
                conversation.update_user_activity()
                db.session.commit()
        except Exception as e:
            self.logger.error(f"Failed to update conversation activity: {e}")
            db.session.rollback()

    # =====================================
    # 消息存储
    # =====================================
    
    def save_message(self, tenant_id: int, session_id: str, role: str, content: str) -> Optional[int]:
        """
        保存单条消息到数据库
        
        Args:
            tenant_id: 租户ID
            session_id: 会话ID
            role: 角色 (user/assistant/system)
            content: 消息内容
            
        Returns:
            Optional[int]: 消息ID
        """
        try:
            # 根据 role 判断消息方向
            # user -> inbound (用户发给客服)
            # assistant/system -> outbound (客服/AI发给用户)
            direction = 'inbound' if role == 'user' else 'outbound'
            
            result = db.session.execute(
                text("""
                    INSERT INTO messages (tenant_id, session_id, role, content, direction, created_at)
                    VALUES (:tenant_id, :session_id, :role, :content, :direction, :created_at)
                    RETURNING id
                """),
                {
                    "tenant_id": tenant_id,
                    "session_id": session_id,
                    "role": role,
                    "content": content,
                    "direction": direction,
                    "created_at": datetime.utcnow()
                }
            )
            db.session.commit()
            bump_stats_cache_version(tenant_id=tenant_id)
            message_id = result.fetchone()[0]
            self.logger.debug(f"Message saved: id={message_id}, session={session_id}, role={role}, direction={direction}")
            return message_id
        except Exception as e:
            self.logger.error(f"Failed to save message: {e}")
            db.session.rollback()
            return None

    # =====================================
    # 获取历史消息
    # =====================================
    
    def get_history(self, session_id: str, limit: int = 10) -> List[Dict[str, Any]]:
        """获取会话的历史消息"""
        try:
            rows = db.session.execute(
                text("""
                    SELECT role, content, created_at
                    FROM messages
                    WHERE session_id = :sid
                    ORDER BY id DESC
                    LIMIT :limit
                """),
                {"sid": session_id, "limit": limit}
            ).fetchall()

            rows.reverse()
            messages = []
            for r in rows:
                messages.append({
                    "role": r[0],
                    "content": r[1],
                    "created_at": r[2].isoformat() if r[2] else None
                })
            return messages
        except Exception as e:
            self.logger.error(f"Failed to get history: {e}")
            return []

    # =====================================
    # 检查是否需要转人工
    # =====================================
    
    def _need_human_transfer(self, question: str, ai_response: str = None, confidence: float = None) -> bool:
        """
        判断是否需要转人工客服
        
        条件：
        1. 用户明确要求转人工
        2. AI置信度过低
        3. AI无法回答（返回特定标记）
        """
        question_lower = question.lower()
        
        # 1. 用户明确要求转人工
        for keyword in self.human_transfer_keywords:
            if keyword in question_lower:
                self.logger.info(f"User requested human transfer: keyword={keyword}")
                return True
        
        # 2. AI置信度过低
        if confidence is not None and confidence < self.low_confidence_threshold:
            self.logger.info(f"Low confidence ({confidence}) triggers human transfer")
            return True
        
        # 3. AI无法回答的标记
        if ai_response and any(marker in ai_response for marker in 
                               ['无法回答', '没有相关信息', '知识库暂无', '暂时无法', 'not available']):
            self.logger.info(f"AI unable to answer, triggers human transfer")
            return True
        
        return False
    
    # =====================================
    # 获取可用人工客服
    # =====================================
    
    def _get_available_human_agent(self, tenant_id: int) -> Optional[Agent]:
        """获取可用的在线人工客服"""
        try:
            agent = Agent.query.filter_by(
                tenant_id=tenant_id,
                status=AgentStatus.ONLINE
            ).first()
            
            if agent:
                self.logger.info(f"Found available human agent: {agent.nickname or agent.username}")
            else:
                self.logger.info(f"No human agent available for tenant {tenant_id}")
            
            return agent
        except Exception as e:
            self.logger.error(f"Failed to get human agent: {e}")
            return None
    
    # =====================================
    # 生成转人工响应
    # =====================================
    
    def _generate_human_transfer_response(self, tenant_id: int, agent=None) -> str:
        """生成转人工的响应消息"""
        if agent and agent.nickname:
            return f"我将为您转接人工客服 {agent.nickname}，请稍等..."
        else:
            return "当前无在线客服，请稍后再试或留言，我们会尽快回复您。"
    
    # =====================================
    # 处理转人工
    # =====================================
    
    def _handle_human_transfer(
        self,
        tenant_id: int,
        user_id: str,
        session_id: str,
        conversation_id: int,
        question: str,
        start_time: float,
        original_answer: str = None,
        error_msg: str = None
    ) -> Dict[str, Any]:
        """
        处理转人工逻辑
        
        第3级: 转人工客服
        """
        self.logger.info(f"[Level 3] Transferring to human agent for user {user_id}")
        
        # 查找可用的人工客服
        agent = self._get_available_human_agent(tenant_id)
        
        if agent:
            # 有在线客服
            transfer_message = self._generate_human_transfer_response(tenant_id, agent)
            answer = transfer_message
            source = 'human_transfer'
            transferred = True
            
            # 保存转人工记录
            self.save_message(tenant_id, session_id, "assistant", answer)
            
            # 通知人工客服
            self._notify_human_agent(agent, tenant_id, user_id, question, session_id)
            
        else:
            # 无在线客服
            answer = "当前暂无在线客服，请稍后再试或留言，我们会尽快回复您。"
            source = 'offline_human'
            transferred = False
            
            # 保存消息
            self.save_message(tenant_id, session_id, "assistant", answer)
        
        latency = int((time.time() - start_time) * 1000)
        
        return {
            "session_id": session_id,
            "conversation_id": conversation_id,
            "answer": answer,
            "suggestions": ["稍后再试", "留言反馈", "返回首页"],
            "cached": False,
            "source": source,
            "confidence": 0.0,
            "level": 3,
            "transferred_to_human": transferred,
            "agent_name": agent.nickname if agent else None,
            "response_time": latency
        }
    
    # =====================================
    # 通知人工客服
    # =====================================
    
    def _notify_human_agent(self, agent: Agent, tenant_id: int, user_id: str, question: str, session_id: str):
        """通知人工客服有新用户接入"""
        try:
            self.logger.info(
                f"Notify agent {agent.id}: new user {user_id} needs assistance, "
                f"question: {question[:50]}..."
            )
            # TODO: 可以在这里实现 WebSocket 通知或消息队列
        except Exception as e:
            self.logger.error(f"Failed to notify human agent: {e}")
    
    # =====================================
    # 缓存键生成
    # =====================================

    def get_cache_key(
        self,
        tenant_id: int,
        question: str,
        user_info: dict = None,
        intent: str = None
    ) -> str:
        """生成缓存键"""
        base = f"{tenant_id}:{intent or 'unknown'}:{question}"
        if user_info:
            key_info = {
                "vip": user_info.get("vip_level", 0) or user_info.get("vip", 0),
                "language": user_info.get("language", "zh")
            }
            base += str(key_info)
        return "chat:" + hashlib.md5(base.encode()).hexdigest()

    # =====================================
    # 生成会话ID
    # =====================================

    def generate_session_id(self, tenant_id: int, user_id: str) -> str:
        """生成会话ID"""
        raw = f"{tenant_id}:{user_id}:{uuid.uuid4()}:{int(time.time())}"
        return hashlib.md5(raw.encode()).hexdigest()

    # =====================================
    # 获取分类相关建议
    # =====================================
    
    def _get_suggestions_by_category(self, category: str) -> List[str]:
        """根据分类获取建议问题"""
        suggestions_map = {
            "recharge": ["充值多久到账？", "支持哪些支付方式？", "充值优惠有哪些？"],
            "withdraw": ["提现多久到账？", "提现手续费是多少？", "提现失败怎么办？"],
            "account": ["如何修改密码？", "账号被封怎么办？", "如何绑定手机？"],
            "game": ["游戏规则是什么？", "游戏技巧有哪些？", "遇到bug怎么办？"],
            "activity": ["今天有什么活动？", "活动奖励怎么领取？", "活动什么时候结束？"],
            "complaint": ["投诉建议渠道", "问题反馈方式", "客服联系方式"]
        }
        return suggestions_map.get(category, ["联系人工客服", "常见问题", "返回首页"])
    
    # =====================================
    # 获取默认建议
    # =====================================
    
    def _get_default_suggestions(self) -> List[str]:
        """获取默认建议问题"""
        return ["联系人工客服", "常见问题", "充值问题", "账号问题"]

    # =====================================
    # 保存对话记录
    # =====================================

    def save_conversation(
        self,
        tenant_id: int,
        agent_id: int,
        user_id: str,
        session_id: str,
        question: str,
        answer: str,
        intent: str,
        confidence: float,
        source: str = 'ai',
        transferred_to_human: bool = False
    ) -> Conversation:
        """保存对话记录"""
        try:
            conversation = Conversation(
                tenant_id=tenant_id,
                agent_id=agent_id,
                user_id=user_id,
                session_id=session_id,
                question=question,
                answer=answer,
                intent_type=intent,
                intent_confidence=confidence,
                source=source,
                response_time=0,
                status='transferred' if transferred_to_human else 'active'
            )

            db.session.add(conversation)
            db.session.flush()
            conversation.last_user_activity = datetime.utcnow()
            conversation.last_message = answer
            conversation.last_message_time = datetime.utcnow()
            conversation.message_count = 1

            db.session.commit()
            bump_stats_cache_version(tenant_id=tenant_id)
            return conversation
        except Exception as e:
            self.logger.error(f"Failed to save conversation: {e}")
            db.session.rollback()
            raise

    # =====================================
    # 保存反馈
    # =====================================

    def save_feedback(
        self,
        tenant_id: int,
        conversation_id: int,
        rating: int,
        feedback: str = None,
        resolved: bool = None
    ) -> bool:
        """保存用户反馈"""
        try:
            conversation = db.session.get(Conversation, conversation_id)
            if not conversation or conversation.tenant_id != tenant_id:
                return False

            conversation.user_rating = rating
            conversation.user_feedback = feedback
            if resolved is not None:
                conversation.resolved = resolved

            db.session.commit()
            bump_stats_cache_version(tenant_id=tenant_id)
            self.update_conversation_activity(conversation.id)

            if rating < 3:
                self._trigger_learning(tenant_id, conversation_id, rating)

            return True
        except Exception as e:
            self.logger.error(f"Failed to save feedback: {e}")
            db.session.rollback()
            return False

    # =====================================
    # 触发学习
    # =====================================
    
    def _trigger_learning(self, tenant_id: int, conversation_id: int, user_rating: float = None, source: str = None):
        """触发学习"""
        if not self.auto_learn:
            return

        try:
            if user_rating and user_rating < self.learn_threshold:
                collect_samples_task.delay(tenant_id, conversation_id)
            elif source == 'ai' and self.learn_on_ai_low_confidence:
                collect_samples_task.delay(tenant_id, conversation_id)
            else:
                from core.learner.collector import SampleCollector
                collector = SampleCollector(tenant_id)
                collector.collect_from_conversation(conversation_id)
        except Exception as e:
            self.logger.error(f"Failed to trigger learning: {e}")

    # =====================================
    # 健康检查
    # =====================================

    def health_check(self) -> Dict[str, Any]:
        """服务健康检查"""
        try:
            ai_status = {}
            for provider in ['doubao', 'deepseek']:
                breaker = self._get_circuit_breaker(0, provider)
                ai_status[provider] = {
                    'state': breaker.get_status()['state'],
                    'healthy': breaker.get_status()['state'] != 'open'
                }

            return {
                'status': 'healthy',
                'service': 'chat_service',
                'ai_providers': ai_status,
                'cache_available': self.cache is not None,
                'timestamp': datetime.utcnow().isoformat()
            }
        except Exception as e:
            return {
                'status': 'unhealthy',
                'service': 'chat_service',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    # =====================================
    # 获取熔断器
    # =====================================
    
    def _get_circuit_breaker(self, tenant_id: int, provider: str):
        """获取熔断器"""
        key = f"{tenant_id}:{provider}"
        if key not in self.circuit_breakers:
            self.circuit_breakers[key] = circuit_breaker_registry.get(
                name=f"ai_{provider}_tenant_{tenant_id}",
                failure_threshold=5,
                recovery_timeout=60,
                half_open_requests=3,
                success_threshold=2
            )
        return self.circuit_breakers[key]

    # =====================================
    # 获取降级处理器
    # =====================================
    
    def _get_fallback_handler(self, tenant_id: int):
        """获取降级处理器"""
        if tenant_id not in self.fallback_handlers:
            self.fallback_handlers[tenant_id] = FallbackHandler(tenant_id)
        return self.fallback_handlers[tenant_id]

    # =====================================
    # 主流程 - process 方法（三级响应）
    # =====================================

    def process(
        self,
        tenant_id: int,
        user_id: str,
        question: str,
        session_id: str = None,
        user_info: dict = None,
        conversation_id: int = None
    ) -> Dict[str, Any]:
        """
        三级响应流程:
        第1级: 知识库精准匹配 → 直接返回
        第2级: 豆包AI生成(RAG增强) → 返回并学习
        第3级: 转人工客服 → 返回转接信息
        
        Args:
            tenant_id: 租户ID
            user_id: 用户ID
            question: 问题
            session_id: 会话ID
            user_info: 用户信息
            conversation_id: 对话ID
            
        Returns:
            Dict: 处理结果
        """
        start_time = time.time()

        if not session_id:
            session_id = self.generate_session_id(tenant_id, user_id)

        try:
            # 更新会话活动时间
            if conversation_id:
                self.update_conversation_activity(conversation_id)

            # 保存用户消息
            self.save_message(tenant_id, session_id, "user", question)

            # 配额检查
            if not self.tenant_service.check_quota(tenant_id):
                return {
                    "error": "quota_exceeded",
                    "message": "今日配额已用完",
                    "session_id": session_id
                }

            # =========================================
            # 第1级: 知识库精准匹配
            # =========================================
            self.logger.info(f"[Level 1] Knowledge base search for: {question[:50]}...")
            
            knowledge_results = self.knowledge_service.search_knowledge(
                tenant_id=tenant_id,
                query=question,
                top_k=3,
                min_score=self.knowledge_min_score,
                use_vector=True
            )
            
            # 如果有高置信度的知识库匹配 (分数 > 阈值)
            if knowledge_results and knowledge_results[0].get('score', 0) >= self.knowledge_match_threshold:
                self.logger.info(f"[Level 1] Knowledge base hit! score={knowledge_results[0]['score']:.2f}")
                
                answer = knowledge_results[0].get('response', '')
                source = 'knowledge'
                confidence = knowledge_results[0].get('score', 0.8)
                
                # 保存消息
                self.save_message(tenant_id, session_id, "assistant", answer)
                
                # 更新知识使用统计
                self.knowledge_service._increment_usage(knowledge_results[0]['id'])
                
                # 扣除配额
                self.tenant_service.consume_quota(tenant_id, tokens=self.quota_tokens, cost=self.quota_cost)
                
                latency = int((time.time() - start_time) * 1000)
                
                return {
                    "session_id": session_id,
                    "conversation_id": conversation_id,
                    "answer": answer,
                    "suggestions": self._get_suggestions_by_category(knowledge_results[0].get('category')),
                    "cached": False,
                    "source": source,
                    "confidence": confidence,
                    "level": 1,
                    "knowledge_used": True,
                    "knowledge_count": len(knowledge_results),
                    "need_learn": False,
                    "response_time": latency,
                    "transferred_to_human": False
                }
            
            # =========================================
            # 第2级: 豆包AI生成（RAG增强）
            # =========================================
            self.logger.info(f"[Level 2] Using Doubao AI for: {question[:50]}...")
            
            # 直接复用 Level1 已搜索到的知识结果作为上下文，避免重复向量搜索
            if knowledge_results:
                context_parts = [
                    f"{i}. {r.get('response', r.get('content', ''))}"
                    for i, r in enumerate(knowledge_results[:3], 1)
                    if r.get('response') or r.get('content')
                ]
                context = "\n".join(context_parts)
            else:
                rag_result = rag_service.query(question, tenant_id=tenant_id)
                context = rag_result.get('context', '')
            
            # 构建增强提示词
            if context:
                enhanced_prompt = f"""
【参考知识】
{context}

【用户问题】
{question}

请基于以上参考知识回答用户问题。如果参考知识不足以回答，请结合你的理解提供帮助。
如果确实无法回答，请回复："我暂时无法回答这个问题，将为您转接人工客服。"
"""
            else:
                enhanced_prompt = question
            
            # 调用豆包AI
            try:
                ai_response = self.llm_service.chat(enhanced_prompt)
                
                if ai_response:
                    answer = ai_response
                    source = 'doubao_ai'
                    confidence = self.ai_confidence_threshold
                    
                    # 检查是否需要转人工
                    if self._need_human_transfer(question, answer, confidence):
                        self.logger.info(f"[Level 2 -> Level 3] AI suggests human transfer")
                        return self._handle_human_transfer(
                            tenant_id, user_id, session_id, conversation_id,
                            question, start_time, original_answer=answer
                        )
                    
                    # 保存消息
                    self.save_message(tenant_id, session_id, "assistant", answer)
                    
                    # 扣除配额
                    self.tenant_service.consume_quota(tenant_id, tokens=self.quota_tokens, cost=self.quota_cost)
                    
                    latency = int((time.time() - start_time) * 1000)
                    
                    # 异步学习
                    learning_task.delay(tenant_id=tenant_id, question=question, answer=answer)
                    
                    return {
                        "session_id": session_id,
                        "conversation_id": conversation_id,
                        "answer": answer,
                        "suggestions": self._get_default_suggestions(),
                        "cached": False,
                        "source": source,
                        "confidence": confidence,
                        "level": 2,
                        "knowledge_used": bool(context),
                        "rag_context_used": bool(context),
                        "need_learn": True,
                        "response_time": latency,
                        "transferred_to_human": False
                    }
                else:
                    # AI返回空，转人工
                    return self._handle_human_transfer(
                        tenant_id, user_id, session_id, conversation_id,
                        question, start_time, error_msg="AI returned empty"
                    )
                    
            except Exception as e:
                self.logger.error(f"[Level 2] AI调用失败: {e}")
                return self._handle_human_transfer(
                    tenant_id, user_id, session_id, conversation_id,
                    question, start_time, error_msg=str(e)
                )
                
        except Exception as e:
            self.logger.error(f"Chat process error: {e}", exc_info=True)
            return {
                "error": "internal_error",
                "message": "客服系统暂时不可用",
                "session_id": session_id,
                "answer": "系统繁忙，请稍后再试或联系人工客服。",
                "source": "error",
                "level": 0
            }


# 全局聊天服务实例
chat_service = ChatService()