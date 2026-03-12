# /Users/parker/ai_chat_customer_service/models/knowledge_history.py
"""
知识历史版本模型
记录知识库的修改历史
"""
from datetime import datetime
from extensions import db

class KnowledgeHistory(db.Model):
    """知识历史版本表"""
    __tablename__ = 'knowledge_history'

    id = db.Column(db.Integer, primary_key=True)
    knowledge_id = db.Column(db.Integer, db.ForeignKey('knowledge_base.id'), nullable=False, index=True)
    version = db.Column(db.Integer, nullable=False, default=1)
    
    # 历史内容
    content = db.Column(db.Text, nullable=True)  # 问题内容
    response = db.Column(db.Text, nullable=False)  # 答案内容
    category = db.Column(db.String(50), nullable=True)  # 分类
    keywords = db.Column(db.Text, nullable=True)  # 关键词
    
    # 变更信息
    changed_by = db.Column(db.Integer, db.ForeignKey('admins.id'))
    change_type = db.Column(db.String(20), nullable=False)  # create, update, delete
    change_description = db.Column(db.String(200))
    
    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # 关系 - 使用字符串引用
    knowledge = db.relationship(
        'KnowledgeBase',
        back_populates='histories'  # 与 KnowledgeBase 中的关系对应
    )
    changer = db.relationship('Admin', foreign_keys=[changed_by])

    __table_args__ = (
        db.Index('idx_knowledge_history_knowledge', 'knowledge_id', 'version'),
        db.Index('idx_knowledge_history_created', 'created_at'),
    )

    def to_dict(self):
        """转换为字典"""
        return {
            'id': self.id,
            'knowledge_id': self.knowledge_id,
            'version': self.version,
            'content': self.content,
            'response': self.response,
            'category': self.category,
            'keywords': self.keywords,
            'changed_by': self.changed_by,
            'changed_by_name': self.changer.username if self.changer else 'system',
            'change_type': self.change_type,
            'change_description': self.change_description,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

    def __repr__(self):
        return f'<KnowledgeHistory {self.knowledge_id}-v{self.version}>'