"""
用户认证服务
处理用户认证相关的业务逻辑
"""
from datetime import datetime, timedelta
from extensions import db
from models import User


class UserAuthService:
    """用户认证服务"""
    
    def get_or_create_user(self, tenant_id, openid, user_info=None):
        """
        获取或创建用户
        """
        user_id = f"{openid}@{tenant_id}"
        
        user = User.query.filter_by(
            tenant_id=tenant_id,
            user_id=user_id
        ).first()
        
        if not user:
            # 创建新用户
            nickname = user_info.get('nickname') if user_info else openid
            avatar = user_info.get('avatar') if user_info else None
            
            user = User(
                tenant_id=tenant_id,
                user_id=user_id,
                original_user_id=openid,
                nickname=nickname,
                avatar=avatar,
                extra_info=user_info or {},
                first_seen=datetime.utcnow(),
                last_seen=datetime.utcnow()
            )
            db.session.add(user)
            db.session.flush()
            
            # 为新用户生成API Key
            user.generate_api_key()
        
        # 更新最后访问时间
        user.last_seen = datetime.utcnow()
        user.is_online = True
        
        return user
    
    def verify_api_key(self, tenant_id, api_key):
        """
        验证API Key
        """
        user = User.query.filter_by(
            tenant_id=tenant_id,
            api_key=api_key
        ).first()
        
        if not user:
            return None, "Invalid API key"
        
        if not user.verify_api_key(api_key):
            if user.can_extend_api_key():
                user.extend_api_key()
                db.session.commit()
                return user, None
            return None, "API key expired"
        
        return user, None
    
    def verify_token(self, token):
        """
        验证对话Token
        """
        from models import UserToken
        
        user_token = UserToken.query.filter_by(token=token).first()
        
        if not user_token:
            return None, None, "Invalid token"
        
        if not user_token.is_valid():
            return None, None, "Token expired"
        
        user = user_token.user
        
        if user.status != 'active':
            return None, None, "User blocked"
        
        return user, user_token, None
    
    def create_conversation_token(self, user_id, conversation_id, hours=1):
        """
        创建对话Token
        """
        from models import UserToken
        
        # 使旧的token失效
        UserToken.query.filter_by(
            user_id=user_id,
            conversation_id=conversation_id
        ).update({"expires_at": datetime.utcnow()})
        
        # 创建新token
        token = UserToken(
            user_id=user_id,
            conversation_id=conversation_id
        )
        token.expires_at = datetime.utcnow() + timedelta(hours=hours)
        db.session.add(token)
        db.session.flush()
        
        return token
    
    def cleanup_expired_tokens(self, hours=24):
        """
        清理过期的token（定时任务使用）
        删除超过指定小时数的过期token
        """
        from models import UserToken
        
        cutoff = datetime.utcnow() - timedelta(hours=hours)
        
        deleted = UserToken.query.filter(
            UserToken.expires_at < cutoff
        ).delete()
        
        db.session.commit()
        return deleted