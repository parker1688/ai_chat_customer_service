"""
租户服务层
处理租户相关的业务逻辑
"""
import uuid
import secrets
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash

from sqlalchemy import or_
from utils.logger import logger

from extensions import db, redis_client
from models import Tenant, OperationLog, Role
from core.cache import CacheManager


class TenantService:

    def __init__(self):
        self.cache = CacheManager()

    # =========================
    # 凭证验证
    # =========================

    def verify_credentials(self, app_id: str, app_secret: str):
        tenant = Tenant.query.filter_by(app_id=app_id).first()

        if not tenant:
            return None

        if tenant.app_secret != app_secret:
            return None

        if tenant.status != 1:
            return None

        return tenant

    # =========================
    # API密钥验证（带IP白名单）
    # =========================
    
    def verify_api_key(self, merchant_no: str, api_key: str, client_ip: str = None):
        """
        验证商户号和API密钥，并检查IP白名单
        """
        tenant = Tenant.query.filter_by(merchant_no=merchant_no).first()
        
        if not tenant:
            return None
            
        if tenant.api_key != api_key:
            return None
            
        if tenant.status != 1:
            return None
            
        # 检查IP白名单
        if tenant.api_ip_whitelist and client_ip:
            whitelist = [ip.strip() for ip in tenant.api_ip_whitelist.split(',') if ip.strip()]
            if whitelist and client_ip not in whitelist:
                raise ValueError(f"IP {client_ip} 不在白名单中")
            
        return tenant

    # Lua 脚本：原子地执行 check + incr，避免 check 与 consume 之间的竞态
    # 参数: KEYS[1]=quota_key, ARGV[1]=cost, ARGV[2]=daily_quota, ARGV[3]=ttl(s)
    # 返回: 1 = 成功消耗；0 = 超限
    _QUOTA_LUA = """
local current = tonumber(redis.call('GET', KEYS[1]) or 0)
local cost    = tonumber(ARGV[1])
local limit   = tonumber(ARGV[2])
local ttl     = tonumber(ARGV[3])
if current + cost > limit then
    return 0
end
local new_val = redis.call('INCRBY', KEYS[1], cost)
if new_val == cost then
    redis.call('EXPIRE', KEYS[1], ttl)
end
return 1
"""

    # =========================
    # 配额检查（原子版）
    # =========================

    def check_quota(self, tenant_id: int, cost: int = 1):
        """
        检查租户配额（仅查询，不消耗）

        Returns:
            bool: 是否有足够配额
        """
        try:
            tenant = self.get_tenant(tenant_id)
            if not tenant:
                return True  # 租户不存在时允许通过

            if redis_client is None:
                logger.warning("Redis client is None, skipping quota check")
                return True

            key = f"tenant:quota:{tenant_id}:{datetime.utcnow().date()}"
            used = redis_client.get(key)
            used = int(used) if used else 0

            return used + cost <= tenant.daily_quota

        except Exception as e:
            logger.error(f"配额检查失败: {e}")
            return True  # 出错时允许通过

    # =========================
    # 消耗配额（原子版）
    # =========================

    def consume_quota(self, tenant_id: int, tokens: int, cost: int):
        """
        消耗配额（原子 check + incr，消除竞态）

        Returns:
            bool: True=消耗成功；False=超限被拒
        """
        try:
            if redis_client is None:
                logger.warning("Redis client is None, skipping quota consumption")
                return True

            tenant = self.get_tenant(tenant_id)
            if not tenant:
                return True

            key = f"tenant:quota:{tenant_id}:{datetime.utcnow().date()}"
            result = redis_client.eval(
                self._QUOTA_LUA, 1, key,
                int(cost), int(tenant.daily_quota), 86400
            )
            if result == 0:
                logger.warning(f"租户 {tenant_id} 配额超限，本次消耗 {cost} 被拒")
                return False

            if tenant.billing_type == "postpaid":
                tenant.balance -= cost
                db.session.commit()

            return True

        except Exception as e:
            logger.error(f"消耗配额失败: {e}")
            return True

    # =========================
    # 获取租户
    # =========================

    def get_tenant(self, tenant_id: int):
        return db.session.get(Tenant, tenant_id)

    # =========================
    # 根据用户名获取租户
    # =========================
    
    def get_by_username(self, username: str):
        return Tenant.query.filter_by(username=username).first()
    
    # =========================
    # 根据商户号获取租户
    # =========================
    
    def get_by_merchant_no(self, merchant_no: str):
        return Tenant.query.filter_by(merchant_no=merchant_no).first()

    # =========================
    # 创建租户
    # =========================

    def create(self, data: dict, created_by: int):
        # 处理日期字段
        start_date = data.get("start_date")
        end_date = data.get("end_date")
        
        # 将字符串日期转换为datetime对象
        if start_date:
            if isinstance(start_date, str):
                start_date = datetime.strptime(start_date, "%Y-%m-%d")
        
        if end_date:
            if isinstance(end_date, str):
                end_date = datetime.strptime(end_date, "%Y-%m-%d")

        # 检查用户名是否已存在
        if Tenant.query.filter_by(username=data.get("username")).first():
            raise ValueError("用户名已存在")

        # 生成密码hash
        password = data.get("password", secrets.token_hex(8))
        password_hash = generate_password_hash(password)

        tenant = Tenant(
            app_id=self.generate_app_id(),
            app_secret=self.generate_secret(),
            platform_name=data.get("platform_name"),
            platform_code=data.get("platform_code"),
            contact_name=data.get("contact_name"),
            contact_email=data.get("contact_email"),
            contact_phone=data.get("contact_phone"),
            # 新增字段
            merchant_no=Tenant.generate_merchant_no(),
            api_key=Tenant.generate_api_key(),
            api_ip_whitelist=data.get("api_ip_whitelist"),
            username=data.get("username"),
            password_hash=password_hash,
            role_id=data.get("role_id", 2),
            # 原有字段
            plan_type=data.get("plan_type", "free"),
            daily_quota=data.get("daily_quota", 1000),
            monthly_quota=data.get("monthly_quota"),
            billing_type=data.get("billing_type", "prepaid"),
            unit_price=data.get("unit_price", 0.01),
            balance=data.get("balance", 0),
            status=1,
            created_by=created_by,
            start_date=start_date,
            end_date=end_date,
            remark=data.get("remark")
        )

        db.session.add(tenant)
        db.session.commit()

        self._log(created_by, "create_tenant", "tenant", tenant.id, data)

        return tenant

    # =========================
    # 更新租户
    # =========================

    def update(self, tenant_id: int, data: dict):
        tenant = self.get_tenant(tenant_id)

        if not tenant:
            return None

        # 处理日期字段
        if "start_date" in data and data["start_date"]:
            if isinstance(data["start_date"], str):
                data["start_date"] = datetime.strptime(data["start_date"], "%Y-%m-%d")
        
        if "end_date" in data and data["end_date"]:
            if isinstance(data["end_date"], str):
                data["end_date"] = datetime.strptime(data["end_date"], "%Y-%m-%d")

        # 处理密码更新
        if "password" in data and data["password"]:
            data["password_hash"] = generate_password_hash(data["password"])
            del data["password"]

        # 处理API Key重置
        if "reset_api_key" in data and data["reset_api_key"]:
            data["api_key"] = Tenant.generate_api_key()
            del data["reset_api_key"]
            
        # 处理用户名更新（需要检查唯一性）
        if "username" in data and data["username"] != tenant.username:
            if Tenant.query.filter_by(username=data["username"]).first():
                raise ValueError("用户名已存在")

        # 可更新的字段列表
        updatable_fields = [
            'platform_name', 'platform_code', 'contact_name', 
            'contact_email', 'contact_phone', 'api_ip_whitelist',
            'plan_type', 'daily_quota', 'monthly_quota', 'status',
            'role_id', 'start_date', 'end_date', 'remark'
        ]

        # 更新字段
        for key, value in data.items():
            if key in updatable_fields and hasattr(tenant, key):
                setattr(tenant, key, value)

        tenant.updated_at = datetime.utcnow()
        db.session.commit()

        return tenant

    # =========================
    # 重置API Key
    # =========================
    
    def reset_api_key(self, tenant_id: int):
        tenant = self.get_tenant(tenant_id)
        if tenant:
            tenant.api_key = Tenant.generate_api_key()
            db.session.commit()
            return tenant.api_key
        return None

    # =========================
    # 更新密码
    # =========================
    
    def update_password(self, tenant_id: int, new_password: str):
        tenant = self.get_tenant(tenant_id)
        if tenant:
            tenant.password_hash = generate_password_hash(new_password)
            db.session.commit()
            return True
        return False

    # =========================
    # 租户登录
    # =========================
    
    def login(self, username: str, password: str):
        tenant = self.get_by_username(username)
        if not tenant:
            return None
            
        if not check_password_hash(tenant.password_hash, password):
            return None
            
        if tenant.status != 1:
            return None
            
        # 更新最后登录时间
        tenant.last_login = datetime.utcnow()
        db.session.commit()
        
        return tenant

    # =========================
    # 冻结
    # =========================

    def freeze(self, tenant_id: int):
        tenant = self.get_tenant(tenant_id)
        tenant.status = 2
        db.session.commit()
        return tenant

    # =========================
    # 解冻
    # =========================

    def unfreeze(self, tenant_id: int):
        tenant = self.get_tenant(tenant_id)
        tenant.status = 1
        db.session.commit()
        return tenant

    # =========================
    # 删除
    # =========================

    def delete(self, tenant_id: int):
        tenant = self.get_tenant(tenant_id)
        tenant.status = 4
        db.session.commit()
        return True

    # =========================
    # 重置密钥
    # =========================

    def reset_secret(self, tenant_id: int):
        tenant = self.get_tenant(tenant_id)
        tenant.app_secret = self.generate_secret()
        db.session.commit()
        return tenant.app_secret

    # =========================
    # 租户列表
    # =========================

    def list(self, page=1, per_page=20, search=None, status=None):
        query = Tenant.query

        if search:
            query = query.filter(
                or_(
                    Tenant.platform_name.ilike(f"%{search}%"),
                    Tenant.platform_code.ilike(f"%{search}%"),
                    Tenant.contact_name.ilike(f"%{search}%"),
                    Tenant.contact_email.ilike(f"%{search}%"),
                    Tenant.merchant_no.ilike(f"%{search}%"),
                    Tenant.username.ilike(f"%{search}%")
                )
            )

        if status is not None:
            query = query.filter(Tenant.status == status)

        return query.order_by(Tenant.id.desc()).paginate(page=page, per_page=per_page, error_out=False)

    # =========================
    # 获取所有角色
    # =========================
    
    def get_all_roles(self):
        """获取所有角色（不过滤状态）"""
        try:
            return Role.query.all()
        except Exception as e:
            logger.warning(f"获取角色列表异常: {e}")
            return []

    # =========================
    # 获取租户角色
    # =========================
    
    def get_tenant_roles(self, tenant_id):
        """获取租户的角色列表"""
        from models.role import Role
        
        roles = Role.query.filter_by(tenant_id=tenant_id).all()
        return roles

    # =========================
    # 接近配额租户
    # =========================

    def get_near_limit_tenants(self, threshold=0.8):
        tenants = Tenant.query.filter_by(status=1).all()

        result = []

        for tenant in tenants:
            key = f"tenant:quota:{tenant.id}:{datetime.utcnow().date()}"
            used = redis_client.get(key) if redis_client else None
            used = int(used) if used else 0

            if used / tenant.daily_quota >= threshold:
                result.append(tenant)

        return result

    # =========================
    # 生成 app_id
    # =========================

    def generate_app_id(self):
        return uuid.uuid4().hex[:16]

    # =========================
    # 生成 secret
    # =========================

    def generate_secret(self):
        return secrets.token_hex(32)

    # =========================
    # 操作日志
    # =========================

    def _log(self, admin_id, action, target_type, target_id, details):
        from flask import g
        try:
            import json
            # 限制detail数据大小
            detail_str = json.dumps(details, ensure_ascii=False)
            if len(detail_str) > 10000:
                detail_str = detail_str[:10000] + "...(truncated)"
                details = json.loads(detail_str)
            
            log = OperationLog(
                operator=g.get('admin_username') or 'system',
                operator_type='admin',
                operator_id=admin_id,
                module='tenant',
                action=action,
                resource_type=target_type,
                resource_id=target_id,
                detail=details,
                status='success'
            )
            db.session.add(log)
            db.session.commit()
        except Exception as e:
            # 日志记录失败不影响主流程
            logger.warning(f"记录操作日志失败: {e}")