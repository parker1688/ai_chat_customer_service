#/services/agent_dispatcher.py
from services.conversation_queue import conversation_queue
from services.agent_service import agent_service
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class AgentDispatcher:
    """
    客服调度器
    负责为用户分配最合适的客服
    """

    def dispatch(self, conversation_id, tenant_id=None, session_id=None, user_id=None, question=None, intent=None):
        """
        为用户分配客服
        
        Args:
            conversation_id: 会话ID
            tenant_id: 租户ID
            session_id: 会话标识（用于会话保持）
            user_id: 用户ID
            question: 用户问题（用于意图匹配）
            intent: 用户意图（用于意图匹配）
            
        Returns:
            Agent: 分配的客服对象，如果没有可用客服则返回None
        """
        try:
            logger.info(f"Dispatching agent for conversation {conversation_id}, tenant {tenant_id}")
            
            # 使用客服选择算法获取最合适的客服
            agent = agent_service.select_agent_for_user(
                tenant_id=tenant_id,
                session_id=session_id,
                user_id=user_id,
                question=question,
                intent=intent
            )

            # 如果没有可用客服
            if not agent:
                logger.warning(f"No available agent for conversation {conversation_id}, adding to queue")
                
                # 将会话加入等待队列
                conversation_queue.push({
                    "conversation_id": conversation_id,
                    "tenant_id": tenant_id,
                    "user_id": user_id,
                    "question": question,
                    "intent": intent,
                    "queued_at": datetime.utcnow().isoformat()
                })
                
                return None

            # 分配会话给客服
            agent_service.assign_conversation(
                agent.id,
                conversation_id
            )
            
            logger.info(f"Agent {agent.id} assigned to conversation {conversation_id}")
            
            return agent

        except Exception as e:
            logger.error(f"Error dispatching agent for conversation {conversation_id}: {e}", exc_info=True)
            
            # 出错时也加入队列，避免用户被忽略
            try:
                conversation_queue.push({
                    "conversation_id": conversation_id,
                    "tenant_id": tenant_id,
                    "user_id": user_id,
                    "question": question,
                    "intent": intent,
                    "queued_at": datetime.utcnow().isoformat(),
                    "error": str(e)
                })
            except:
                pass
            
            return None


# 创建全局单例实例
agent_dispatcher = AgentDispatcher()