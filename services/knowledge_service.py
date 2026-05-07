# services/knowledge_service.py
"""
知识库服务层 - 增强版，支持向量搜索和混合检索
"""
import hashlib
from datetime import datetime
from typing import List, Dict, Any, Optional
from sqlalchemy import or_, func, desc, text
from sqlalchemy.sql.expression import cast

from extensions import db
from models.knowledge_base import KnowledgeBase
from models.knowledge_history import KnowledgeHistory
from models.admin import Admin
from core.embedding import EmbeddingService
from core.cache import bump_stats_cache_version


class KnowledgeService:
    """知识库服务类 - 增强版支持混合搜索"""

    def __init__(self):
        self.embedding_service = EmbeddingService()

    @staticmethod
    def _normalize_text(value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()

    def _build_import_fingerprint(self, item: Dict[str, Any]) -> str:
        tenant_id = item.get('tenant_id') or 0
        category = self._normalize_text(item.get('category')).lower()
        content = self._normalize_text(item.get('content'))
        response = self._normalize_text(item.get('response'))
        raw = f"{tenant_id}|{category}|{content}|{response}"
        return hashlib.sha256(raw.encode('utf-8')).hexdigest()

    def _generate_embedding(self, data: Dict[str, Any]) -> Optional[List[float]]:
        """
        根据请求内容自动选择文本或图文向量化。
        说明：image_url 仅用于生成向量，不入库（当前 schema 无该字段）。
        """
        text_for_embedding = data.get('content') or data.get('response', '')
        image_url = data.get('image_url')

        if not text_for_embedding:
            return None

        try:
            if image_url:
                vec = self.embedding_service.embed_multimodal(text_for_embedding, image_url)
                if vec:
                    return vec
            return self.embedding_service.embed(text_for_embedding)
        except Exception as e:
            print(f"生成向量失败: {e}")
            return None

    def get_knowledge_list(self, tenant_id: Optional[int] = None, category: Optional[str] = None,
                           status: Optional[str] = None, page: int = 1, per_page: int = 20):
        """
        获取知识库列表
        """
        try:
            query = KnowledgeBase.query

            if tenant_id:
                query = query.filter_by(tenant_id=tenant_id)
            if category:
                query = query.filter_by(category=category)
            if status == 'pending':
                query = query.filter_by(is_active=False)
            elif status == 'active':
                query = query.filter_by(is_active=True)

            pagination = query.order_by(desc(KnowledgeBase.id)).paginate(
                page=page, per_page=per_page, error_out=False
            )

            # 获取创建人信息
            items = []
            for knowledge in pagination.items:
                item_dict = knowledge.to_dict()
                if knowledge.created_by:
                    admin = db.session.get(Admin, knowledge.created_by)
                    item_dict['creator_name'] = admin.username if admin else 'system'
                else:
                    item_dict['creator_name'] = 'system'
                items.append(item_dict)

            return {
                'items': items,
                'total': pagination.total,
                'page': pagination.page,
                'per_page': pagination.per_page,
                'pages': pagination.pages
            }

        except Exception as e:
            raise Exception(f"获取知识库列表失败: {str(e)}")

    def create_knowledge(self, data: Dict[str, Any], created_by: int) -> KnowledgeBase:
        """
        创建知识条目，自动生成向量
        """
        try:
            # 生成向量（支持 image_url 图文输入）
            embedding = self._generate_embedding(data)

            knowledge = KnowledgeBase(
                tenant_id=data.get('tenant_id'),
                category=data.get('category'),
                title=data.get('title'),
                content=data.get('content'),
                response=data.get('response'),
                keywords=data.get('keywords', ''),
                embedding=embedding,
                is_active=False,  # 默认禁用，等待审核
                created_by=created_by
            )

            db.session.add(knowledge)
            db.session.flush()

            # 记录创建历史
            history = KnowledgeHistory(
                knowledge_id=knowledge.id,
                version=1,
                content=knowledge.content,
                response=knowledge.response,
                category=knowledge.category,
                keywords=knowledge.keywords,
                changed_by=created_by,
                change_type='create',
                change_description='创建知识条目'
            )
            db.session.add(history)
            db.session.commit()
            bump_stats_cache_version(tenant_id=knowledge.tenant_id)

            return knowledge

        except Exception as e:
            db.session.rollback()
            raise Exception(f"创建知识失败: {str(e)}")

    def update_knowledge(self, knowledge_id: int, data: Dict[str, Any]) -> Optional[KnowledgeBase]:
        """
        更新知识条目，自动更新向量
        """
        try:
            knowledge = db.session.get(KnowledgeBase, knowledge_id)
            if not knowledge:
                return None

            # 获取当前最大版本号
            max_version = db.session.query(func.max(KnowledgeHistory.version))\
                .filter_by(knowledge_id=knowledge_id).scalar() or 0

            # 记录变更前的状态
            old_content = knowledge.content
            old_response = knowledge.response

            # 更新字段
            need_reembed = False
            if 'category' in data:
                knowledge.category = data['category']
            if 'title' in data:
                knowledge.title = data['title']
            if 'content' in data:
                knowledge.content = data['content']
                need_reembed = True
            if 'response' in data:
                knowledge.response = data['response']
                need_reembed = True
            if 'keywords' in data:
                knowledge.keywords = data['keywords']
            if 'is_active' in data:
                knowledge.is_active = data['is_active']

            # 如果需要，重新生成向量（支持 image_url 图文输入）
            if need_reembed and (knowledge.content or knowledge.response):
                embed_payload = {
                    'content': knowledge.content,
                    'response': knowledge.response,
                    'image_url': data.get('image_url')
                }
                embedding = self._generate_embedding(embed_payload)
                if embedding:
                    knowledge.embedding = embedding

            knowledge.updated_at = datetime.utcnow()
            db.session.flush()

            # 记录更新历史
            history = KnowledgeHistory(
                knowledge_id=knowledge.id,
                version=max_version + 1,
                content=knowledge.content,
                response=knowledge.response,
                category=knowledge.category,
                keywords=knowledge.keywords,
                changed_by=data.get('changed_by'),
                change_type='update',
                change_description='更新知识条目'
            )
            db.session.add(history)
            db.session.commit()
            bump_stats_cache_version(tenant_id=knowledge.tenant_id)

            return knowledge

        except Exception as e:
            db.session.rollback()
            raise Exception(f"更新知识失败: {str(e)}")

    def delete_knowledge(self, knowledge_id: int) -> bool:
        """
        删除知识条目
        """
        try:
            knowledge = db.session.get(KnowledgeBase, knowledge_id)
            if not knowledge:
                return False

            db.session.delete(knowledge)
            db.session.commit()
            bump_stats_cache_version(tenant_id=knowledge.tenant_id)
            return True

        except Exception as e:
            db.session.rollback()
            raise Exception(f"删除知识失败: {str(e)}")

    def search_knowledge(self, tenant_id: int, query: str, top_k: int = 5,
                        use_vector: bool = True, min_score: float = 0.5) -> List[Dict[str, Any]]:
        """
        搜索知识库 - 增强版：混合检索 + RRF融合

        Args:
            tenant_id: 租户ID
            query: 搜索查询
            top_k: 返回结果数量
            use_vector: 是否使用向量搜索（优先）
            min_score: 最低相似度阈值（0-1）

        Returns:
            搜索结果列表，包含 score 字段
        """
        try:
            results = []
            result_dict = {}

            # 1. 向量搜索
            if use_vector:
                try:
                    query_embedding = self.embedding_service.embed(query)
                    if query_embedding:
                        # 使用 pgvector 的余弦相似度搜索
                        vector_results = db.session.execute(
                            text("""
                                SELECT id, tenant_id, category, keywords, response, 
                                       title, content, use_count, is_active,
                                       1 - (embedding <=> CAST(:query_embedding AS vector)) as vector_score
                                FROM knowledge_base
                                WHERE tenant_id = :tenant_id
                                  AND is_active = true
                                  AND embedding IS NOT NULL
                                ORDER BY embedding <=> CAST(:query_embedding AS vector)
                                LIMIT :top_k
                            """),
                            {
                                "tenant_id": tenant_id,
                                "query_embedding": query_embedding,
                                "top_k": top_k * 2  # 多召回一些用于融合
                            }
                        ).fetchall()

                        for row in vector_results:
                            score = float(row.vector_score)
                            result_dict[row.id] = {
                                'id': row.id,
                                'tenant_id': row.tenant_id,
                                'category': row.category,
                                'keywords': row.keywords,
                                'response': row.response,
                                'title': row.title,
                                'content': row.content,
                                'use_count': row.use_count,
                                'is_active': row.is_active,
                                'vector_score': score,
                                'keyword_score': 0.0,
                                'source': 'vector'
                            }

                except Exception as e:
                    print(f"向量搜索失败: {e}")
                    use_vector = False

            # 2. 关键词搜索（增强：支持问句变体）
            query_variants = self._build_query_variants(query)
            keyword_filters = []
            for variant in query_variants:
                search_pattern = f"%{variant}%"
                keyword_filters.extend([
                    KnowledgeBase.title.ilike(search_pattern),
                    KnowledgeBase.content.ilike(search_pattern),
                    KnowledgeBase.response.ilike(search_pattern),
                    KnowledgeBase.keywords.ilike(search_pattern)
                ])

            keyword_results = KnowledgeBase.query.filter(
                KnowledgeBase.tenant_id == tenant_id,
                KnowledgeBase.is_active == True,
                or_(*keyword_filters)
            ).limit(top_k * 3).all()

            # 合并关键词结果
            for kb in keyword_results:
                keyword_score = self._calculate_keyword_score(query, kb)
                
                if kb.id in result_dict:
                    # 已存在向量结果，更新关键词分数
                    result_dict[kb.id]['keyword_score'] = keyword_score
                    result_dict[kb.id]['source'] = 'hybrid'
                else:
                    # 新的关键词结果
                    result_dict[kb.id] = {
                        **kb.to_dict(),
                        'vector_score': 0.0,
                        'keyword_score': keyword_score,
                        'source': 'keyword'
                    }

            # 3. 计算融合分数（RRF算法）
            results = []
            for item in result_dict.values():
                # 使用RRF融合
                fused_score = self._rrf_fusion(
                    item.get('vector_score', 0),
                    item.get('keyword_score', 0)
                )
                item['score'] = fused_score
                results.append(item)

            # 4. 排序并过滤
            results.sort(key=lambda x: x.get('score', 0), reverse=True)
            results = [r for r in results if r.get('score', 0) >= min_score]

            # 5. 更新使用统计（异步，这里只更新前3个）
            for result in results[:3]:
                self._increment_usage(result['id'])

            return results[:top_k]

        except Exception as e:
            print(f"搜索知识库失败: {e}")
            return []

    def _rrf_fusion(self, vector_score: float, keyword_score: float, k: int = 60) -> float:
        """
        RRF (Reciprocal Rank Fusion) 融合分数
        
        Args:
            vector_score: 向量相似度分数 (0-1)
            keyword_score: 关键词匹配分数 (0-1)
            k: RRF常数，通常取60
            
        Returns:
            融合后的分数 (0-1)
        """
        # 将分数转换为排名（分数越高排名越靠前）
        # 使用倒数排名融合
        vector_rank = 1.0 / (vector_score + 0.01) if vector_score > 0 else 1000
        keyword_rank = 1.0 / (keyword_score + 0.01) if keyword_score > 0 else 1000
        
        # RRF公式
        rrf_score = (1.0 / (k + vector_rank)) + (1.0 / (k + keyword_rank))
        
        # 归一化到0-1范围（理论最大值约为0.033）
        normalized = min(rrf_score * 30, 1.0)
        
        return normalized

    def _build_query_variants(self, query: str) -> List[str]:
        """构造适合中文客服问句的检索变体。"""
        normalized = (query or '').strip().lower()
        if not normalized:
            return []

        variants = [normalized]
        suffixes = [
            '怎么办', '该怎么办', '咋办', '怎么处理', '怎么解决',
            '怎么办啊', '怎么办呀', '怎么办呢', '怎么回事', '如何处理'
        ]

        for suffix in suffixes:
            if normalized.endswith(suffix):
                trimmed = normalized[:-len(suffix)].strip()
                if len(trimmed) >= 2:
                    variants.append(trimmed)

        synonym_pairs = {
            '提现': '提款',
            '提款': '提现',
            '未到账': '不到账',
            '不到账': '未到账',
        }
        expanded = list(variants)
        for variant in expanded:
            for source, target in synonym_pairs.items():
                if source in variant:
                    replaced = variant.replace(source, target)
                    if replaced != variant:
                        variants.append(replaced)

        ordered = []
        seen = set()
        for variant in variants:
            if variant and variant not in seen:
                seen.add(variant)
                ordered.append(variant)
        return ordered

    def _calculate_keyword_score(self, query: str, knowledge: KnowledgeBase) -> float:
        """
        增强的关键词匹配分数计算
        
        Args:
            query: 查询
            knowledge: 知识条目

        Returns:
            相似度分数 (0-1)
        """
        query_lower = query.lower()
        query_variants = self._build_query_variants(query)
        score = 0.0

        # 1. 内容精确匹配（权重最高）
        if knowledge.title:
            title_lower = knowledge.title.lower()
            for variant in query_variants:
                if title_lower == variant:
                    score += 0.9
                    break
                if variant in title_lower:
                    if title_lower.startswith(variant):
                        score += 0.7
                    else:
                        score += 0.5
                    break

        if knowledge.content:
            content_lower = knowledge.content.lower()
            for variant in query_variants:
                if content_lower == variant:
                    score += 0.8
                    break
                if variant in content_lower:
                    if content_lower.startswith(variant):
                        score += 0.6
                    else:
                        score += 0.4
                    break

        # 2. 答案匹配
        if knowledge.response:
            response_lower = knowledge.response.lower()
            for variant in query_variants:
                if variant in response_lower:
                    score += 0.3
                    break

        # 3. 关键词匹配（支持多个关键词）
        if knowledge.keywords:
            keywords = [kw.strip().lower() for kw in knowledge.keywords.split(',')]
            matched = sum(1 for kw in keywords if kw in query_lower)
            if keywords:
                keyword_score = (matched / len(keywords)) * 0.3
                score += keyword_score

        # 4. 词频加分（长查询中包含多个词）
        query_words = set(query_lower.split())
        if knowledge.content and len(query_words) > 1:
            content_words = set(knowledge.content.lower().split())
            overlap = len(query_words & content_words)
            if overlap > 0:
                score += min(overlap / len(query_words) * 0.2, 0.2)

        return min(score, 1.0)

    def _increment_usage(self, knowledge_id: int):
        """
        增加知识使用次数
        """
        try:
            knowledge = db.session.get(KnowledgeBase, knowledge_id)
            if knowledge:
                knowledge.use_count = (knowledge.use_count or 0) + 1
                knowledge.last_used = datetime.utcnow()
                db.session.commit()
        except Exception as e:
            print(f"更新使用统计失败: {e}")

    def find_exact(self, tenant_id: int, question: str) -> Optional[KnowledgeBase]:
        """
        精确匹配知识库

        Args:
            tenant_id: 租户ID
            question: 问题

        Returns:
            匹配的知识条目
        """
        return KnowledgeBase.query.filter_by(
            tenant_id=tenant_id,
            content=question,
            is_active=True
        ).first()

    def match_by_keywords(self, tenant_id: int, keywords: List[str], limit: int = 5) -> List[KnowledgeBase]:
        """
        根据关键词列表匹配

        Args:
            tenant_id: 租户ID
            keywords: 关键词列表
            limit: 返回数量

        Returns:
            匹配的知识条目列表
        """
        query = KnowledgeBase.query.filter_by(tenant_id=tenant_id, is_active=True)

        # 构建关键词匹配条件
        conditions = []
        for kw in keywords:
            if kw:
                conditions.append(
                    or_(
                        KnowledgeBase.keywords.ilike(f"%{kw}%"),
                        KnowledgeBase.content.ilike(f"%{kw}%"),
                        KnowledgeBase.response.ilike(f"%{kw}%")
                    )
                )

        if conditions:
            query = query.filter(or_(*conditions))

        return query.order_by(desc(KnowledgeBase.use_count)).limit(limit).all()

    def batch_create_knowledge(self, items: List[Dict], created_by: int) -> Dict:
        """
        批量创建知识条目
        """
        try:
            success_count = 0
            fail_count = 0
            skipped_count = 0
            fail_details = []
            skip_details = []
            seen_fingerprints = set()

            for index, item in enumerate(items):
                try:
                    # 验证必填字段
                    if not item.get('category'):
                        fail_count += 1
                        fail_details.append(f"第{index+1}行: 分类不能为空")
                        continue
                    if not item.get('content') and not item.get('response'):
                        fail_count += 1
                        fail_details.append(f"第{index+1}行: 问题或答案不能为空")
                        continue

                    fingerprint = self._build_import_fingerprint(item)
                    if fingerprint in seen_fingerprints:
                        skipped_count += 1
                        skip_details.append(f"第{index+1}行: 与本次导入中其他条目重复，已跳过")
                        continue

                    existing = KnowledgeBase.query.filter_by(
                        tenant_id=item.get('tenant_id'),
                        category=item.get('category'),
                        content=item.get('content'),
                        response=item.get('response', '')
                    ).first()
                    if existing:
                        skipped_count += 1
                        skip_details.append(f"第{index+1}行: 与现有知识重复，已跳过")
                        seen_fingerprints.add(fingerprint)
                        continue

                    # 生成向量（支持 image_url 图文输入）
                    embedding = self._generate_embedding(item)

                    # 创建知识条目
                    knowledge = KnowledgeBase(
                        tenant_id=item.get('tenant_id'),
                        category=item['category'],
                        title=item.get('title'),
                        content=item.get('content'),
                        response=item.get('response', ''),
                        keywords=item.get('keywords', ''),
                        embedding=embedding,
                        is_active=False,
                        created_by=created_by
                    )

                    db.session.add(knowledge)
                    db.session.flush()

                    # 记录创建历史
                    history = KnowledgeHistory(
                        knowledge_id=knowledge.id,
                        version=1,
                        content=knowledge.content,
                        response=knowledge.response,
                        category=knowledge.category,
                        keywords=knowledge.keywords,
                        changed_by=created_by,
                        change_type='import',
                        change_description='批量导入创建'
                    )
                    db.session.add(history)

                    success_count += 1
                    seen_fingerprints.add(fingerprint)

                except Exception as e:
                    fail_count += 1
                    fail_details.append(f"第{index+1}行: {str(e)}")
                    continue

            db.session.commit()
            if success_count > 0:
                tenant_ids = {
                    item.get('tenant_id')
                    for item in items
                    if item.get('tenant_id') is not None
                }
                if tenant_ids:
                    for tenant_id in tenant_ids:
                        bump_stats_cache_version(tenant_id=tenant_id)
                else:
                    bump_stats_cache_version()

            return {
                'success': success_count,
                'fail': fail_count,
                'skipped': skipped_count,
                'fail_details': fail_details[:20],
                'skip_details': skip_details[:20]
            }

        except Exception as e:
            db.session.rollback()
            raise Exception(f"批量创建失败: {str(e)}")

    def audit_knowledge(self, knowledge_id: int, approved: bool, auditor_id: int = None, comment: str = '') -> bool:
        """
        审核知识条目
        审核通过时设置 is_active = approved
        """
        try:
            knowledge = db.session.get(KnowledgeBase, knowledge_id)
            if not knowledge:
                print(f"审核失败: 知识不存在, knowledge_id={knowledge_id}")
                return False

            print(f"审核知识: id={knowledge_id}, approved={approved}, old_is_active={knowledge.is_active}")

            knowledge.is_active = approved
            knowledge.updated_at = datetime.utcnow()
            db.session.commit()
            bump_stats_cache_version(tenant_id=knowledge.tenant_id)

            print(f"审核成功: is_active 已更新为 {knowledge.is_active}")
            return True

        except Exception as e:
            db.session.rollback()
            print(f"审核失败: {str(e)}")
            return False

    def regenerate_embeddings(self, tenant_id: Optional[int] = None, batch_size: int = 100):
        """
        重新生成所有知识的向量（用于迁移或修复）

        Args:
            tenant_id: 租户ID（可选，不传则处理所有）
            batch_size: 批处理大小

        Returns:
            处理结果统计
        """
        try:
            query = KnowledgeBase.query.filter(
                KnowledgeBase.is_active == True
            )
            if tenant_id:
                query = query.filter_by(tenant_id=tenant_id)

            total = query.count()
            updated = 0
            failed = 0

            print(f"开始重新生成 {total} 条知识的向量...")

            for offset in range(0, total, batch_size):
                batch = query.offset(offset).limit(batch_size).all()
                for knowledge in batch:
                    try:
                        text_for_embedding = knowledge.content or knowledge.response
                        if text_for_embedding:
                            knowledge.embedding = self.embedding_service.embed(text_for_embedding)
                            updated += 1
                    except Exception as e:
                        print(f"知识 {knowledge.id} 向量生成失败: {e}")
                        failed += 1

                db.session.commit()
                print(f"进度: {min(offset + batch_size, total)}/{total}")

            return {
                'total': total,
                'updated': updated,
                'failed': failed
            }

        except Exception as e:
            db.session.rollback()
            raise Exception(f"批量生成向量失败: {str(e)}")

    def rebuild_all_vectors(self, tenant_id: Optional[int] = None, force: bool = False) -> int:
        """
        批量重建所有向量（用于数据迁移）
        
        Args:
            tenant_id: 租户ID（可选）
            force: 是否强制重建所有（包括已有向量的）
            
        Returns:
            更新的数量
        """
        query = KnowledgeBase.query.filter(KnowledgeBase.is_active == True)
        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        
        # 只处理没有向量或force=True的
        if not force:
            query = query.filter(KnowledgeBase.embedding.is_(None))
        
        total = query.count()
        updated = 0
        
        print(f"开始重建 {total} 条知识的向量...")
        
        for knowledge in query.yield_per(100):
            try:
                text = knowledge.content or knowledge.response
                if text:
                    embedding = self.embedding_service.embed(text)
                    if embedding:
                        knowledge.embedding = embedding
                        updated += 1
                        
                        if updated % 100 == 0:
                            db.session.commit()
                            print(f"已处理 {updated}/{total}")
            except Exception as e:
                print(f"知识 {knowledge.id} 向量生成失败: {e}")
        
        db.session.commit()
        print(f"完成！更新了 {updated} 条知识")
        return updated

    def get_similar_knowledge(self, knowledge_id: int, top_k: int = 5) -> List[Dict]:
        """
        获取相似知识（基于向量相似度）
        
        Args:
            knowledge_id: 知识ID
            top_k: 返回数量
            
        Returns:
            相似知识列表
        """
        try:
            knowledge = db.session.get(KnowledgeBase, knowledge_id)
            if not knowledge or not knowledge.embedding:
                return []
            
            # 搜索相似的向量
            results = db.session.execute(
                text("""
                    SELECT id, category, content, response, keywords,
                           1 - (embedding <=> CAST(:query_embedding AS vector)) as similarity
                    FROM knowledge_base
                    WHERE tenant_id = :tenant_id
                      AND id != :knowledge_id
                      AND embedding IS NOT NULL
                    ORDER BY embedding <=> CAST(:query_embedding AS vector)
                    LIMIT :top_k
                """),
                {
                    "tenant_id": knowledge.tenant_id,
                    "knowledge_id": knowledge_id,
                    "query_embedding": knowledge.embedding,
                    "top_k": top_k
                }
            ).fetchall()
            
            return [
                {
                    'id': r.id,
                    'category': r.category,
                    'content': r.content,
                    'response': r.response,
                    'keywords': r.keywords,
                    'similarity': float(r.similarity)
                }
                for r in results
            ]
            
        except Exception as e:
            print(f"获取相似知识失败: {e}")
            return []