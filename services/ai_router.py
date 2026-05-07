import os
import requests
import logging

logger = logging.getLogger(__name__)

DEEPSEEK_API = "https://api.deepseek.com/v1/chat/completions"


def chat(message: str):

    api_key = os.getenv("DEEPSEEK_API_KEY")

    if not api_key:
        return "AI服务未配置"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": os.getenv("DEEPSEEK_MODEL_CHAT", "deepseek-chat"),
        "messages": [
            {
                "role": "user",
                "content": message
            }
        ],
        "temperature": 0.7
    }

    try:

        resp = requests.post(
            DEEPSEEK_API,
            json=payload,
            headers=headers,
            timeout=30
        )

        data = resp.json()

        # 记录真实返回（仅 DEBUG 级别）
        logger.debug("DeepSeek RAW RESPONSE: %s", data)

        if "error" in data:
            logger.error(f"DeepSeek API error: {data['error']}")
            return "AI服务暂时不可用"

        if "choices" in data and len(data["choices"]) > 0:
            return data["choices"][0]["message"]["content"]

        logger.error("DeepSeek response format unexpected")

        return "AI服务暂时不可用"

    except Exception as e:

        logger.error(f"DeepSeek request exception: {e}")

        return "AI服务暂时不可用"