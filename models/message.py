from datetime import datetime
from extensions import db

class Message(db.Model):
    """消息表"""
    __tablename__ = 'messages'

    id = db.Column(db.Integer, primary_key=True)
    
    # 关联会话
    conversation_id = db.Column(db.Integer, db.ForeignKey('conversations.id'), nullable=False, index=True)
    
    # 消息方向: user, agent, system
    direction = db.Column(db.String(20), nullable=False)
    
    # 发送者信息
    sender_id = db.Column(db.String(100))  # 用户ID或客服ID
    sender_name = db.Column(db.String(100))
    sender_avatar = db.Column(db.Text)
    
    # 消息内容
    content = db.Column(db.Text, nullable=False)
    content_type = db.Column(db.String(20), default='text')  # text, image, file
    
    # 附件
    attachments = db.Column(db.JSON)  # 文件、图片等
    
    # 状态
    status = db.Column(db.String(20), default='sent')  # sent, delivered, read
    
    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'conversation_id': self.conversation_id,
            'direction': self.direction,
            'sender_id': self.sender_id,
            'sender_name': self.sender_name,
            'sender_avatar': self.sender_avatar,
            'content': self.content,
            'content_type': self.content_type,
            'attachments': self.attachments,
            'status': self.status,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }


class QuickReply(db.Model):
    """常用语表"""
    __tablename__ = 'quick_replies'

    id = db.Column(db.Integer, primary_key=True)
    
    # 归属
    tenant_id = db.Column(db.Integer, db.ForeignKey('tenants.id'), nullable=False, index=True)
    agent_id = db.Column(db.Integer, db.ForeignKey('agents.id'))  # 如果为NULL，则对所有客服可用
    
    # 内容
    title = db.Column(db.String(100), nullable=False)  # 标题
    content = db.Column(db.Text, nullable=False)  # 内容
    shortcut = db.Column(db.String(50))  # 快捷指令（如 /greet）
    
    # 分类
    category = db.Column(db.String(50), default='common')  # common, greeting, closing, etc.
    
    # 排序
    sort_order = db.Column(db.Integer, default=0)
    
    # 使用统计
    use_count = db.Column(db.Integer, default=0)
    
    # 状态
    is_active = db.Column(db.Boolean, default=True)
    
    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'tenant_id': self.tenant_id,
            'agent_id': self.agent_id,
            'title': self.title,
            'content': self.content,
            'shortcut': self.shortcut,
            'category': self.category,
            'sort_order': self.sort_order,
            'use_count': self.use_count,
            'is_active': self.is_active
        }


class WelcomeMessage(db.Model):
    """欢迎语表"""
    __tablename__ = 'welcome_messages'

    id = db.Column(db.Integer, primary_key=True)
    
    # 归属
    tenant_id = db.Column(db.Integer, db.ForeignKey('tenants.id'), nullable=False, index=True)
    agent_id = db.Column(db.Integer, db.ForeignKey('agents.id'))  # 如果为NULL，则对所有客服可用
    
    # 内容
    content = db.Column(db.Text, nullable=False)

    # 消息类型：text / image / url
    message_type = db.Column(db.String(20), default='text')

    # 触发条件
    trigger_type = db.Column(db.String(20), default='first_visit')  # first_visit, always, custom
    trigger_value = db.Column(db.String(200))  # 自定义触发条件
    
    # 排序
    sort_order = db.Column(db.Integer, default=0)
    
    # 状态
    is_active = db.Column(db.Boolean, default=True)
    
    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'tenant_id': self.tenant_id,
            'agent_id': self.agent_id,
            'content': self.content,
            'message_type': self.message_type,
            'trigger_type': self.trigger_type,
            'trigger_value': self.trigger_value,
            'sort_order': self.sort_order,
            'is_active': self.is_active
        }