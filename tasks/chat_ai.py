# tasks/chat_ai.py
"""
AI聊天异步任务 - 增强版
"""
from celery import shared_task
from services.chat_service import chat_service
from models import Message
from extensions import db
from datetime import datetime
import logging
import redis
import json
import os

from core.rate_limit import check_rate_limit

logger = logging.getLogger(__name__)

# Redis 连接配置 - 修复：使用 redis 容器名称
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
REDIS_DB = int(os.getenv("REDIS_DB", 0))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "")


def _build_redis_client():
    """优先使用配置主机，失败后回退本机，兼容容器和本地运行。"""
    candidates = []
    for host in [REDIS_HOST, "localhost", "127.0.0.1"]:
        if host and host not in candidates:
            candidates.append(host)

    for host in candidates:
        try:
            kwargs = {
                "host": host,
                "port": REDIS_PORT,
                "db": REDIS_DB,
                "decode_responses": True,
                "socket_connect_timeout": 2,
                "socket_timeout": 2,
            }
            if REDIS_PASSWORD:
                kwargs["password"] = REDIS_PASSWORD

            client = redis.Redis(**kwargs)
            client.ping()
            logger.info(f"chat_ai Redis connected: {host}:{REDIS_PORT}/{REDIS_DB}")
            return client
        except Exception:
            continue

    logger.error("chat_ai Redis unavailable on configured/local hosts")
    return None


redis_client = _build_redis_client()


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
    name='tasks.chat_ai.process_ai_reply'
)
def process_ai_reply(self, conversation_id, tenant_id, user_id, content):
    """
    异步处理 AI 回复任务（增强版）
    
    Args:
        conversation_id: 会话ID
        tenant_id: 租户ID
        user_id: 用户ID
        content: 用户消息内容
    """
    # 创建 Flask 应用上下文
    from app import create_app
    app = create_app()
    
    with app.app_context():
        try:
            logger.info(f"Processing AI reply for conversation {conversation_id}, tenant {tenant_id}")
            
            # =========================================
            # 频率限制检查
            # =========================================
            if not check_rate_limit(tenant_id):
                logger.warning(f"Rate limit exceeded for tenant {tenant_id}")
                
                # 发送限流提示消息
                limit_message = {
                    "event": "new_message",
                    "room": f"conversation_{conversation_id}",
                    "data": {
                        "sender_id": "ai",
                        "sender_name": "AI客服",
                        "content": "当前咨询人数较多，请稍后再试。",
                        "direction": "agent",
                        "need_notify": True,
                        "created_at": datetime.utcnow().isoformat(),
                        "content_type": "text"
                    },
                    "timestamp": datetime.utcnow().isoformat()
                }
                
                if redis_client:
                    redis_client.publish(
                        "chat_events",
                        json.dumps(limit_message, ensure_ascii=False)
                    )
                
                return
            
            # =========================================
            # 发送"正在输入"状态
            # =========================================
            typing_on = {
                "event": "ai_typing",
                "room": f"conversation_{conversation_id}",
                "data": {"typing": True},
                "timestamp": datetime.utcnow().isoformat()
            }

            if redis_client:
                redis_client.publish(
                    "chat_events",
                    json.dumps(typing_on, ensure_ascii=False)
                )
            
            # =========================================
            # 调用增强版AI服务（集成RAG）
            # =========================================
            result = chat_service.process(
                tenant_id=tenant_id,
                user_id=user_id,
                question=content,
                conversation_id=conversation_id
            )

            response = result["answer"]
            used_rag = result.get("used_rag", False)
            sources = result.get("sources", [])
            
            logger.info(f"AI response generated (RAG: {used_rag}, sources: {len(sources)}) for conversation {conversation_id}")

            # 保存AI消息到数据库
            ai_msg = Message(
                conversation_id=conversation_id,
                direction="agent",
                sender_id="ai",
                sender_name="AI客服",
                content=response,
                created_at=datetime.utcnow()
            )

            db.session.add(ai_msg)
            db.session.commit()
            
            logger.info(f"AI message saved for conversation {conversation_id}")

            # =========================================
            # 1. 先关闭 typing 状态
            # =========================================
            typing_off = {
                "event": "ai_typing",
                "room": f"conversation_{conversation_id}",
                "data": {"typing": False},
                "timestamp": datetime.utcnow().isoformat()
            }

            if redis_client:
                redis_client.publish(
                    "chat_events",
                    json.dumps(typing_off, ensure_ascii=False)
                )
            
            logger.debug(f"AI typing off published for conversation {conversation_id}")

            # =========================================
            # 2. 发送 AI 消息
            # =========================================
            msg_dict = ai_msg.to_dict()
            msg_dict['need_notify'] = True
            msg_dict['direction'] = 'agent'
            
            # 添加RAG信息（可选，用于前端显示）
            if used_rag:
                msg_dict['rag_info'] = {
                    'used': True,
                    'sources_count': len(sources)
                }
            
            message_data = {
                "event": "new_message",
                "room": f"conversation_{conversation_id}",
                "data": msg_dict,
                "timestamp": datetime.utcnow().isoformat()
            }

            if redis_client:
                redis_client.publish(
                    "chat_events",
                    json.dumps(message_data, ensure_ascii=False)
                )
            
            logger.info(f"AI message published to Redis for conversation {conversation_id}")
            
            # =========================================
            # 3. 可选：发送知识来源（用于调试/分析）
            # =========================================
            if used_rag and sources:
                source_info = {
                    "event": "rag_sources",
                    "room": f"conversation_{conversation_id}",
                    "data": {
                        "sources": [
                            {
                                "content": s.get('content', '')[:100],
                                "score": s.get('score', 0)
                            }
                            for s in sources[:3]
                        ]
                    },
                    "timestamp": datetime.utcnow().isoformat()
                }
                if redis_client:
                    redis_client.publish(
                        "chat_events",
                        json.dumps(source_info, ensure_ascii=False)
                    )

        except Exception as e:
            logger.error(f"AI task error for conversation {conversation_id}: {e}", exc_info=True)
            
            # 发生错误时也要关闭 typing 状态
            try:
                typing_off = {
                    "event": "ai_typing",
                    "room": f"conversation_{conversation_id}",
                    "data": {"typing": False},
                    "timestamp": datetime.utcnow().isoformat()
                }

                if redis_client:
                    redis_client.publish(
                        "chat_events",
                        json.dumps(typing_off, ensure_ascii=False)
                    )
                
                # 发送错误提示
                error_message = {
                    "event": "new_message",
                    "room": f"conversation_{conversation_id}",
                    "data": {
                        "sender_id": "ai",
                        "sender_name": "AI客服",
                        "content": "抱歉，服务暂时异常，请稍后再试。",
                        "direction": "agent",
                        "need_notify": True,
                        "created_at": datetime.utcnow().isoformat(),
                        "content_type": "text"
                    },
                    "timestamp": datetime.utcnow().isoformat()
                }

                if redis_client:
                    redis_client.publish(
                        "chat_events",
                        json.dumps(error_message, ensure_ascii=False)
                    )
            except:
                pass
            
            # 重试任务
            self.retry(exc=e, countdown=60)


# 辅助函数：批量处理（用于定时任务）
@shared_task(name='tasks.chat_ai.batch_process')
def batch_process_ai_replies():
    """
    批量处理待处理的AI回复（可用于队列积压时）
    """
    logger.info("Running batch AI reply processor")
    # 可以添加队列处理逻辑
    return {"status": "completed", "timestamp": datetime.utcnow().isoformat()}