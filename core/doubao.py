import time
import json
import requests
import os
from typing import List, Dict, Any, Optional

from extensions import db, redis_client
from models import ApiCall
from core.cache import CacheManager
from core.metrics import api_latency, api_requests


class DoubaoService:
    """
    豆包大模型服务
    """

    BASE_URL = "https://ark.cn-beijing.volces.com/api/v3/chat/completions"

    MODEL_LITE = "doubao-lite-32k"
    MODEL_PRO = "doubao-pro-32k"
    MODEL_EMBEDDING = "doubao-embedding-v1"

    MAX_RETRIES = 3
    TIMEOUT = 10

    def __init__(self, api_key: Optional[str] = None):
        # ✅ 正确：不在 __init__ 中访问 current_app
        self._api_key = api_key
        self.cache = CacheManager()

        self.failure_count = 0
        self.circuit_open = False
        self.circuit_threshold = 5

    # ==============================
    # 延迟获取 API Key
    # ==============================

    def get_api_key(self) -> Optional[str]:
        """
        延迟获取 API Key，避免在初始化时访问 current_app
        """
        if self._api_key:
            return self._api_key

        # 延迟导入 current_app
        from flask import current_app
        return current_app.config.get("DOUBAO_API_KEY")

    def get_config_value(self, key: str, default=None):
        """
        延迟获取配置值
        """
        from flask import current_app
        return current_app.config.get(key, default)

    # ==============================
    # Chat Completion
    # ==============================

    def chat_completion(
        self,
        messages: List[Dict],
        model: str = None,
        temperature: float = 0.7,
        max_tokens: int = 512,
        stream: bool = False,
    ) -> Dict:
        """
        调用豆包聊天接口
        """

        if self.circuit_open:
            return self._fallback_response()

        # 获取 API Key
        api_key = self.get_api_key()
        if not api_key:
            return self._fallback_response("API Key 未配置")

        model = model or self.MODEL_LITE

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
        }

        start = time.time()

        for attempt in range(self.MAX_RETRIES):

            try:
                response = requests.post(
                    self.BASE_URL,
                    headers=headers,
                    json=payload,
                    timeout=self.TIMEOUT,
                )

                latency = int((time.time() - start) * 1000)

                api_requests.labels(model=model).inc()
                api_latency.labels(model=model).observe(latency)

                if response.status_code != 200:
                    raise Exception(f"API returned {response.status_code}: {response.text}")

                data = response.json()

                tokens = data.get("usage", {}).get("total_tokens", 0)

                self.record_call(model, tokens, latency, True)

                self.failure_count = 0

                return data

            except Exception as e:

                self.failure_count += 1

                if self.failure_count >= self.circuit_threshold:
                    self.circuit_open = True

                if attempt == self.MAX_RETRIES - 1:
                    self.record_call(model, 0, 0, False, str(e))
                    return self._fallback_response(str(e))

                time.sleep(1 * (attempt + 1))  # 指数退避

        return self._fallback_response("Max retries exceeded")

    # ==============================
    # Tenant Chat
    # ==============================

    def chat_with_tenant(
        self,
        tenant_id: int,
        question: str,
        intent: str = None,
        user_info: Dict = None,
        config: Dict = None,
        rag_context: str = None,
    ) -> str:
        """
        租户对话
        """

        cache_key = f"doubao:chat:{tenant_id}:{hash(question)}"

        cached = self.cache.get(cache_key)

        if cached:
            return cached

        system_prompt = self.build_system_prompt(tenant_id, config)
        user_prompt = self.build_user_prompt(question, intent, user_info, rag_context)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        model = self.select_model(intent)

        result = self.chat_completion(messages, model)

        if "choices" not in result:
            return "客服系统暂时无法回复，请稍后再试。"

        answer = result["choices"][0]["message"]["content"]

        self.cache.set(cache_key, answer, ttl=300)

        return answer

    # ==============================
    # Model Strategy
    # ==============================

    def select_model(self, intent: str) -> str:

        if intent in ["complaint", "billing", "technical"]:
            return self.MODEL_PRO

        return self.MODEL_LITE

    # ==============================
    # Prompt Builder
    # ==============================

    def build_system_prompt(self, tenant_id: int, config: Dict = None) -> str:
        """
        构建系统提示词
        """

        base_prompt = """
你是一个专业的棋牌游戏客服。

要求：
1. 回复简洁
2. 语气友好
3. 帮助用户解决问题
4. 不要编造不存在的功能
5. 如果不确定，请让用户联系人工客服
"""

        if config and "persona" in config:
            base_prompt += f"\n客服性格：{config['persona']}"

        return base_prompt

    def build_user_prompt(
        self,
        question: str,
        intent: str = None,
        user_info: Dict = None,
        rag_context: str = None,
    ) -> str:
        """
        构建用户提示词
        """

        prompt_parts = []

        # 添加RAG上下文（如果有）
        if rag_context:
            prompt_parts.append(f"【相关知识】\n{rag_context}")

        # 添加用户问题
        prompt_parts.append(f"【用户问题】\n{question}")

        # 添加意图
        if intent:
            prompt_parts.append(f"【用户意图】\n{intent}")

        # 添加用户信息
        if user_info:
            # 过滤敏感信息
            safe_info = {
                "vip_level": user_info.get("vip", 0),
                "language": user_info.get("language", "zh"),
                "platform": user_info.get("platform", "web")
            }
            prompt_parts.append(f"【用户信息】\n{json.dumps(safe_info, ensure_ascii=False)}")

        return "\n\n".join(prompt_parts)

    # ==============================
    # Record API Call
    # ==============================

    def record_call(
        self,
        model: str,
        tokens: int,
        response_time: int,
        success: bool,
        error: str = None,
    ):
        """
        记录API调用
        """

        try:

            call = ApiCall(
                tenant_id=0,
                api_name="doubao",
                tokens_used=tokens,
                cost=self.calculate_cost(model, tokens),
                response_time=response_time,
                status_code=200 if success else 500,
                cached=False,
                error_message=error[:500] if error else None,
            )

            db.session.add(call)
            db.session.commit()

        except Exception as e:
            # 不能在这里使用 current_app，因为可能在异步任务中
            print(f"Record API call failed: {e}")

    # ==============================
    # Cost Calculation
    # ==============================

    def calculate_cost(self, model: str, tokens: int) -> float:
        """
        计算API调用成本
        """
        price_map = {
            self.MODEL_LITE: 0.000002,  # 每token价格
            self.MODEL_PRO: 0.00001,
        }

        price = price_map.get(model, 0.000002)

        return tokens * price

    # ==============================
    # Simple Chat (兼容旧接口)
    # ==============================

    def chat(self, message: str) -> str:
        """
        简单的聊天接口（用于测试）
        """
        messages = [
            {"role": "user", "content": message}
        ]

        result = self.chat_completion(messages)

        if "choices" in result:
            return result["choices"][0]["message"]["content"]
        else:
            return self._fallback_response_text()

    # ==============================
    # Fallback
    # ==============================

    def _fallback_response(self, error_msg: str = None) -> Dict:
        """
        降级响应（返回字典格式）
        """
        return {
            "choices": [
                {
                    "message": {
                        "content": self._fallback_response_text(error_msg)
                    }
                }
            ]
        }

    def _fallback_response_text(self, error_msg: str = None) -> str:
        """
        降级响应文本
        """
        if error_msg:
            return f"客服系统暂时繁忙，请稍后再试。({error_msg})"
        return "当前客服系统繁忙，请稍后再试或联系人工客服。"