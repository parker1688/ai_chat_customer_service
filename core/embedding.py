# core/embedding.py
"""
Embedding 服务 - 增强版
支持向量生成，用于知识库的向量搜索
"""
import os
import math
import hashlib
import logging
import requests
from typing import List, Optional
from functools import lru_cache
import numpy as np

logger = logging.getLogger(__name__)


class EmbeddingService:
    """
    Embedding 服务 - 增强版
    支持多种向量模型，带缓存和降级方案
    """

    _instance = None
    DIM = 1536  # embedding 向量维度

    def __new__(cls):
        """单例模式：确保只有一个实例"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self._initialized = True

        # 从环境变量获取配置
        self.api_key = os.getenv("DOUBAO_API_KEY") or os.getenv("ARK_API_KEY")
        self.base_url = os.getenv("DOUBAO_API_URL", "https://ark.cn-beijing.volces.com/api/v3")
        
        # 文本 embedding 的优先模型（若不可用会自动尝试 endpoint/multimodal）
        self.model = (
            os.getenv("DOUBAO_EMBEDDING_MODEL")
            or os.getenv("EMBEDDING_MODEL")
            or "doubao-embedding-v1"
        )
        
        # 保存原始endpoint ID供其他用途
        self.endpoint_id = os.getenv("DOUBAO_EMBEDDING_ENDPOINT") or os.getenv("ARK_EMBEDDING_ENDPOINT_ID")

        # 备选方案：使用本地 TF-IDF（当远程服务不可用时）
        self._use_local = False
        self._vocab = {}
        self._idf = {}
        
        # 新增：TF-IDF向量化器
        self.tfidf_vectorizer = None
        self._corpus = []
        
        # 新增：缓存统计
        self._cache_hits = 0
        self._cache_misses = 0

        logger.info(f"EmbeddingService initialized (model: {self.model})")

    @lru_cache(maxsize=1000)
    def embed_cached(self, text: str) -> Optional[List[float]]:
        """
        带缓存的向量化（推荐使用）
        """
        return self.embed(text)
    
    def get_cache_stats(self):
        """获取缓存统计"""
        return {
            'hits': self._cache_hits,
            'misses': self._cache_misses,
            'hit_rate': self._cache_hits / (self._cache_hits + self._cache_misses) if (self._cache_hits + self._cache_misses) > 0 else 0
        }

    def _normalize_embedding_dim(self, vec: List[float]) -> List[float]:
        """统一向量维度，避免远程模型维度与本地检索维度不一致。"""
        if not vec:
            return vec
        if len(vec) == self.DIM:
            return vec
        if len(vec) > self.DIM:
            return vec[:self.DIM]
        return vec + [0.0] * (self.DIM - len(vec))

    def embed(self, text: str) -> Optional[List[float]]:
        """
        单文本向量化 - 增强版

        Args:
            text: 输入文本

        Returns:
            List[float]: 向量，失败时返回 None
        """
        if not text:
            return None

        # 截断过长文本
        if len(text) > 8000:
            text = text[:8000]

        # 尝试远程 API
        if not self._use_local:
            result = self._embed_remote(text)
            if result:
                return result

            # 远程失败，切换到本地模式
            logger.warning("Remote embedding failed, switching to local TF-IDF mode")
            self._use_local = True
            self._build_corpus(text)

        # 本地模式（使用TF-IDF）
        return self._embed_local_tfidf(text)

    def _embed_remote_text(self, text: str) -> Optional[List[float]]:
        """
        远程文本向量化：优先 /embeddings，必要时回退到 /embeddings/multimodal（仅文本输入）。
        """
        if not self.api_key:
            return None

        def _request_embedding(model_or_endpoint: str) -> Optional[List[float]]:
            resp = requests.post(
                f"{self.base_url}/embeddings",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": model_or_endpoint,
                    "input": text
                },
                timeout=8
            )
            resp.raise_for_status()
            data = resp.json()
            if "data" in data and len(data["data"]) > 0:
                vec = data["data"][0]["embedding"]
                return self._normalize_embedding_dim(vec)
            return None

        def _request_multimodal_text_embedding(model_or_endpoint: str) -> Optional[List[float]]:
            resp = requests.post(
                f"{self.base_url}/embeddings/multimodal",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": model_or_endpoint,
                    "input": [
                        {
                            "type": "text",
                            "text": text,
                        }
                    ],
                },
                timeout=8,
            )
            resp.raise_for_status()
            data = resp.json()
            vec = None
            if isinstance(data.get("data"), dict) and "embedding" in data["data"]:
                vec = data["data"]["embedding"]
            elif isinstance(data.get("data"), list) and data["data"]:
                vec = data["data"][0].get("embedding")
            if vec:
                return self._normalize_embedding_dim(vec)
            return None

        try:
            return _request_embedding(self.model)
        except Exception as e:
            status_code = getattr(getattr(e, "response", None), "status_code", None)
            if status_code == 404 and self.endpoint_id and self.endpoint_id != self.model:
                logger.warning(
                    "Embedding model not found (%s), trying endpoint_id fallback: %s",
                    self.model,
                    self.endpoint_id,
                )
                try:
                    return _request_embedding(self.endpoint_id)
                except Exception as fallback_e:
                    logger.warning(
                        "Remote text embedding fallback failed: %s; model=%s, endpoint_id=%s, base_url=%s",
                        fallback_e,
                        self.model,
                        self.endpoint_id,
                        self.base_url,
                    )

            # 文本接口不可用时，自动尝试多模态接口的纯文本输入模式
            try:
                if self.endpoint_id:
                    vec = _request_multimodal_text_embedding(self.endpoint_id)
                    if vec:
                        logger.info("Using multimodal endpoint fallback for text embedding: %s", self.endpoint_id)
                        return vec
                return _request_multimodal_text_embedding(self.model)
            except Exception as multimodal_e:
                logger.error(
                    "Remote embedding multimodal fallback failed: %s; model=%s, endpoint_id=%s, base_url=%s",
                    multimodal_e,
                    self.model,
                    self.endpoint_id,
                    self.base_url,
                )
                return None

    def embed_multimodal(self, text: str, image_url: str) -> Optional[List[float]]:
        """
        图文多模态向量化。

        Args:
            text: 文本内容
            image_url: 图片 URL

        Returns:
            List[float]: 统一维度后的向量，失败返回 None
        """
        if not self.api_key or not text or not image_url:
            return None

        model_or_endpoint = self.endpoint_id or self.model
        try:
            resp = requests.post(
                f"{self.base_url}/embeddings/multimodal",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model_or_endpoint,
                    "input": [
                        {"type": "text", "text": text},
                        {"type": "image_url", "image_url": {"url": image_url}},
                    ],
                },
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()

            vec = None
            if isinstance(data.get("data"), dict) and "embedding" in data["data"]:
                vec = data["data"]["embedding"]
            elif isinstance(data.get("data"), list) and data["data"]:
                vec = data["data"][0].get("embedding")

            if vec:
                return self._normalize_embedding_dim(vec)
            return None
        except Exception as e:
            logger.error("Remote multimodal embedding error: %s", e)
            return None

    def _embed_remote(self, text: str) -> Optional[List[float]]:
        """兼容旧接口，内部转发到文本远程向量化。"""
        return self._embed_remote_text(text)

    def _embed_local_tfidf(self, text: str) -> List[float]:
        """
        使用TF-IDF的本地向量（比简单哈希好）
        """
        try:
            # 尝试使用sklearn的TF-IDF
            from sklearn.feature_extraction.text import TfidfVectorizer
            
            if self.tfidf_vectorizer is None and self._corpus:
                self.tfidf_vectorizer = TfidfVectorizer(
                    max_features=self.DIM,
                    min_df=1,
                    max_df=0.95
                )
                self.tfidf_vectorizer.fit(self._corpus)
            
            if self.tfidf_vectorizer:
                vec = self.tfidf_vectorizer.transform([text]).toarray()[0]
                # 归一化
                norm = np.linalg.norm(vec)
                if norm > 0:
                    vec = vec / norm
                return vec.tolist()
        except ImportError:
            # 如果没有sklearn，使用简单哈希方法
            pass
        except Exception as e:
            logger.error(f"TF-IDF embedding failed: {e}")
        
        # 降级到简单哈希方法
        return self._embed_local_hash(text)

    def _embed_local_hash(self, text: str) -> List[float]:
        """
        简单哈希向量化（降级方案）
        """
        words = text.lower().split()
        vector = [0.0] * self.DIM

        for word in words:
            # 使用哈希将词映射到向量维度
            hash_val = int(hashlib.md5(word.encode()).hexdigest(), 16)
            idx = hash_val % self.DIM
            # TF 计数
            vector[idx] += 1

        # 归一化
        norm = math.sqrt(sum(v * v for v in vector))
        if norm > 0:
            vector = [v / norm for v in vector]

        return vector

    def _embed_local(self, text: str) -> List[float]:
        """
        本地向量化（兼容旧接口）
        """
        return self._embed_local_hash(text)

    def _build_corpus(self, text: str):
        """
        构建语料库用于TF-IDF
        """
        words = text.lower().split()
        for word in words:
            self._vocab[word] = self._vocab.get(word, 0) + 1
        self._corpus.append(text)
        
        # 限制语料库大小
        if len(self._corpus) > 1000:
            self._corpus = self._corpus[-500:]

    def batch_embed(self, texts: List[str]) -> List[Optional[List[float]]]:
        """
        批量向量化 - 增强版

        Args:
            texts: 文本列表

        Returns:
            List[Optional[List[float]]]: 向量列表
        """
        if not texts:
            return []

        # 尝试批量远程请求
        if not self._use_local and self.api_key:
            try:
                # 截断过长文本
                truncated = [t[:8000] if t else "" for t in texts]

                resp = requests.post(
                    f"{self.base_url}/embeddings",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": self.model,
                        "input": truncated
                    },
                    timeout=60
                )

                resp.raise_for_status()
                data = resp.json()

                results = [None] * len(texts)
                for item in data.get("data", []):
                    idx = item.get("index", 0)
                    if idx < len(results):
                        results[idx] = item.get("embedding")

                # 对于失败的，使用本地方法
                for i, r in enumerate(results):
                    if r is None and texts[i]:
                        results[i] = self._embed_local_tfidf(texts[i])

                return results

            except Exception as e:
                logger.warning(f"Batch embedding error: {e}; fallback to per-item remote embedding")

                # 批量接口失败时，逐条复用双通道远程逻辑
                per_item_results: List[Optional[List[float]]] = []
                remote_success = 0
                for t in texts:
                    if not t:
                        per_item_results.append(None)
                        continue
                    vec = self._embed_remote_text(t)
                    if vec:
                        remote_success += 1
                        per_item_results.append(vec)
                    else:
                        per_item_results.append(self._embed_local_tfidf(t))

                # 全部远程失败再切本地模式，避免误切换
                if remote_success == 0:
                    self._use_local = True

                return per_item_results

        # 本地模式
        return [self._embed_local_tfidf(t) if t else None for t in texts]

    def batch_embed_optimized(self, texts: List[str], batch_size: int = 20) -> List[Optional[List[float]]]:
        """
        优化的批量向量化（分批次处理）
        """
        results = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i+batch_size]
            batch_results = self.batch_embed(batch)
            results.extend(batch_results)
        return results

    def cosine_similarity(self, vec1: List[float], vec2: List[float]) -> float:
        """
        计算两个向量的余弦相似度

        Args:
            vec1: 向量1
            vec2: 向量2

        Returns:
            float: 相似度 (-1 到 1)
        """
        if not vec1 or not vec2:
            return 0.0

        # 计算点积
        dot_product = sum(a * b for a, b in zip(vec1, vec2))

        # 计算模长
        norm1 = math.sqrt(sum(a * a for a in vec1))
        norm2 = math.sqrt(sum(b * b for b in vec2))

        if norm1 == 0 or norm2 == 0:
            return 0.0

        return dot_product / (norm1 * norm2)

    def similarity_search(self, query_vec: List[float], vectors: List[List[float]],
                          top_k: int = 5) -> List[tuple]:
        """
        在向量列表中搜索最相似的

        Args:
            query_vec: 查询向量
            vectors: 向量列表
            top_k: 返回数量

        Returns:
            List[tuple]: (索引, 相似度) 列表
        """
        if not query_vec or not vectors:
            return []

        similarities = []
        for idx, vec in enumerate(vectors):
            if vec:
                sim = self.cosine_similarity(query_vec, vec)
                similarities.append((idx, sim))

        similarities.sort(key=lambda x: x[1], reverse=True)
        return similarities[:top_k]


# 创建全局实例
embedding_service = EmbeddingService()


# 便捷函数
def embed_text(text: str) -> Optional[List[float]]:
    """单文本向量化"""
    return embedding_service.embed(text)


def batch_embed_texts(texts: List[str]) -> List[Optional[List[float]]]:
    """批量向量化"""
    return embedding_service.batch_embed(texts)


# 测试代码
if __name__ == "__main__":
    service = EmbeddingService()

    # 测试单文本
    text = "你好，世界"
    vec = service.embed(text)
    print(f"文本: {text}")
    print(f"向量维度: {len(vec) if vec else 0}")
    if vec:
        print(f"前5个值: {vec[:5]}")

    # 测试批量
    texts = ["你好", "世界", "测试"]
    vecs = service.batch_embed(texts)
    print(f"批量生成: {len(vecs)} 个向量")

    # 测试相似度
    if vecs[0] and vecs[1]:
        sim = service.cosine_similarity(vecs[0], vecs[1])
        print(f"相似度: {sim:.4f}")
        
    # 测试缓存
    vec_cached = service.embed_cached(text)
    print(f"缓存测试: {'成功' if vec_cached else '失败'}")
    print(f"缓存统计: {service.get_cache_stats()}")
    
    print("\n✅ EmbeddingService 增强完成")