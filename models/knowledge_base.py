from datetime import datetime
from extensions import db
from pgvector.sqlalchemy import Vector


class KnowledgeBase(db.Model):
    """
    知识库表
    存储知识片段的文本内容和向量表示
    """

    __tablename__ = "knowledge_base"

    id = db.Column(db.Integer, primary_key=True)

    tenant_id = db.Column(
        db.Integer,
        nullable=False,
        index=True
    )

    # 知识分类
    category = db.Column(db.String(50), nullable=False, index=True)  # 充值、提现、活动、游戏规则、信息绑定、账号安全等

    # 问题关键词（用于匹配）
    keywords = db.Column(db.Text)  # 逗号分隔的关键词

    # 回复话术
    response = db.Column(db.Text, nullable=False)

    # 标题（兼容原有字段）
    title = db.Column(db.Text)

    # 内容（兼容原有字段）
    content = db.Column(db.Text)

    # 向量 embedding（1536维）- 使用 pgvector 的 Vector 类型
    embedding = db.Column(Vector(1536))

    # 创建信息
    created_by = db.Column(db.Integer, db.ForeignKey('admins.id'))
    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )
    updated_at = db.Column(db.DateTime, onupdate=db.func.now)

    # 使用统计
    use_count = db.Column(db.Integer, default=0)  # 被使用次数
    last_used = db.Column(db.DateTime)  # 最后使用时间

    # 状态
    is_active = db.Column(db.Boolean, default=True)  # 是否启用

    # ========== 新增：历史记录关系（使用字符串引用） ==========
    histories = db.relationship(
        'KnowledgeHistory',  # 使用字符串引用
        back_populates='knowledge',
        lazy='dynamic',
        cascade='all, delete-orphan'
    )
    # ======================================

    __table_args__ = (
        db.Index('idx_knowledge_tenant_category', 'tenant_id', 'category'),
        db.Index('idx_knowledge_tenant_active', 'tenant_id', 'is_active'),
    )

    def to_dict(self):
        """转换为字典"""
        return {
            'id': self.id,
            'tenant_id': self.tenant_id,
            'category': self.category,
            'keywords': self.keywords,
            'response': self.response,
            'title': self.title,
            'content': self.content,
            'created_by': self.created_by,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'use_count': self.use_count,
            'last_used': self.last_used.isoformat() if self.last_used else None,
            'is_active': self.is_active
        }

    def get_latest_version(self):
        """获取当前知识的最新版本号"""
        if self.histories.count() > 0:
            return self.histories.order_by(db.desc('version')).first().version
        return 0

    def __repr__(self):
        return f"<KnowledgeBase {self.id}: {self.category}>"