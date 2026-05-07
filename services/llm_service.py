import os
from openai import OpenAI


class LLMService:

    def __init__(self):
        """
        初始化 LLM 服务 - 使用 Doubao 模型
        """
        # 优先使用 ARK_API_KEY（你的 .env 中配置的）
        api_key = os.getenv("ARK_API_KEY") or os.getenv("DOUBAO_API_KEY")
        
        self.client = OpenAI(
            api_key=api_key,
            base_url="https://ark.cn-beijing.volces.com/api/v3"
        )

        self.model = os.getenv("DOUBAO_CHAT_MODEL", "doubao-lite-32k")

        print(f"✅ LLMService initialized with Doubao")
        print(f"   Model: {self.model}")
        print(f"   API Key: {api_key[:10]}..." if api_key else "   API Key: NOT SET")

    # =====================================
    # 基础对话方法（无历史记录）
    # =====================================
    
    def chat(self, prompt: str):
        """
        基础对话，无历史记录
        
        Args:
            prompt: 用户提示
            
        Returns:
            str: AI 回复
        """
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你是一个专业客服助手"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                timeout=20
            )

            return resp.choices[0].message.content

        except Exception as e:
            print("❌ Doubao LLM error:", e)
            return None

    # =====================================
    # 带历史记录的对话方法
    # =====================================
    
    def chat_with_history(self, history, prompt):
        """
        带历史记录的对话
        
        Args:
            history: 历史消息列表，格式为 [{"role": "user/assistant", "content": "消息内容"}, ...]
            prompt: 当前用户问题
            
        Returns:
            str: AI 回复
        """
        try:
            # 构建消息列表
            messages = [
                {"role": "system", "content": "你是一个专业客服助手"}
            ]

            # 添加历史消息
            messages.extend(history)

            # 添加当前用户问题
            messages.append({
                "role": "user",
                "content": prompt
            })

            # 调用 API
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.3,
                timeout=20
            )

            return resp.choices[0].message.content

        except Exception as e:
            print("❌ Doubao LLM chat_with_history error:", e)
            return None

    # =====================================
    # 流式对话方法（可选）
    # =====================================
    
    def chat_stream(self, prompt: str):
        """
        流式对话
        
        Args:
            prompt: 用户提示
            
        Yields:
            str: 流式回复片段
        """
        try:
            stream = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你是一个专业客服助手"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                stream=True
            )

            for chunk in stream:
                if chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content

        except Exception as e:
            print("❌ Doubao LLM stream error:", e)
            yield None

    # =====================================
    # 带历史记录的流式对话
    # =====================================
    
    def chat_with_history_stream(self, history, prompt):
        """
        带历史记录的流式对话
        
        Args:
            history: 历史消息列表
            prompt: 当前用户问题
            
        Yields:
            str: 流式回复片段
        """
        try:
            # 构建消息列表
            messages = [
                {"role": "system", "content": "你是一个专业客服助手"}
            ]

            # 添加历史消息
            messages.extend(history)

            # 添加当前用户问题
            messages.append({
                "role": "user",
                "content": prompt
            })

            # 调用流式 API
            stream = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.3,
                stream=True
            )

            for chunk in stream:
                if chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content

        except Exception as e:
            print("❌ Doubao LLM chat_with_history_stream error:", e)
            yield None


# 创建全局实例
llm_service = LLMService()


# =====================================
# 简单测试
# =====================================

if __name__ == "__main__":
    # 测试代码
    service = LLMService()
    
    # 测试基础对话
    print("=== 测试基础对话 ===")
    response = service.chat("你好，请介绍一下自己")
    print(f"回复: {response}\n")
    
    # 测试带历史记录的对话
    print("=== 测试带历史记录的对话 ===")
    history = [
        {"role": "user", "content": "你好"},
        {"role": "assistant", "content": "你好！我是客服助手，有什么可以帮你的？"}
    ]
    response = service.chat_with_history(history, "我想问一下充值问题")
    print(f"回复: {response}")
    
    print("\n✅ LLMService 测试完成")