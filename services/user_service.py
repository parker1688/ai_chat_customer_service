"""
用户服务层
处理用户相关的业务逻辑，支持用户画像和扩展功能
"""
from datetime import datetime, timedelta
from sqlalchemy import or_, and_, func
from extensions import db
from core.cache import bump_stats_cache_version
# 移除顶层的 User 导入，改为在方法内部导入
from models.conversation import Conversation
from models.message import Message


class UserService:
    """用户服务类"""

    def __init__(self):
        pass

    # =====================================
    # 用户管理
    # =====================================

    def get_users(self, tenant_id=None, search=None, status=None, level=None,
                  tags=None, page=1, per_page=20, sort_by='last_seen', sort_order='desc'):
        """
        获取用户列表，支持多条件筛选
        """
        # 在方法内部导入，避免循环导入
        from models.user import User
        
        query = User.query

        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)

        if status:
            query = query.filter_by(status=status)

        if level:
            query = query.filter_by(user_level=level)

        if search:
            query = query.filter(
                or_(
                    User.user_id.ilike(f"%{search}%"),
                    User.original_user_id.ilike(f"%{search}%"),
                    User.nickname.ilike(f"%{search}%"),
                    User.email.ilike(f"%{search}%"),
                    User.phone.ilike(f"%{search}%"),
                    User.game_id.ilike(f"%{search}%")
                )
            )

        if tags:
            # 标签筛选（JSON字段查询）
            for tag in tags.split(','):
                query = query.filter(User.tags.contains([tag.strip()]))

        # 排序
        if sort_by == 'last_seen':
            order_column = User.last_seen
        elif sort_by == 'first_seen':
            order_column = User.first_seen
        elif sort_by == 'total_messages':
            order_column = User.total_messages
        elif sort_by == 'total_recharge':
            order_column = User.total_recharge
        else:
            order_column = User.last_seen

        if sort_order == 'desc':
            query = query.order_by(order_column.desc())
        else:
            query = query.order_by(order_column.asc())

        pagination = query.paginate(page=page, per_page=per_page, error_out=False)

        return {
            'items': [user.to_dict() for user in pagination.items],
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        }

    def get_user(self, user_id):
        """获取单个用户详情"""
        from models.user import User
        return db.session.get(User, user_id)

    def get_user_by_identifier(self, tenant_id, identifier):
        """
        根据标识获取用户（可以是user_id、original_user_id、email等）
        """
        from models.user import User
        user = User.query.filter(
            User.tenant_id == tenant_id,
            or_(
                User.user_id == identifier,
                User.original_user_id == identifier,
                User.email == identifier,
                User.phone == identifier
            )
        ).first()
        return user

    def update_user(self, user_id, data):
        """
        更新用户信息
        """
        from models.user import User
        user = self.get_user(user_id)
        if not user:
            return None

        # 可更新字段
        updatable_fields = [
            'nickname', 'avatar', 'email', 'phone', 'user_level', 'status',
            'game_id', 'game_level', 'game_server'
        ]

        for field in updatable_fields:
            if field in data:
                setattr(user, field, data[field])

        # 更新extra_info（JSON字段合并）
        if 'extra_info' in data and isinstance(data['extra_info'], dict):
            if not user.extra_info:
                user.extra_info = {}
            user.extra_info.update(data['extra_info'])

        user.last_seen = datetime.utcnow()
        db.session.commit()
        bump_stats_cache_version(tenant_id=user.tenant_id)
        return user

    def delete_user(self, user_id, hard_delete=False):
        """
        删除用户
        hard_delete=True: 物理删除
        hard_delete=False: 逻辑删除（标记为deleted）
        """
        from models.user import User
        user = self.get_user(user_id)
        if not user:
            return False

        if hard_delete:
            db.session.delete(user)
        else:
            user.status = 'deleted'
            user.is_online = False

        db.session.commit()
        bump_stats_cache_version(tenant_id=user.tenant_id)
        return True

    # =====================================
    # 用户标签管理
    # =====================================

    def add_tag(self, user_id, tag):
        """添加用户标签"""
        from models.user import User
        user = self.get_user(user_id)
        if not user:
            return False

        user.add_tag(tag)
        return True

    def remove_tag(self, user_id, tag):
        """移除用户标签"""
        from models.user import User
        user = self.get_user(user_id)
        if not user:
            return False

        user.remove_tag(tag)
        return True

    def get_tags_stats(self, tenant_id):
        """获取租户下所有标签的统计"""
        from models.user import User
        users = User.query.filter_by(tenant_id=tenant_id).all()
        tag_stats = {}

        for user in users:
            if user.tags:
                for tag in user.tags:
                    tag_stats[tag] = tag_stats.get(tag, 0) + 1

        return [{'tag': k, 'count': v} for k, v in tag_stats.items()]

    # =====================================
    # 用户画像和统计
    # =====================================

    def get_user_profile(self, user_id):
        """获取用户完整画像"""
        from models.user import User
        user = self.get_user(user_id)
        if not user:
            return None

        # 获取用户的会话历史
        conversations = Conversation.query.filter_by(
            tenant_id=user.tenant_id,
            user_id=user.user_id
        ).order_by(Conversation.created_at.desc()).limit(10).all()

        # 获取用户最近的消息
        recent_messages = Message.query.join(Conversation).filter(
            Conversation.user_id == user.user_id
        ).order_by(Message.created_at.desc()).limit(20).all()

        # 分析用户意图
        intent_stats = db.session.query(
            Conversation.intent_type,
            func.count(Conversation.id).label('count')
        ).filter(
            Conversation.tenant_id == user.tenant_id,
            Conversation.user_id == user.user_id,
            Conversation.intent_type.isnot(None)
        ).group_by(Conversation.intent_type).all()

        # 分析活跃时间
        active_hours = db.session.query(
            func.extract('hour', Conversation.created_at).label('hour'),
            func.count(Conversation.id).label('count')
        ).filter(
            Conversation.tenant_id == user.tenant_id,
            Conversation.user_id == user.user_id
        ).group_by('hour').order_by('hour').all()

        profile = user.to_profile_dict()
        profile.update({
            'recent_conversations': [c.to_dict() for c in conversations],
            'recent_messages_count': len(recent_messages),
            'intent_distribution': [{'intent': i[0], 'count': i[1]} for i in intent_stats],
            'active_hours': [{'hour': int(h[0]), 'count': h[1]} for h in active_hours],
            'avg_session_length': self._calculate_avg_session_length(user)
        })

        return profile

    def _calculate_avg_session_length(self, user):
        """计算平均会话长度"""
        result = db.session.query(
            func.avg(Conversation.message_count)
        ).filter(
            Conversation.tenant_id == user.tenant_id,
            Conversation.user_id == user.user_id
        ).scalar()
        return float(result) if result else 0

    def get_user_stats(self, tenant_id, days=30):
        """获取用户统计信息"""
        from models.user import User
        since_date = datetime.utcnow() - timedelta(days=days)

        # 新增用户
        new_users = User.query.filter(
            User.tenant_id == tenant_id,
            User.first_seen >= since_date
        ).count()

        # 活跃用户
        active_users = User.query.filter(
            User.tenant_id == tenant_id,
            User.last_seen >= since_date
        ).count()

        # 在线用户
        online_users = User.query.filter(
            User.tenant_id == tenant_id,
            User.is_online == True
        ).count()

        # 用户等级分布
        level_stats = db.session.query(
            User.user_level,
            func.count(User.id).label('count')
        ).filter_by(tenant_id=tenant_id).group_by(User.user_level).all()

        # 按天统计新增用户
        daily_new = db.session.query(
            func.date(User.first_seen).label('date'),
            func.count(User.id).label('count')
        ).filter(
            User.tenant_id == tenant_id,
            User.first_seen >= since_date
        ).group_by('date').order_by('date').all()

        return {
            'new_users': new_users,
            'active_users': active_users,
            'online_users': online_users,
            'total_users': User.query.filter_by(tenant_id=tenant_id).count(),
            'level_distribution': [{'level': l[0], 'count': l[1]} for l in level_stats],
            'daily_new_users': [{'date': str(d[0]), 'count': d[1]} for d in daily_new]
        }

    # =====================================
    # 用户行为分析（用于AI推荐）
    # =====================================

    def analyze_user_behavior(self, user_id):
        """分析用户行为，用于AI推荐"""
        from models.user import User
        user = self.get_user(user_id)
        if not user:
            return None

        # 获取用户最近30天的消息
        since_date = datetime.utcnow() - timedelta(days=30)
        messages = Message.query.join(Conversation).filter(
            Conversation.user_id == user.user_id,
            Message.created_at >= since_date
        ).all()

        # 分析消息时间分布
        hour_distribution = [0] * 24
        for msg in messages:
            hour_distribution[msg.created_at.hour] += 1

        # 分析常用关键词（简单实现）
        all_content = ' '.join([m.content for m in messages if m.content])
        words = all_content.split()
        word_freq = {}
        for word in words[:100]:  # 限制长度
            if len(word) > 1:
                word_freq[word] = word_freq.get(word, 0) + 1

        top_words = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)[:20]

        # 意图偏好
        intent_pref = db.session.query(
            Conversation.intent_type,
            func.count(Conversation.id).label('count')
        ).filter(
            Conversation.user_id == user.user_id,
            Conversation.created_at >= since_date
        ).group_by(Conversation.intent_type).order_by(func.count(Conversation.id).desc()).limit(5).all()

        return {
            'user_id': user.user_id,
            'active_hours': [{'hour': i, 'count': hour_distribution[i]} for i in range(24)],
            'top_keywords': [{'word': w[0], 'count': w[1]} for w in top_words],
            'preferred_intents': [{'intent': i[0], 'count': i[1]} for i in intent_pref],
            'activity_level': len(messages) / 30,  # 日均消息数
            'peak_hour': hour_distribution.index(max(hour_distribution)) if messages else 0
        }

    # =====================================
    # 同步租户用户数据
    # =====================================

    def sync_tenant_users(self, tenant_id, user_data_list):
        """
        同步租户的用户数据（从租户系统拉取）
        user_data_list: 用户数据列表，每个元素包含用户信息
        """
        from models.user import User
        results = {'created': 0, 'updated': 0, 'failed': 0}

        for user_data in user_data_list:
            try:
                original_user_id = user_data.get('original_user_id') or user_data.get('user_id')
                if not original_user_id:
                    results['failed'] += 1
                    continue

                user_id = f"{original_user_id}@{tenant_id}"
                user = User.query.filter_by(
                    tenant_id=tenant_id,
                    user_id=user_id
                ).first()

                if user:
                    # 更新现有用户
                    self._update_user_from_sync(user, user_data)
                    results['updated'] += 1
                else:
                    # 创建新用户
                    user = self._create_user_from_sync(tenant_id, original_user_id, user_data)
                    results['created'] += 1

            except Exception as e:
                results['failed'] += 1
                print(f"同步用户失败: {e}")

        db.session.commit()
        return results

    def _create_user_from_sync(self, tenant_id, original_user_id, data):
        """从同步数据创建用户"""
        from models.user import User
        def _parse_dt(value):
            if not value:
                return None
            if isinstance(value, datetime):
                return value
            try:
                return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except Exception:
                return None

        user = User(
            tenant_id=tenant_id,
            user_id=f"{original_user_id}@{tenant_id}",
            original_user_id=original_user_id,
            nickname=data.get('nickname'),
            avatar=data.get('avatar'),
            email=data.get('email'),
            phone=data.get('phone'),
            game_id=data.get('game_id'),
            game_level=data.get('game_level'),
            game_server=data.get('game_server'),
            total_recharge=data.get('total_recharge') or 0,
            total_withdraw=data.get('total_withdraw') or 0,
            last_recharge_time=_parse_dt(data.get('last_recharge_time')),
            last_withdraw_time=_parse_dt(data.get('last_withdraw_time')),
            extra_info={k: v for k, v in data.items() if k not in [
                'nickname', 'avatar', 'email', 'phone', 'game_id', 'game_level', 'game_server',
                'total_recharge', 'total_withdraw', 'last_recharge_time', 'last_withdraw_time'
            ]}
        )
        db.session.add(user)
        return user

    def _update_user_from_sync(self, user, data):
        """从同步数据更新用户"""
        def _parse_dt(value):
            if not value:
                return None
            if isinstance(value, datetime):
                return value
            try:
                return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except Exception:
                return None

        updatable = ['nickname', 'avatar', 'email', 'phone', 'game_id', 'game_level', 'game_server']
        for field in updatable:
            if field in data:
                setattr(user, field, data[field])

        if 'total_recharge' in data:
            user.total_recharge = data.get('total_recharge') or 0
        if 'total_withdraw' in data:
            user.total_withdraw = data.get('total_withdraw') or 0
        if 'last_recharge_time' in data:
            user.last_recharge_time = _parse_dt(data.get('last_recharge_time'))
        if 'last_withdraw_time' in data:
            user.last_withdraw_time = _parse_dt(data.get('last_withdraw_time'))

        # 更新extra_info
        excluded = set(updatable + ['total_recharge', 'total_withdraw', 'last_recharge_time', 'last_withdraw_time'])
        extra_data = {k: v for k, v in data.items() if k not in excluded}
        if extra_data:
            if not user.extra_info:
                user.extra_info = {}
            user.extra_info.update(extra_data)

        user.last_seen = datetime.utcnow()