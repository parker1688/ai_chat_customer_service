# services/rag_service.py
"""
RAG Service - 增强版，集成知识库检索
轻量级向量检索实现，完全兼容原有接口
"""
import logging
import math
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

# 导入知识库服务
from services.knowledge_service import KnowledgeService


def cosine_similarity(v1, v2):
    """计算余弦相似度"""
    if not v1 or not v2:
        return 0
    dot = sum(a * b for a, b in zip(v1, v2))
    norm1 = math.sqrt(sum(a * a for a in v1))
    norm2 = math.sqrt(sum(b * b for b in v2))
    if norm1 == 0 or norm2 == 0:
        return 0
    return dot / (norm1 * norm2)


class SimpleEmbedding:
    """
    简单 embedding（兼容旧接口）
    可替换为 text2vec, bge, openai 等
    """
    
    def __init__(self):
        # 尝试使用真实的embedding服务
        try:
            from core.embedding import EmbeddingService
            self.real_embedding = EmbeddingService()
            self.use_real = True
        except:
            self.use_real = False
    
    def embed(self, text: str) -> List[float]:
        """
        生成文本向量
        """
        if self.use_real:
            result = self.real_embedding.embed(text)
            if result:
                return result
        
        # 降级到简单哈希方法
        vec = [0] * 128
        for i, c in enumerate(text):
            vec[i % 128] += ord(c)
        # 归一化
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec


class VectorStore:
    """
    向量存储（兼容旧接口，但优先使用知识库）
    """
    
    def __init__(self):
        self.embedding = SimpleEmbedding()
        self.documents: List[Dict] = []
        self.knowledge_service = KnowledgeService()
        self._use_knowledge_base = True

    def add(self, text: str, metadata=None):
        """
        添加文档（兼容旧接口）
        注意：此方法为兼容保留，实际应使用知识库服务
        """
        # 同时添加到内存（保持兼容）
        emb = self.embedding.embed(text)
        self.documents.append({
            "text": text,
            "embedding": emb,
            "metadata": metadata or {}
        })

    def search(self, query: str, top_k=5, tenant_id: int = 1):
        """
        搜索相关知识（优先使用知识库）
        """
        # 优先使用知识库搜索
        if self._use_knowledge_base:
            try:
                results = self.knowledge_service.search_knowledge(
                    tenant_id=tenant_id,
                    query=query,
                    top_k=top_k,
                    use_vector=True,
                    min_score=0.4
                )
                
                if results:
                    return [
                        {
                            "text": r.get('response', ''),
                            "score": r.get('score', 0),
                            "metadata": {
                                'id': r['id'],
                                'category': r.get('category'),
                                'content': r.get('content'),
                                'keywords': r.get('keywords'),
                                'source': 'knowledge_base'
                            }
                        }
                        for r in results
                    ]
            except Exception as e:
                logger.warning(f"知识库搜索失败，降级到内存搜索: {e}")
        
        # 降级到内存搜索
        q_emb = self.embedding.embed(query)
        results = []
        
        for doc in self.documents:
            score = cosine_similarity(q_emb, doc["embedding"])
            results.append({
                "text": doc["text"],
                "score": score,
                "metadata": doc["metadata"]
            })
        
        results.sort(key=lambda x: x["score"], reverse=True)
        results = [r for r in results if r["score"] > 0.2]
        
        return results[:top_k]


class RagService:
    """
    RAG服务 - 增强版
    完全兼容原有接口
    """
    
    def __init__(self):
        self.vector_store = VectorStore()
        self.knowledge_service = KnowledgeService()
        self._load_default_docs()

    def _load_default_docs(self):
        """
        加载默认文档（仅在没有数据时使用）
        """
        # 检查是否已有知识库数据
        try:
            count = self.knowledge_service.get_knowledge_list(page=1, per_page=1)
            if count.get('total', 0) > 0:
                return  # 已有数据，不加载默认
        except:
            pass
        
        # 加载默认文档
        docs = [
            "AI客服系统支持自动回复用户问题",
            "系统支持多租户架构",
            "可以配置知识库进行自动回答",
            "支持管理员后台管理用户和客服"
        ]
        
        for d in docs:
            self.vector_store.add(d)

    def add_document(self, text: str, metadata=None):
        """
        添加文档（兼容旧接口）
        """
        self.vector_store.add(text, metadata)

    def search(self, query: str, top_k=3, tenant_id: int = 1):
        """
        搜索相关知识
        
        Args:
            query: 查询文本
            top_k: 返回数量
            tenant_id: 租户ID
            
        Returns:
            搜索结果列表
        """
        return self.vector_store.search(query, top_k, tenant_id)

    def query(self, question: str, tenant_id: int = 1) -> Dict:
        """
        查询并生成上下文
        
        Args:
            question: 用户问题
            tenant_id: 租户ID
            
        Returns:
            {
                'context': str,  # 格式化后的上下文
                'sources': List[Dict]  # 来源信息
            }
        """
        docs = self.search(question, top_k=3, tenant_id=tenant_id)
        
        if not docs:
            return {
                "context": "",
                "sources": []
            }
        
        # 构建上下文
        context_parts = []
        sources = []
        
        for i, doc in enumerate(docs, 1):
            context_parts.append(f"{i}. {doc['text']}")
            sources.append({
                'content': doc['text'],
                'score': doc['score'],
                'metadata': doc.get('metadata', {})
            })
        
        context = "\n".join(context_parts)
        
        return {
            "context": context,
            "sources": sources
        }
    
    def get_context_for_prompt(self, question: str, tenant_id: int = 1, max_length: int = 500) -> str:
        """
        获取用于提示词的上下文（限制长度）
        
        Args:
            question: 用户问题
            tenant_id: 租户ID
            max_length: 最大长度
            
        Returns:
            上下文字符串
        """
        result = self.query(question, tenant_id)
        context = result.get('context', '')
        
        # 限制长度
        if len(context) > max_length:
            context = context[:max_length] + "..."
        
        return context
    
    def has_knowledge(self, question: str, tenant_id: int = 1, threshold: float = 0.5) -> bool:
        """
        检查是否有相关知识（用于判断是否需要转人工）
        
        Args:
            question: 用户问题
            tenant_id: 租户ID
            threshold: 相似度阈值
            
        Returns:
            是否有相关知识
        """
        docs = self.search(question, top_k=1, tenant_id=tenant_id)
        if docs and docs[0].get('score', 0) >= threshold:
            return True
        return False


# 保持全局实例（兼容旧代码）
rag_service = RagService()


# 测试代码
if __name__ == "__main__":
    # 测试RAG服务
    service = RagService()
    
    # 测试搜索
    question = "如何充值"
    result = service.query(question, tenant_id=1)
    
    print(f"问题: {question}")
    print(f"上下文: {result['context']}")
    print(f"来源数量: {len(result['sources'])}")
    
    for source in result['sources']:
        print(f"  - {source['content'][:50]}... (score: {source['score']:.3f})")
    
    print("\n✅ RAGService 增强完成")