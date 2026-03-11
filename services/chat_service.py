# -*- coding: utf-8 -*-
"""
聊天服务 - 运营级别完整实现
包含：RAG流程、熔断降级、学习触发、个性化处理、完整日志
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
from core.cache import CacheManager
from core.metrics import chat_latency
from core.router.circuit_breaker import circuit_breaker_registry
from core.router.fallback import FallbackHandler
from core.monitor import metrics_collector
from models import Conversation
from services.tenant_service import TenantService
from services.agent_service import AgentService
from services.intent_service import IntentService
from services.knowledge_service import KnowledgeService
from services.llm_service import LLMService
from services.ai_router import chat as ai_chat
from tasks.learning import learning_task, collect_samples_task

import logging
logger = logging.getLogger(__name__)


class ChatService:
    """
    聊天服务 - 运营级别
    流程: 知识库优先 -> 意图识别 -> AI生成（带熔断） -> 学习触发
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
        
        # 学习配置
        self.auto_learn = True
        self.learn_on_low_score = True
        self.learn_threshold = 3  # 低于3分触发学习
        self.learn_on_ai_low_confidence = True  # AI置信度低时学习
        self.ai_confidence_threshold = 0.7  # AI置信度阈值

        # 性能配置
        self.ai_timeout = 10  # AI调用超时(秒)
        self.max_retries = 2  # 最大重试次数
        self.cache_ttl = 300  # 缓存时间(秒)

        self.logger = logging.getLogger(__name__)

    # =====================================
    # 会话活动时间更新方法
    # =====================================
    
    def update_conversation_activity(self, conversation_id: int) -> None:
        """
        更新会话的最后活动时间
        
        Args:
            conversation_id: 会话ID
        """
        try:
            conversation = db.session.get(Conversation, conversation_id)
            if conversation:
                conversation.update_user_activity()
                db.session.commit()
                self.logger.debug(f"Updated activity for conversation {conversation_id}")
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
            result = db.session.execute(
                text("""
                    INSERT INTO messages (tenant_id, session_id, role, content, created_at)
                    VALUES (:tenant_id, :session_id, :role, :content, :created_at)
                    RETURNING id
                """),
                {
                    "tenant_id": tenant_id,
                    "session_id": session_id,
                    "role": role,
                    "content": content,
                    "created_at": datetime.utcnow()
                }
            )
            db.session.commit()
            message_id = result.fetchone()[0]
            self.logger.info(f"Message saved: tenant={tenant_id}, session={session_id}, role={role}, id={message_id}")
            return message_id
        except Exception as e:
            self.logger.error(f"Failed to save message: {e}", exc_info=True)
            db.session.rollback()
            return None

    # =====================================
    # 获取历史消息
    # =====================================
    
    def get_history(self, session_id: str, limit: int = 10) -> List[Dict[str, Any]]:
        """
        获取会话的历史消息
        
        Args:
            session_id: 会话ID
            limit: 获取消息数量
            
        Returns:
            List[Dict]: 消息列表，按时间正序排列
        """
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
            self.logger.error(f"Failed to get history: {e}", exc_info=True)
            return []

    # =====================================
    # 获取最近对话历史 (兼容原有格式)
    # =====================================

    def get_recent_history(self, tenant_id: int, session_id: str, limit: int = 3) -> str:
        """
        获取最近几轮对话历史（兼容原有格式）
        
        Args:
            tenant_id: 租户ID
            session_id: 会话ID
            limit: 获取的对话轮数（默认3轮）
            
        Returns:
            str: 格式化的对话历史文本
        """
        try:
            messages = self.get_history(session_id, limit=limit * 2)
            
            if not messages:
                self.logger.debug(f"No history found for session {session_id}")
                return ""

            history_lines = []
            for msg in messages[-limit*2:]:
                if msg["role"] == "user":
                    history_lines.append(f"用户：{msg['content']}")
                elif msg["role"] == "assistant":
                    history_lines.append(f"客服：{msg['content']}")

            history_text = "\n".join(history_lines)
            
            self.logger.info(json.dumps({
                "event": "memory_loaded",
                "tenant_id": tenant_id,
                "session_id": session_id,
                "history_length": len(messages) // 2,
                "char_count": len(history_text)
            }, ensure_ascii=False))
            
            return history_text

        except Exception as e:
            self.logger.error(f"Failed to get conversation history: {e}")
            return ""

    # =====================================
    # 获取熔断器
    # =====================================
    
    def _get_circuit_breaker(self, tenant_id: int, provider: str):
        """
        获取熔断器
        
        Args:
            tenant_id: 租户ID
            provider: 服务商名称
            
        Returns:
            CircuitBreaker对象
        """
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
        """
        获取降级处理器
        
        Args:
            tenant_id: 租户ID
            
        Returns:
            FallbackHandler对象
        """
        if tenant_id not in self.fallback_handlers:
            self.fallback_handlers[tenant_id] = FallbackHandler(tenant_id)
        return self.fallback_handlers[tenant_id]

    # =====================================
    # 带熔断保护的AI调用
    # =====================================
    
    def _call_ai_with_protection(
        self,
        tenant_id: int,
        question: str,
        user_info: dict = None,
        context: dict = None
    ) -> Dict[str, Any]:
        """
        带熔断保护的AI调用
        
        Args:
            tenant_id: 租户ID
            question: 问题
            user_info: 用户信息
            context: 上下文
            
        Returns:
            Dict: 响应字典
        """
        # 从租户配置获取可用的AI服务商
        providers = ['doubao', 'deepseek']
        try:
            from models.tenant import Tenant
            tenant = Tenant.query.get(tenant_id)
            if tenant and tenant.settings and 'ai_providers' in tenant.settings:
                providers = tenant.settings['ai_providers']
        except Exception as e:
            self.logger.warning(f"Failed to get tenant AI providers: {e}")

        errors = []
        
        for provider in providers:
            breaker = self._get_circuit_breaker(tenant_id, provider)
            
            if not breaker.allow_request():
                errors.append(f"{provider} circuit open")
                self.logger.warning(f"Circuit breaker {provider} is open for tenant {tenant_id}")
                continue

            try:
                start_time = time.time()

                # 调用AI（使用现有的ai_chat函数）
                response = ai_chat(question)

                latency = int((time.time() - start_time) * 1000)

                # 记录成功
                breaker.record_success()

                # 记录指标
                metrics_collector.record_ai_call(
                    tenant_id=tenant_id,
                    provider=provider,
                    success=True,
                    latency=latency
                )

                self.logger.info(
                    f"AI call successful: provider={provider}, tenant={tenant_id}, "
                    f"latency={latency}ms, question='{question[:50]}...'"
                )

                return {
                    'source': provider,
                    'content': response,
                    'confidence': 0.8,
                    'need_learn': True,
                    'latency': latency
                }

            except Exception as e:
                # 记录失败
                breaker.record_failure()
                errors.append(f"{provider}: {str(e)}")

                # 记录指标
                metrics_collector.record_ai_call(
                    tenant_id=tenant_id,
                    provider=provider,
                    success=False,
                    error=str(e)[:100]
                )

                self.logger.warning(
                    f"AI call failed for provider {provider}: {e}",
                    extra={'tenant_id': tenant_id, 'provider': provider}
                )
                continue

        # 所有AI失败，使用降级处理器
        fallback = self._get_fallback_handler(tenant_id)

        # 尝试识别意图用于降级
        intent = None
        if hasattr(self, 'intent_service'):
            intent, _ = self.intent_service.recognize(question, user_info)

        fallback_response = fallback.handle(
            question=question,
            errors=errors,
            intent=intent
        )

        self.logger.warning(
            f"All AI providers failed, using fallback: tenant={tenant_id}, "
            f"errors={errors}, fallback_level={fallback_response.get('fallback_level')}"
        )

        return fallback_response

    # =====================================
    # 触发学习
    # =====================================
    
    def _trigger_learning(self, tenant_id: int, conversation_id: int, user_rating: float = None, source: str = None):
        """
        触发学习
        
        Args:
            tenant_id: 租户ID
            conversation_id: 对话ID
            user_rating: 用户评分
            source: 来源 (ai, human, knowledge)
        """
        if not self.auto_learn:
            return

        try:
            # 如果有评分且低于阈值，立即采集样本
            if user_rating and user_rating < self.learn_threshold:
                collect_samples_task.delay(tenant_id, conversation_id)
                self.logger.info(
                    f"Triggered learning for low-score conversation {conversation_id}",
                    extra={'tenant_id': tenant_id, 'rating': user_rating}
                )
                return

            # AI回复且置信度低，也触发学习
            if source == 'ai' and self.learn_on_ai_low_confidence:
                # 这里可以添加置信度判断逻辑
                collect_samples_task.delay(tenant_id, conversation_id)
                self.logger.info(
                    f"Triggered learning for AI conversation {conversation_id}",
                    extra={'tenant_id': tenant_id}
                )
                return

            # 其他情况，只记录但不立即学习
            from core.learner.collector import SampleCollector
            collector = SampleCollector(tenant_id)
            collector.collect_from_conversation(conversation_id)

        except Exception as e:
            self.logger.error(
                f"Failed to trigger learning: {e}",
                extra={'tenant_id': tenant_id, 'conversation_id': conversation_id}
            )

    # =====================================
    # 获取熔断器状态
    # =====================================
    
    def get_circuit_breaker_status(self, tenant_id: int) -> Dict[str, Any]:
        """
        获取熔断器状态
        
        Args:
            tenant_id: 租户ID
            
        Returns:
            Dict: 状态字典
        """
        status = {}
        providers = ['doubao', 'deepseek']

        for provider in providers:
            breaker = self._get_circuit_breaker(tenant_id, provider)
            status[provider] = breaker.get_status()

        return status

    # =====================================
    # 重置熔断器
    # =====================================
    
    def reset_circuit_breaker(self, tenant_id: int, provider: str = None):
        """
        重置熔断器
        
        Args:
            tenant_id: 租户ID
            provider: 服务商名称，None表示重置所有
        """
        if provider:
            breaker = self._get_circuit_breaker(tenant_id, provider)
            breaker.reset()
            self.logger.info(f"Reset circuit breaker for tenant {tenant_id}, provider {provider}")
        else:
            for p in ['doubao', 'deepseek']:
                breaker = self._get_circuit_breaker(tenant_id, p)
                breaker.reset()
            self.logger.info(f"Reset all circuit breakers for tenant {tenant_id}")

    # =====================================
    # 主流程 - RAG 架构
    # =====================================

    def chat(
        self,
        tenant_id: int,
        message: str,
        agent_id: int = None,
        **kwargs
    ) -> str:
        """
        聊天接口 - RAG 架构
        
        Args:
            tenant_id: 租户ID
            message: 用户消息
            agent_id: 客服ID（可选）
            **kwargs: 其他参数
            
        Returns:
            str: AI回复
        """
        if not message:
            return "消息不能为空"

        try:
            self.logger.info(f"Chat called - tenant: {tenant_id}, message: {message[:50]}...")

            # 1. 向量搜索知识库
            self.logger.info("Step 1: Vector search knowledge base...")

            docs = self.knowledge_service.search(
                tenant_id=tenant_id,
                query=message,
                top_k=3
            )

            context = "\n".join(
                d["content"] for d in docs
            )

            if docs:
                self.logger.info(f"✓ Found {len(docs)} relevant documents")
                for i, doc in enumerate(docs, 1):
                    self.logger.info(f"  [{i}] Score: {doc.get('score', 0):.4f}")
            else:
                self.logger.info("ℹ️ No relevant documents found")

            # 2. 构建 Prompt
            if context:
                prompt = f"""
你是客服AI。
只允许根据知识库回答问题。
如果知识库没有答案，必须回答："知识库没有相关信息"

知识库：
{context}

用户问题：
{message}
"""
            else:
                prompt = f"""
你是专业客服助手。

用户问题：
{message}

如果不确定，请建议联系人工客服。
"""

            # 3. AI 生成
            self.logger.info("Step 2: Generating AI response...")

            # 使用带熔断的AI调用
            response = self._call_ai_with_protection(
                tenant_id=tenant_id,
                question=prompt,
                user_info=kwargs.get('user_info')
            )

            answer = response['content']
            self.logger.info(f"✓ Response generated from {response.get('source')}: {answer[:100]}...")

            return answer

        except Exception as e:
            self.logger.error(f"Chat error: {e}", exc_info=True)
            return "客服系统暂时不可用，请稍后再试。"

    # =====================================
    # 完整处理流程（带记忆功能）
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
        完整处理流程 - RAG + LLM 核心实现
        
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
        response = None

        if not session_id:
            session_id = self.generate_session_id(tenant_id, user_id)

        try:
            self.logger.info(
                f"Processing chat for tenant {tenant_id}, user {user_id}, session {session_id}"
            )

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

            # 1. 搜索知识库
            self.logger.info(f"Searching knowledge base for: {question[:50]}...")
            knowledge_results = self.knowledge_service.search(
                tenant_id=tenant_id,
                query=question,
                top_k=3
            )

            # 2. 如果有知识库结果且置信度高，直接使用
            if knowledge_results and knowledge_results[0].get('score', 0) > 0.9:
                self.logger.info(f"Found high-confidence knowledge, score={knowledge_results[0]['score']:.2f}")

                answer = knowledge_results[0]['response']
                source = 'knowledge'
                confidence = knowledge_results[0]['score']

                # 保存助手消息
                self.save_message(tenant_id, session_id, "assistant", answer)

                # 扣除配额
                self.tenant_service.consume_quota(tenant_id, tokens=50, cost=1)

                latency = int((time.time() - start_time) * 1000)
                chat_latency.observe(latency)

                response = {
                    "session_id": session_id,
                    "conversation_id": None,
                    "agent": None,
                    "intent": {
                        "intent": "knowledge_base",
                        "confidence": confidence
                    },
                    "answer": answer,
                    "suggestions": [],
                    "cached": False,
                    "source": source,
                    "knowledge_count": len(knowledge_results),
                    "need_learn": False,
                    "response_time": latency
                }

                # 记录指标
                metrics_collector.record_knowledge_hit(
                    tenant_id=tenant_id,
                    hit=True,
                    score=confidence
                )

                return response

            # 3. 没有高置信度知识库结果，使用RAG+LLM
            self.logger.info("No high-confidence knowledge found, using RAG+LLM")

            # 获取历史记录
            history = self.get_history(session_id, limit=10)

            # 构建带上下文的prompt
            context = ""
            if knowledge_results:
                context = "相关知识点：\n" + "\n".join([
                    f"- {k['content']}" for k in knowledge_results
                ])

            prompt = f"""
你是一个专业的客服助手。

{context}

用户问题：
{question}

请用友好、专业的语气回答用户问题。如果问题涉及具体金额、时间等，请尽可能给出准确信息。
如果不确定，可以建议用户联系人工客服。
"""

            # 意图识别
            intent, intent_confidence = self.intent_service.recognize(question, user_info)

            # 客服选择
            agent = self.agent_service.select_agent(tenant_id, session_id, user_id, question)

            # 缓存检查
            cache_key = self.get_cache_key(
                tenant_id=tenant_id,
                question=question,
                user_info=user_info,
                intent=intent
            )
            cached = self.cache.get(cache_key)

            if cached:
                answer = cached
                cached_hit = True
                source = 'cache'
                confidence = 0.9
                self.logger.debug(f"Cache hit for key: {cache_key}")
            else:
                # 调用AI（带熔断保护）
                ai_response = self._call_ai_with_protection(
                    tenant_id=tenant_id,
                    question=prompt,
                    user_info=user_info,
                    context={'history': history, 'knowledge': knowledge_results}
                )

                answer = ai_response['content']
                source = ai_response['source']
                confidence = ai_response.get('confidence', 0.8)

                # 缓存回答
                self.cache.set(cache_key, answer, ttl=self.cache_ttl)
                cached_hit = False

            # 保存助手消息
            self.save_message(tenant_id, session_id, "assistant", answer)

            # 个性化处理
            answer = self.personalize(
                answer=answer,
                agent=agent,
                user_info=user_info
            )

            # 生成建议问题
            suggestions = self.generate_suggestions(
                intent=intent,
                user_info=user_info
            )

            # 保存对话记录
            conversation = self.save_conversation(
                tenant_id=tenant_id,
                agent_id=agent.id if agent else None,
                user_id=user_id,
                session_id=session_id,
                question=question,
                answer=answer,
                intent=intent,
                confidence=confidence,
                source=source
            )

            # 扣除配额
            self.tenant_service.consume_quota(tenant_id, tokens=50, cost=1)

            # 异步学习（根据需要）
            need_learn = (
                (source in ['doubao', 'deepseek', 'fallback']) or
                (confidence < 0.7) or
                (cached_hit and source != 'knowledge')
            )

            if need_learn:
                learning_task.delay(
                    tenant_id=tenant_id,
                    question=question,
                    answer=answer,
                    intent=intent
                )
                self._trigger_learning(tenant_id, conversation.id)

            latency = int((time.time() - start_time) * 1000)
            chat_latency.observe(latency)

            # 记录指标
            metrics_collector.record_chat(
                tenant_id=tenant_id,
                source=source,
                latency=latency,
                cached=cached_hit
            )

            self.logger.info(
                f"Chat processed successfully: tenant={tenant_id}, "
                f"latency={latency}ms, source={source}, cached={cached_hit}"
            )

            response = {
                "session_id": session_id,
                "conversation_id": conversation.id,
                "agent": agent.to_dict() if agent else None,
                "intent": {
                    "intent": intent,
                    "confidence": intent_confidence
                },
                "answer": answer,
                "suggestions": suggestions,
                "cached": cached_hit,
                "knowledge_used": bool(knowledge_results),
                "knowledge_count": len(knowledge_results),
                "source": source,
                "confidence": confidence,
                "need_learn": need_learn,
                "response_time": latency
            }

            return response

        except Exception as e:
            self.logger.error(f"Chat process error: {e}", exc_info=True)

            # 降级响应
            fallback = self._get_fallback_handler(tenant_id)
            fallback_response = fallback.handle(question, errors=[str(e)])

            response = {
                "error": "internal_error",
                "message": "客服系统暂时不可用",
                "session_id": session_id,
                "answer": fallback_response['content'],
                "source": fallback_response['source'],
                "fallback_level": fallback_response.get('fallback_level')
            }

            return response

        finally:
            # 记录处理时间
            if response:
                response['processing_time'] = int((time.time() - start_time) * 1000)

    # =====================================
    # 个性化处理
    # =====================================

    def personalize(self, answer: str, agent=None, user_info: dict = None) -> str:
        """
        个性化处理回答
        
        Args:
            answer: 原始回答
            agent: 客服对象
            user_info: 用户信息
            
        Returns:
            str: 个性化后的回答
        """
        try:
            # VIP用户特殊语气
            if user_info:
                vip_level = user_info.get('vip_level', 0) or user_info.get('vip', 0)
                if vip_level >= 3:
                    answer = f"尊敬的VIP用户，{answer}"

                # 根据用户偏好调整
                preferences = user_info.get('game_preferences', [])
                if preferences and '斗地主' in preferences:
                    answer = answer.replace('游戏', '斗地主')

            # 客服签名
            if agent and agent.nickname:
                answer += f"\n\n—— {agent.nickname}"

            return answer

        except Exception as e:
            self.logger.error(f"Personalization error: {e}")
            return answer

    # =====================================
    # 建议问题生成
    # =====================================

    def generate_suggestions(self, intent: str, user_info: dict = None) -> List[str]:
        """
        生成建议问题
        
        Args:
            intent: 意图
            user_info: 用户信息
            
        Returns:
            List[str]: 建议问题列表
        """
        suggestions_map = {
            "recharge": [
                "充值多久到账？",
                "支持哪些支付方式？",
                "充值优惠有哪些？",
                "充值遇到问题怎么办？"
            ],
            "withdraw": [
                "提现多久到账？",
                "提现手续费是多少？",
                "提现失败怎么办？",
                "提现限额是多少？"
            ],
            "activity": [
                "今天有什么活动？",
                "活动奖励怎么领取？",
                "活动什么时候结束？",
                "新人有什么福利？"
            ],
            "game_rule": [
                "这个游戏怎么玩？",
                "有没有新手教程？",
                "游戏技巧有哪些？",
                "游戏规则说明"
            ],
            "account": [
                "如何修改密码？",
                "账号被封怎么办？",
                "如何绑定手机？",
                "账号安全问题"
            ],
            "complaint": [
                "投诉建议渠道",
                "问题反馈方式",
                "客服联系方式"
            ]
        }

        # 根据用户等级调整建议
        suggestions = suggestions_map.get(intent, [
            "常见问题",
            "联系客服",
            "返回首页"
        ])

        # VIP用户显示更多建议
        if user_info and user_info.get('vip_level', 0) >= 3:
            return suggestions[:4]  # 显示更多

        return suggestions[:2]  # 普通用户显示较少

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
        source: str = 'ai'
    ) -> Conversation:
        """
        保存对话记录到数据库
        
        Args:
            tenant_id: 租户ID
            agent_id: 客服ID
            user_id: 用户ID
            session_id: 会话ID
            question: 问题
            answer: 回答
            intent: 意图
            confidence: 置信度
            source: 来源
            
        Returns:
            Conversation: 对话对象
        """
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
                status='active'
            )

            db.session.add(conversation)
            db.session.flush()

            # 更新会话活动时间
            conversation.last_user_activity = datetime.utcnow()
            conversation.last_message = answer
            conversation.last_message_time = datetime.utcnow()
            conversation.message_count = 1

            db.session.commit()

            self.logger.info(f"Conversation saved: id={conversation.id}, tenant={tenant_id}")
            return conversation

        except Exception as e:
            self.logger.error(f"Failed to save conversation: {e}", exc_info=True)
            db.session.rollback()
            raise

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
        """
        生成缓存键
        
        Args:
            tenant_id: 租户ID
            question: 问题
            user_info: 用户信息
            intent: 意图
            
        Returns:
            str: 缓存键
        """
        base = f"{tenant_id}:{intent or 'unknown'}:{question}"

        if user_info:
            # 只使用影响回复的关键用户特征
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
        """
        生成会话ID
        
        Args:
            tenant_id: 租户ID
            user_id: 用户ID
            
        Returns:
            str: 会话ID
        """
        raw = f"{tenant_id}:{user_id}:{uuid.uuid4()}:{int(time.time())}"
        return hashlib.md5(raw.encode()).hexdigest()

    # =====================================
    # 用户反馈
    # =====================================

    def save_feedback(
        self,
        tenant_id: int,
        conversation_id: int,
        rating: int,
        feedback: str = None,
        resolved: bool = None
    ) -> bool:
        """
        保存用户反馈
        
        Args:
            tenant_id: 租户ID
            conversation_id: 对话ID
            rating: 评分 (1-5)
            feedback: 反馈内容
            resolved: 是否解决
            
        Returns:
            bool: 是否成功
        """
        try:
            conversation = db.session.get(Conversation, conversation_id)

            if not conversation or conversation.tenant_id != tenant_id:
                self.logger.warning(f"Conversation {conversation_id} not found or tenant mismatch")
                return False

            conversation.user_rating = rating
            conversation.user_feedback = feedback
            if resolved is not None:
                conversation.resolved = resolved

            db.session.commit()

            # 更新会话活动时间
            self.update_conversation_activity(conversation.id)

            # 低评分触发学习
            if rating < 3:
                self._trigger_learning(tenant_id, conversation_id, rating)

            self.logger.info(
                f"Feedback saved: conversation={conversation_id}, "
                f"rating={rating}, resolved={resolved}"
            )

            return True

        except Exception as e:
            self.logger.error(f"Failed to save feedback: {e}", exc_info=True)
            db.session.rollback()
            return False

    # =====================================
    # 获取历史记录
    # =====================================

    def get_history_old(
        self,
        tenant_id: int,
        user_id: str,
        limit: int = 20,
        before_id: int = None
    ) -> List[Dict[str, Any]]:
        """
        获取用户的历史对话记录（兼容原有 Conversation 表）
        
        Args:
            tenant_id: 租户ID
            user_id: 用户ID
            limit: 限制数量
            before_id: 起始ID
            
        Returns:
            List[Dict]: 对话列表
        """
        try:
            query = db.session.query(Conversation).filter_by(
                tenant_id=tenant_id,
                user_id=user_id
            )

            if before_id:
                query = query.filter(Conversation.id < before_id)

            conversations = query.order_by(
                Conversation.id.desc()
            ).limit(limit).all()

            return [c.to_dict() for c in conversations]

        except Exception as e:
            self.logger.error(f"Failed to get history: {e}", exc_info=True)
            return []

    # =====================================
    # 获取会话摘要
    # =====================================

    def get_session_summary(self, tenant_id: int, session_id: str) -> Optional[Dict[str, Any]]:
        """
        获取会话摘要
        
        Args:
            tenant_id: 租户ID
            session_id: 会话ID
            
        Returns:
            Optional[Dict]: 会话摘要
        """
        try:
            conversations = db.session.query(Conversation).filter_by(
                tenant_id=tenant_id,
                session_id=session_id
            ).order_by(Conversation.created_at.asc()).all()

            if not conversations:
                return None

            return {
                "session_id": session_id,
                "tenant_id": tenant_id,
                "user_id": conversations[0].user_id,
                "start_time": conversations[0].created_at.isoformat() if conversations[0].created_at else None,
                "end_time": conversations[-1].created_at.isoformat() if conversations[-1].created_at else None,
                "message_count": len(conversations),
                "first_question": conversations[0].question,
                "last_answer": conversations[-1].answer,
                "avg_rating": sum(c.user_rating for c in conversations if c.user_rating) / 
                             len([c for c in conversations if c.user_rating]) if any(c.user_rating for c in conversations) else None
            }

        except Exception as e:
            self.logger.error(f"Failed to get session summary: {e}", exc_info=True)
            return None

    # =====================================
    # 健康检查
    # =====================================

    def health_check(self) -> Dict[str, Any]:
        """
        服务健康检查
        
        Returns:
            Dict: 健康状态
        """
        try:
            # 检查AI服务
            ai_status = {}
            for provider in ['doubao', 'deepseek']:
                breaker = self._get_circuit_breaker(0, provider)  # 使用默认租户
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
            self.logger.error(f"Health check failed: {e}")
            return {
                'status': 'unhealthy',
                'service': 'chat_service',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }


# 全局聊天服务实例
chat_service = ChatService()