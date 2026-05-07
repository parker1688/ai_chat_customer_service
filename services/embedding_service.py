import os
import requests
from typing import List


class EmbeddingService:
    """
    Embedding 服务
    单例模式
    """

    _instance = None
    DIM = 1536  # embedding 向量维度

    def __new__(cls):
        """单例模式：确保只有一个实例"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)

            # 从环境变量获取配置
            cls._instance.api_key = os.getenv("ARK_API_KEY")
            cls._instance.base_url = os.getenv("DOUBAO_API_URL", "https://ark.cn-beijing.volces.com/api/v3")
            cls._instance.model = (
                os.getenv("DOUBAO_EMBEDDING_ENDPOINT")
                or os.getenv("ARK_EMBEDDING_ENDPOINT_ID")
                or os.getenv("DOUBAO_EMBEDDING_MODEL")
                or os.getenv("EMBEDDING_MODEL")
                or "doubao-embedding-v1"
            )

            print("✅ EmbeddingService initialized (singleton)")

        return cls._instance

    @staticmethod
    def embed(text: str) -> List[float]:
        """
        单文本向量 - 静态方法

        Args:
            text: 输入文本

        Returns:
            List[float]: 向量，失败时返回零向量
        """
        try:
            # 获取实例配置
            instance = EmbeddingService()
            api_key = instance.api_key
            base_url = instance.base_url
            model = instance.model

            resp = requests.post(
                f"{base_url}/embeddings",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": model,
                    "input": text
                },
                timeout=30
            )

            resp.raise_for_status()
            data = resp.json()

            return data["data"][0]["embedding"]

        except Exception as e:
            print("❌ embedding error:", e)
            # fallback 向量
            return [0.0] * EmbeddingService.DIM

    def batch_embed(self, texts: List[str]) -> List[List[float]]:
        """
        批量向量

        Args:
            texts: 文本列表

        Returns:
            List[List[float]]: 向量列表，失败时返回零向量列表
        """
        try:
            resp = requests.post(
                f"{self.base_url}/embeddings",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": self.model,
                    "input": texts
                },
                timeout=60
            )

            resp.raise_for_status()
            data = resp.json()

            vectors = [None] * len(texts)

            for item in data["data"]:
                vectors[item["index"]] = item["embedding"]

            return vectors

        except Exception as e:
            print("❌ batch embedding error:", e)
            # fallback 向量列表
            return [[0.0] * self.DIM for _ in texts]

    # =====================================
    # 相似度计算（可选）
    # =====================================

    @staticmethod
    def cosine_similarity(vec1: List[float], vec2: List[float]) -> float:
        """
        计算两个向量的余弦相似度

        Args:
            vec1: 向量1
            vec2: 向量2

        Returns:
            float: 相似度 (-1 到 1)
        """
        import math

        if not vec1 or not vec2:
            return 0

        # 计算点积
        dot_product = sum(a * b for a, b in zip(vec1, vec2))

        # 计算模长
        norm1 = math.sqrt(sum(a * a for a in vec1))
        norm2 = math.sqrt(sum(b * b for b in vec2))

        if norm1 == 0 or norm2 == 0:
            return 0

        return dot_product / (norm1 * norm2)


# =====================================
# 简单测试
# =====================================

if __name__ == "__main__":
    # 测试代码
    service1 = EmbeddingService()
    service2 = EmbeddingService()

    print(f"是否同一个实例: {service1 is service2}")  # 应该输出 True

    # 测试1：单文本 embedding - 使用静态方法
    text = "你好，世界"
    vec = EmbeddingService.embed(text)

    print(f"\n文本: {text}")
    print(f"向量维度: {len(vec)}")
    print(f"向量前5个值: {vec[:5]}")

    # 测试2：批量 embedding
    texts = ["你好", "世界", "测试"]
    vecs = service1.batch_embed(texts)
    print(f"\n批量生成: {len(vecs)} 个向量")

    # 测试3：相似度计算
    if len(vecs) >= 2 and vecs[0] and vecs[1]:
        similarity = service1.cosine_similarity(vecs[0], vecs[1])
        print(f"相似度: {similarity:.4f}")

    print("\n✅ EmbeddingService 测试完成")