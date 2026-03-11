import requests
from flask import current_app


class DeepSeekService:

    def __init__(self, api_key=None):

        try:
            self.api_key = api_key or current_app.config.get("DEEPSEEK_API_KEY")
        except RuntimeError:
            self.api_key = api_key

        self.url = "https://api.deepseek.com/v1/chat/completions"

    def chat(self, message):

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": "deepseek-chat",
            "messages": [
                {
                    "role": "user",
                    "content": message
                }
            ],
            "temperature": 0.7
        }

        try:

            r = requests.post(
                self.url,
                headers=headers,
                json=payload,
                timeout=30
            )

            data = r.json()

            # 打印真实返回
            print("DeepSeek RAW RESPONSE:", data)

            if "error" in data:
                print("DeepSeek ERROR:", data["error"])
                return "AI服务暂时不可用"

            if "choices" in data:
                return data["choices"][0]["message"]["content"]

            return "AI服务暂时不可用"

        except Exception as e:

            print("DeepSeek Exception:", str(e))

            return "AI服务暂时不可用"