# -*- coding: utf-8 -*-
"""
降级处理器 - 运营级别
包含：多级降级策略、缓存回退、模板匹配、指标收集
"""
import logging
import random
import hashlib
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta

from flask import current_app
from extensions import cache, redis_client
from core.monitor import metrics_collector

logger = logging.getLogger(__name__)


class FallbackHandler:
    """降级处理器 - 运营级别"""

    def __init__(self, tenant_id: int):
        self.tenant_id = tenant_id
        self.logger = logging.getLogger(f"{__name__}.tenant_{tenant_id}")

        # 降级级别
        self.LEVELS = {
            'L1': 'cache',      # 一级降级：使用缓存
            'L2': 'template',   # 二级降级：使用模板
            'L3': 'general'     # 三级降级：通用回复
        }

        # 通用回复库（多语言支持）
        self.general_responses = {
            'zh': {
                'greeting': '您好，欢迎咨询！',
                'waiting': '您好，我正在处理您的问题，请稍候...',
                'error': '系统正在优化中，请稍后再试',
                'thanks': '感谢您的咨询，祝您游戏愉快！',
                'busy': '当前咨询量较大，请稍候...',
                'maintenance': '系统维护中，预计30分钟后恢复',
                'fallback': '暂时无法回复，已记录您的问题'
            },
            'en': {
                'greeting': 'Hello, welcome!',
                'waiting': 'Please wait, processing your question...',
                'error': 'System is optimizing, please try again later',
                'thanks': 'Thank you for your inquiry',
                'busy': 'High volume, please wait...',
                'maintenance': 'System maintenance, back in 30 minutes',
                'fallback': 'Temporarily unavailable, question recorded'
            }
        }

        # 意图模板（按场景）
        self.intent_templates = {
            'recharge': {
                'zh': '关于充值问题，请查看个人中心-充值页面。支持微信、支付宝等多种方式。',
                'en': 'For recharge issues, please check Profile-Recharge page.'
            },
            'withdraw': {
                'zh': '关于提现问题，请确保完成实名认证。提现通常24小时内到账。',
                'en': 'For withdrawal issues, please complete identity verification.'
            },
            'activity': {
                'zh': '活动详情请查看活动中心，具体规则以页面展示为准。',
                'en': 'Activity details available in Activity Center.'
            },
            'game_rule': {
                'zh': '游戏规则可在游戏内查看帮助说明，或咨询在线客服。',
                'en': 'Game rules available in game help section.'
            },
            'account': {
                'zh': '账号问题请在个人中心-账号安全中操作。',
                'en': 'Account issues can be managed in Profile-Security.'
            }
        }

    def handle(
        self,
        question: str,
        errors: Optional[List[str]] = None,
        intent: Optional[str] = None,
        language: str = 'zh'
    ) -> Dict[str, Any]:
        """
        处理降级请求
        :param question: 用户问题
        :param errors: 错误列表
        :param intent: 意图
        :param language: 语言
        :return: 降级响应
        """
        try:
            # 记录降级事件
            self._log_fallback(question, errors)

            # 1. 尝试一级降级：从缓存获取
            cached = self._get_from_cache(question)
            if cached:
                metrics_collector.record_fallback(
                    tenant_id=self.tenant_id,
                    level='L1',
                    reason='cache_hit'
                )
                return {
                    'source': 'fallback_cache',
                    'content': cached,
                    'confidence': 0.6,
                    'fallback_level': 'L1',
                    'fallback_reason': 'cache_hit'
                }

            # 2. 尝试二级降级：使用意图模板
            if intent and intent in self.intent_templates:
                template = self.intent_templates[intent].get(language, self.intent_templates[intent]['zh'])
                # 缓存模板回复
                self._cache_response(question, template)
                metrics_collector.record_fallback(
                    tenant_id=self.tenant_id,
                    level='L2',
                    reason='template_match'
                )
                return {
                    'source': 'fallback_template',
                    'content': template,
                    'confidence': 0.5,
                    'fallback_level': 'L2',
                    'fallback_reason': 'template_match',
                    'intent': intent
                }

            # 3. 尝试关键词匹配
            template = self._match_keywords(question, language)
            if template:
                self._cache_response(question, template)
                metrics_collector.record_fallback(
                    tenant_id=self.tenant_id,
                    level='L2',
                    reason='keyword_match'
                )
                return {
                    'source': 'fallback_keyword',
                    'content': template,
                    'confidence': 0.4,
                    'fallback_level': 'L2',
                    'fallback_reason': 'keyword_match'
                }

            # 4. 三级降级：通用回复
            response = self._get_general_response(language)
            metrics_collector.record_fallback(
                tenant_id=self.tenant_id,
                level='L3',
                reason='no_match'
            )

            return {
                'source': 'fallback_general',
                'content': response,
                'confidence': 0.3,
                'fallback_level': 'L3',
                'fallback_reason': 'no_match',
                'errors': errors or []
            }

        except Exception as e:
            self.logger.error(f"Fallback handler error: {e}", exc_info=True)
            return {
                'source': 'fallback_error',
                'content': self.general_responses[language]['error'],
                'confidence': 0.2,
                'fallback_level': 'L3',
                'fallback_reason': 'handler_error',
                'errors': [str(e)]
            }

    def _get_from_cache(self, question: str) -> Optional[str]:
        """
        从缓存获取相似问题答案
        :param question: 问题
        :return: 答案或None
        """
        try:
            # 生成缓存key
            key = self._get_cache_key(question)

            # 尝试精确匹配
            cached = cache.get(key)
            if cached:
                return cached

            # 尝试相似问题匹配
            similar_key = f"similar:{key}"
            similar = redis_client.get(similar_key) if redis_client else None
            if similar:
                return similar.decode() if isinstance(similar, bytes) else similar

            return None

        except Exception as e:
            self.logger.warning(f"Failed to get from cache: {e}")
            return None

    def _cache_response(self, question: str, response: str, ttl: int = 3600):
        """
        缓存响应
        :param question: 问题
        :param response: 答案
        :param ttl: 过期时间（秒）
        """
        try:
            key = self._get_cache_key(question)
            cache.set(key, response, timeout=ttl)

            # 存储相似问题映射
            if redis_client:
                similar_key = f"similar:{key}"
                redis_client.setex(similar_key, ttl, response)

        except Exception as e:
            self.logger.warning(f"Failed to cache response: {e}")

    def _match_keywords(self, question: str, language: str = 'zh') -> Optional[str]:
        """
        关键词匹配
        :param question: 问题
        :param language: 语言
        :return: 匹配的模板或None
        """
        keywords_map = {
            '充值': 'recharge',
            '提现': 'withdraw',
            '活动': 'activity',
            '游戏': 'game_rule',
            '账号': 'account',
            '密码': 'account',
            '登录': 'account',
            '规则': 'game_rule',
            '玩法': 'game_rule'
        }

        for keyword, intent in keywords_map.items():
            if keyword in question:
                template = self.intent_templates.get(intent, {}).get(language)
                if template:
                    return template

        return None

    def _get_general_response(self, language: str = 'zh') -> str:
        """
        获取通用回复
        :param language: 语言
        :return: 回复文本
        """
        responses = self.general_responses.get(language, self.general_responses['zh'])

        # 根据时间选择不同回复
        hour = datetime.utcnow().hour

        if 23 <= hour or hour <= 5:
            return responses.get('maintenance', responses['fallback'])
        elif random.random() < 0.3:  # 30%概率返回等待语
            return responses.get('waiting', responses['fallback'])
        else:
            return responses.get('fallback', '暂时无法回复')

    def _get_cache_key(self, question: str) -> str:
        """生成缓存key"""
        hash_obj = hashlib.md5(question.encode('utf-8'))
        return f"fallback:{self.tenant_id}:{hash_obj.hexdigest()}"

    def _log_fallback(self, question: str, errors: Optional[List[str]]):
        """
        记录降级日志
        :param question: 问题
        :param errors: 错误列表
        """
        log_data = {
            'tenant_id': self.tenant_id,
            'question': question[:100],
            'errors': errors or [],
            'timestamp': datetime.utcnow().isoformat()
        }

        if errors:
            self.logger.warning(f"Fallback triggered: {log_data}")
        else:
            self.logger.info(f"Fallback triggered: {log_data}")

        # 发送到监控系统
        try:
            from core.monitor import log_fallback_event
            log_fallback_event(self.tenant_id, question, errors)
        except Exception:
            pass