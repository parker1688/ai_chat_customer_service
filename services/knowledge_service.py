from sqlalchemy import text, or_
from extensions import db
from models.knowledge_base import KnowledgeBase
from models.admin import Admin
from services.embedding_service import EmbeddingService
from typing import List, Dict, Optional
from datetime import datetime


class KnowledgeService:
    """
    知识库服务 - RAG 核心实现
    向量搜索优先，关键词搜索作为 fallback
    """

    def __init__(self):
        """初始化知识库服务"""
        self.embedding_service = EmbeddingService()

    # =====================================
    # 向量搜索（核心 RAG）
    # =====================================

    def vector_search(
        self,
        tenant_id: int,
        query: str,
        top_k: int = 5
    ) -> List[Dict]:
        """
        向量相似度搜索
        
        Args:
            tenant_id: 租户ID
            query: 查询文本
            top_k: 返回结果数量
            
        Returns:
            List[Dict]: 搜索结果列表，包含 response, category, score 等
        """
        # 1. 生成查询向量
        embedding = self.embedding_service.embed(query)

        if not embedding:
            print(f"⚠️ 向量生成失败: {query[:50]}...")
            return []

        # 2. 执行向量搜索（使用 pgvector）
        sql = """
        SELECT
            id,
            category,
            keywords,
            response,
            use_count,
            1 - (embedding <=> :embedding) AS score
        FROM knowledge_base
        WHERE tenant_id = :tenant_id
        AND is_active = true
        ORDER BY embedding <=> :embedding
        LIMIT :top_k
        """

        result = db.session.execute(
            text(sql),
            {
                "tenant_id": tenant_id,
                "embedding": embedding,
                "top_k": top_k
            }
        )

        # 3. 格式化结果
        rows = []
        for row in result:
            rows.append({
                "id": row.id,
                "category": row.category,
                "keywords": row.keywords,
                "response": row.response,
                "score": float(row.score)
            })
            # 更新使用统计
            self._update_usage(row.id)

        if rows:
            print(f"✅ 向量搜索完成: {len(rows)} 条结果")
        else:
            print("ℹ️ 向量搜索无结果")

        return rows

    # =====================================
    # 关键词搜索（fallback）
    # =====================================

    def keyword_search(
        self,
        tenant_id: int,
        query: str,
        top_k: int = 5
    ) -> List[Dict]:
        """
        关键词搜索（当向量搜索无结果时的后备方案）
        匹配分类和关键词
        """
        sql = """
        SELECT
            id,
            category,
            keywords,
            response,
            1 AS score
        FROM knowledge_base
        WHERE tenant_id = :tenant_id
        AND is_active = true
        AND (
            category ILIKE :query
            OR keywords ILIKE :query
            OR response ILIKE :query
        )
        LIMIT :top_k
        """

        result = db.session.execute(
            text(sql),
            {
                "tenant_id": tenant_id,
                "query": f"%{query}%",
                "top_k": top_k
            }
        )

        rows = []
        for row in result:
            rows.append({
                "id": row.id,
                "category": row.category,
                "keywords": row.keywords,
                "response": row.response,
                "score": 1.0
            })
            # 更新使用统计
            self._update_usage(row.id)

        if rows:
            print(f"✅ 关键词搜索完成: {len(rows)} 条结果")

        return rows

    # =====================================
    # RAG 搜索入口
    # =====================================

    def search(
        self,
        tenant_id: int,
        query: str,
        top_k: int = 5
    ) -> List[Dict]:
        """
        RAG 搜索入口 - 向量优先，关键词后备
        
        Args:
            tenant_id: 租户ID
            query: 查询文本
            top_k: 返回结果数量
            
        Returns:
            List[Dict]: 搜索结果列表
        """
        # 1. 先尝试向量搜索
        results = self.vector_search(
            tenant_id,
            query,
            top_k
        )

        # 2. 如果有结果，直接返回
        if results:
            return results

        # 3. 无结果时使用关键词搜索作为 fallback
        print("ℹ️ 向量搜索无结果，使用关键词搜索")
        return self.keyword_search(
            tenant_id,
            query,
            top_k
        )

    # =====================================
    # 知识管理
    # =====================================

    def create_knowledge(self, data: dict, created_by: int) -> KnowledgeBase:
        """
        创建知识条目
        """
        # 生成 embedding
        embedding = self.embedding_service.embed(data.get("response", ""))

        if not embedding or len(embedding) != 1536:
            embedding = [0.0] * 1536

        knowledge = KnowledgeBase(
            tenant_id=data["tenant_id"],
            category=data["category"],
            keywords=data.get("keywords", ""),
            response=data["response"],
            title=data.get("title", ""),
            content=data.get("content", data["response"]),
            embedding=embedding,
            created_by=created_by,
            is_active=data.get("is_active", True)
        )

        db.session.add(knowledge)
        db.session.commit()

        return knowledge

    def update_knowledge(self, knowledge_id: int, data: dict) -> KnowledgeBase:
        """
        更新知识条目
        """
        knowledge = KnowledgeBase.query.get(knowledge_id)
        if not knowledge:
            return None

        # 更新字段
        updatable_fields = ['category', 'keywords', 'response', 'title', 'content', 'is_active']
        for field in updatable_fields:
            if field in data:
                setattr(knowledge, field, data[field])

        # 如果回复话术有更新，重新生成 embedding
        if 'response' in data and data['response'] != knowledge.response:
            embedding = self.embedding_service.embed(data['response'])
            if embedding and len(embedding) == 1536:
                knowledge.embedding = embedding

        knowledge.updated_at = datetime.utcnow()
        db.session.commit()

        return knowledge

    def delete_knowledge(self, knowledge_id: int) -> bool:
        """
        删除知识条目
        """
        knowledge = KnowledgeBase.query.get(knowledge_id)
        if not knowledge:
            return False

        db.session.delete(knowledge)
        db.session.commit()
        return True

    def get_knowledge_list(self, tenant_id: int = None, category: str = None, 
                          page: int = 1, per_page: int = 20):
        """
        获取知识库列表 - 修复版
        """
        try:
            query = KnowledgeBase.query

            if tenant_id:
                query = query.filter_by(tenant_id=tenant_id)
            if category:
                query = query.filter_by(category=category)

            pagination = query.order_by(KnowledgeBase.id.desc()).paginate(
                page=page, per_page=per_page, error_out=False
            )

            # 获取创建人信息
            items = []
            for item in pagination.items:
                # 手动构建字典，避免调用可能不存在的 to_dict 方法
                item_dict = {
                    'id': item.id,
                    'tenant_id': item.tenant_id,
                    'category': item.category,
                    'keywords': item.keywords,
                    'response': item.response,
                    'title': getattr(item, 'title', ''),
                    'content': getattr(item, 'content', ''),
                    'use_count': getattr(item, 'use_count', 0),
                    'last_used': item.last_used.isoformat() if hasattr(item, 'last_used') and item.last_used else None,
                    'is_active': item.is_active,
                    'created_at': item.created_at.isoformat() if item.created_at else None,
                    'updated_at': item.updated_at.isoformat() if hasattr(item, 'updated_at') and item.updated_at else None
                }
                
                # 添加创建人信息
                if hasattr(item, 'created_by') and item.created_by:
                    creator = Admin.query.get(item.created_by)
                    item_dict['creator_name'] = creator.username if creator else None
                    item_dict['created_by'] = item.created_by
                
                items.append(item_dict)

            return {
                'items': items,
                'total': pagination.total,
                'page': page,
                'per_page': per_page,
                'pages': pagination.pages
            }
            
        except Exception as e:
            print(f"获取知识库列表失败: {str(e)}")
            # 返回空数据，避免前端崩溃
            return {
                'items': [],
                'total': 0,
                'page': page,
                'per_page': per_page,
                'pages': 0
            }

    def _update_usage(self, knowledge_id: int):
        """
        更新使用统计
        """
        try:
            knowledge = KnowledgeBase.query.get(knowledge_id)
            if knowledge:
                knowledge.use_count = (knowledge.use_count or 0) + 1
                knowledge.last_used = datetime.utcnow()
                db.session.commit()
        except:
            # 静默失败，不影响主流程
            pass

    # =====================================
    # 文本切块（保留原有功能）
    # =====================================

    def split_text(self, text: str, chunk_size: int = 300, overlap: int = 50) -> List[str]:
        """
        文本切块
        """
        chunks = []

        start = 0
        text_length = len(text)

        while start < text_length:
            end = start + chunk_size
            chunk = text[start:end]
            chunks.append(chunk)
            start = end - overlap

        return chunks
