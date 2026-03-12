# /Users/parker/ai_chat_customer_service/services/knowledge_service.py
"""
知识库服务层
"""
from datetime import datetime
from typing import List, Dict, Any, Optional
from sqlalchemy import or_, func, desc

from extensions import db
from models.knowledge_base import KnowledgeBase
from models.knowledge_history import KnowledgeHistory
from models.admin import Admin


class KnowledgeService:
    """知识库服务类"""

    def __init__(self):
        pass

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
                # 获取创建人名称
                if knowledge.created_by:
                    admin = Admin.query.get(knowledge.created_by)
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
        创建知识条目
        """
        try:
            knowledge = KnowledgeBase(
                tenant_id=data.get('tenant_id'),
                category=data.get('category'),
                content=data.get('content'),
                response=data.get('response'),
                keywords=data.get('keywords', ''),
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

            return knowledge

        except Exception as e:
            db.session.rollback()
            raise Exception(f"创建知识失败: {str(e)}")

    def update_knowledge(self, knowledge_id: int, data: Dict[str, Any]) -> Optional[KnowledgeBase]:
        """
        更新知识条目
        """
        try:
            knowledge = KnowledgeBase.query.get(knowledge_id)
            if not knowledge:
                return None

            # 获取当前最大版本号
            max_version = db.session.query(func.max(KnowledgeHistory.version))\
                .filter_by(knowledge_id=knowledge_id).scalar() or 0

            # 记录变更前的状态
            old_content = knowledge.content
            old_response = knowledge.response

            # 更新字段
            if 'category' in data:
                knowledge.category = data['category']
            if 'content' in data:
                knowledge.content = data['content']
            if 'response' in data:
                knowledge.response = data['response']
            if 'keywords' in data:
                knowledge.keywords = data['keywords']
            if 'is_active' in data:
                knowledge.is_active = data['is_active']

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

            return knowledge

        except Exception as e:
            db.session.rollback()
            raise Exception(f"更新知识失败: {str(e)}")

    def delete_knowledge(self, knowledge_id: int) -> bool:
        """
        删除知识条目
        """
        try:
            knowledge = KnowledgeBase.query.get(knowledge_id)
            if not knowledge:
                return False

            # 历史记录会通过外键级联删除
            db.session.delete(knowledge)
            db.session.commit()
            return True

        except Exception as e:
            db.session.rollback()
            raise Exception(f"删除知识失败: {str(e)}")

    def batch_create_knowledge(self, items: List[Dict], created_by: int) -> Dict:
        """
        批量创建知识条目
        items: 知识条目列表
        created_by: 创建人ID
        返回: 导入结果统计
        """
        try:
            success_count = 0
            fail_count = 0
            fail_details = []

            for index, item in enumerate(items):
                try:
                    # 验证必填字段
                    if not item.get('category'):
                        fail_count += 1
                        fail_details.append(f"第{index+1}行: 分类不能为空")
                        continue
                    if not item.get('content'):
                        fail_count += 1
                        fail_details.append(f"第{index+1}行: 问题不能为空")
                        continue
                    if not item.get('response'):
                        fail_count += 1
                        fail_details.append(f"第{index+1}行: 答案不能为空")
                        continue
                    
                    # 创建知识条目（默认禁用，等待审核）
                    knowledge = KnowledgeBase(
                        tenant_id=item.get('tenant_id'),
                        category=item['category'],
                        content=item['content'],
                        response=item['response'],
                        keywords=item.get('keywords', ''),
                        is_active=False,  # 默认禁用
                        created_by=created_by
                    )
                    
                    db.session.add(knowledge)
                    db.session.flush()  # 获取 ID
                    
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
                    
                except Exception as e:
                    fail_count += 1
                    fail_details.append(f"第{index+1}行: {str(e)}")
                    continue
            
            db.session.commit()
            
            return {
                'success': success_count,
                'fail': fail_count,
                'fail_details': fail_details[:20]  # 只返回前20条错误
            }
            
        except Exception as e:
            db.session.rollback()
            raise Exception(f"批量创建失败: {str(e)}")

    def audit_knowledge(self, knowledge_id: int, approved: bool, auditor_id: int, comment: str = '') -> bool:
        """
        审核知识条目
        approved: True=通过, False=拒绝
        """
        try:
            knowledge = KnowledgeBase.query.get(knowledge_id)
            if not knowledge:
                return False

            # 审核通过时自动启用，拒绝时保持禁用
            knowledge.is_active = approved
            # 可以添加审核记录字段（如果需要扩展表结构）
            
            db.session.commit()
            return True

        except Exception as e:
            db.session.rollback()
            raise Exception(f"审核失败: {str(e)}")