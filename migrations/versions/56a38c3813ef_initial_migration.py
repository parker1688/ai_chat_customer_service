"""初始迁移

修订版本ID: 56a38c3813ef
上一个修订版本: 
创建日期: 2026-03-09 02:38:26.549837

"""
from alembic import op
import sqlalchemy as sa
import pgvector
from pgvector.sqlalchemy import Vector


# 修订版本标识，供Alembic使用
revision = '56a38c3813ef'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # ### 由Alembic自动生成的命令 - 请按需调整 ###
    op.create_table('admins',
    sa.Column('id', sa.Integer(), nullable=False, comment='管理员ID'),
    sa.Column('username', sa.String(length=64), nullable=False, comment='用户名'),
    sa.Column('password_hash', sa.String(length=255), nullable=False, comment='密码哈希'),
    sa.Column('real_name', sa.String(length=64), nullable=True, comment='真实姓名'),
    sa.Column('email', sa.String(length=128), nullable=True, comment='邮箱'),
    sa.Column('phone', sa.String(length=32), nullable=True, comment='手机号'),
    sa.Column('role', sa.String(length=32), nullable=True, comment='角色'),
    sa.Column('status', sa.Integer(), nullable=True, comment='状态：1-正常，0-禁用'),
    sa.Column('last_login', sa.DateTime(), nullable=True, comment='最后登录时间'),
    sa.Column('last_login_ip', sa.String(length=64), nullable=True, comment='最后登录IP'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('admins', schema=None) as batch_op:
        batch_op.create_index('idx_admin_role', ['role'], unique=False)
        batch_op.create_index('idx_admin_status', ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_admins_role'), ['role'], unique=False)
        batch_op.create_index(batch_op.f('ix_admins_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_admins_username'), ['username'], unique=True)

    op.create_table('login_logs',
    sa.Column('id', sa.Integer(), nullable=False, comment='日志ID'),
    sa.Column('username', sa.String(length=100), nullable=False, comment='用户名'),
    sa.Column('user_type', sa.String(length=20), nullable=False, comment='用户类型：admin/tenant/agent'),
    sa.Column('user_id', sa.Integer(), nullable=False, comment='用户ID'),
    sa.Column('login_time', sa.DateTime(), nullable=True, comment='登录时间'),
    sa.Column('ip_address', sa.String(length=50), nullable=True, comment='IP地址'),
    sa.Column('user_agent', sa.String(length=500), nullable=True, comment='用户代理'),
    sa.Column('device', sa.String(length=100), nullable=True, comment='设备类型'),
    sa.Column('browser', sa.String(length=100), nullable=True, comment='浏览器'),
    sa.Column('os', sa.String(length=100), nullable=True, comment='操作系统'),
    sa.Column('status', sa.String(length=20), nullable=True, comment='状态：success/failed'),
    sa.Column('fail_reason', sa.String(length=200), nullable=True, comment='失败原因'),
    sa.Column('session_id', sa.String(length=128), nullable=True, comment='会话ID'),
    sa.Column('token', sa.String(length=500), nullable=True, comment='登录令牌'),
    sa.Column('location', sa.String(length=200), nullable=True, comment='登录地点'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('login_logs', schema=None) as batch_op:
        batch_op.create_index('idx_login_logs_ip', ['ip_address'], unique=False)
        batch_op.create_index('idx_login_logs_time', ['login_time'], unique=False)
        batch_op.create_index('idx_login_logs_user', ['user_type', 'user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_login_logs_login_time'), ['login_time'], unique=False)
        batch_op.create_index(batch_op.f('ix_login_logs_username'), ['username'], unique=False)

    op.create_table('operation_logs',
    sa.Column('id', sa.Integer(), nullable=False, comment='操作日志ID'),
    sa.Column('operator', sa.String(length=100), nullable=False, comment='操作人'),
    sa.Column('operator_type', sa.String(length=20), nullable=False, comment='操作人类型'),
    sa.Column('operator_id', sa.Integer(), nullable=False, comment='操作人ID'),
    sa.Column('operation_time', sa.DateTime(), nullable=True, comment='操作时间'),
    sa.Column('module', sa.String(length=50), nullable=False, comment='操作模块'),
    sa.Column('action', sa.String(length=50), nullable=False, comment='操作动作'),
    sa.Column('resource_type', sa.String(length=50), nullable=True, comment='资源类型'),
    sa.Column('resource_id', sa.Integer(), nullable=True, comment='资源ID'),
    sa.Column('resource_name', sa.String(length=200), nullable=True, comment='资源名称'),
    sa.Column('description', sa.String(length=500), nullable=True, comment='操作描述'),
    sa.Column('detail', sa.JSON(), nullable=True, comment='详细数据'),
    sa.Column('ip_address', sa.String(length=50), nullable=True, comment='IP地址'),
    sa.Column('user_agent', sa.String(length=500), nullable=True, comment='用户代理'),
    sa.Column('status', sa.String(length=20), nullable=True, comment='状态：success/failed'),
    sa.Column('error_message', sa.String(length=500), nullable=True, comment='错误信息'),
    sa.Column('request_method', sa.String(length=10), nullable=True, comment='请求方法'),
    sa.Column('request_path', sa.String(length=200), nullable=True, comment='请求路径'),
    sa.Column('request_id', sa.String(length=64), nullable=True, comment='请求ID'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('operation_logs', schema=None) as batch_op:
        batch_op.create_index('idx_operation_logs_module', ['module', 'action'], unique=False)
        batch_op.create_index('idx_operation_logs_operator', ['operator_type', 'operator_id'], unique=False)
        batch_op.create_index('idx_operation_logs_resource', ['resource_type', 'resource_id'], unique=False)
        batch_op.create_index('idx_operation_logs_time', ['operation_time'], unique=False)
        batch_op.create_index(batch_op.f('ix_operation_logs_operation_time'), ['operation_time'], unique=False)
        batch_op.create_index(batch_op.f('ix_operation_logs_operator'), ['operator'], unique=False)

    op.create_table('price_plans',
    sa.Column('id', sa.Integer(), nullable=False, comment='套餐ID'),
    sa.Column('name', sa.String(length=50), nullable=False, comment='套餐名称'),
    sa.Column('code', sa.String(length=50), nullable=False, comment='套餐编码'),
    sa.Column('price_monthly', sa.Numeric(precision=10, scale=2), nullable=True, comment='月付价格'),
    sa.Column('price_quarterly', sa.Numeric(precision=10, scale=2), nullable=True, comment='季付价格'),
    sa.Column('price_yearly', sa.Numeric(precision=10, scale=2), nullable=True, comment='年付价格'),
    sa.Column('agent_limit', sa.Integer(), nullable=True, comment='客服数量限制'),
    sa.Column('conversation_limit', sa.Integer(), nullable=True, comment='会话数量限制'),
    sa.Column('message_limit', sa.Integer(), nullable=True, comment='消息数量限制'),
    sa.Column('api_call_limit', sa.Integer(), nullable=True, comment='API调用限制'),
    sa.Column('knowledge_base_limit', sa.Integer(), nullable=True, comment='知识库条目限制'),
    sa.Column('storage_limit', sa.Integer(), nullable=True, comment='存储空间限制'),
    sa.Column('features', sa.JSON(), nullable=True, comment='功能特性'),
    sa.Column('overage_unit_price', sa.Numeric(precision=10, scale=4), nullable=True, comment='超额单价'),
    sa.Column('overage_unit_type', sa.String(length=20), nullable=True, comment='超额单位'),
    sa.Column('is_active', sa.Boolean(), nullable=True, comment='是否激活'),
    sa.Column('sort_order', sa.Integer(), nullable=True, comment='排序顺序'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    with op.batch_alter_table('price_plans', schema=None) as batch_op:
        batch_op.create_index('idx_plan_active', ['is_active'], unique=False)
        batch_op.create_index('idx_plan_code', ['code'], unique=False)

    op.create_table('roles',
    sa.Column('id', sa.Integer(), nullable=False, comment='角色ID'),
    sa.Column('name', sa.String(length=50), nullable=False, comment='角色名称'),
    sa.Column('code', sa.String(length=50), nullable=False, comment='角色编码'),
    sa.Column('description', sa.String(length=200), nullable=True, comment='角色描述'),
    sa.Column('permissions', sa.Text(), nullable=True, comment='权限列表'),
    sa.Column('status', sa.Integer(), nullable=True, comment='状态：1-正常，0-禁用'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code'),
    sa.UniqueConstraint('name')
    )
    op.create_table('system_configs',
    sa.Column('id', sa.Integer(), nullable=False, comment='配置ID'),
    sa.Column('category', sa.String(length=50), nullable=False, comment='配置分类'),
    sa.Column('config_key', sa.String(length=100), nullable=False, comment='配置键'),
    sa.Column('config_value', sa.Text(), nullable=True, comment='配置值'),
    sa.Column('config_type', sa.String(length=20), nullable=True, comment='配置类型：string/int/bool/json'),
    sa.Column('description', sa.String(length=200), nullable=True, comment='配置描述'),
    sa.Column('is_editable', sa.Boolean(), nullable=True, comment='是否可编辑'),
    sa.Column('is_public', sa.Boolean(), nullable=True, comment='是否公开'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('system_configs', schema=None) as batch_op:
        batch_op.create_index('idx_config_category_key', ['category', 'config_key'], unique=True)
        batch_op.create_index(batch_op.f('ix_system_configs_category'), ['category'], unique=False)

    op.create_table('knowledge_base',
    sa.Column('id', sa.Integer(), nullable=False, comment='知识条目ID'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('category', sa.String(length=50), nullable=False, comment='知识分类'),
    sa.Column('keywords', sa.Text(), nullable=True, comment='关键词'),
    sa.Column('response', sa.Text(), nullable=False, comment='默认回复'),
    sa.Column('title', sa.Text(), nullable=True, comment='标题'),
    sa.Column('content', sa.Text(), nullable=True, comment='详细内容'),
    sa.Column('embedding', Vector(1536), nullable=True, comment='向量嵌入(1536维)'),
    sa.Column('created_by', sa.Integer(), nullable=True, comment='创建人ID'),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.Column('use_count', sa.Integer(), nullable=True, comment='使用次数'),
    sa.Column('last_used', sa.DateTime(), nullable=True, comment='最后使用时间'),
    sa.Column('is_active', sa.Boolean(), nullable=True, comment='是否激活'),
    sa.ForeignKeyConstraint(['created_by'], ['admins.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('knowledge_base', schema=None) as batch_op:
        batch_op.create_index('idx_knowledge_tenant_active', ['tenant_id', 'is_active'], unique=False)
        batch_op.create_index('idx_knowledge_tenant_category', ['tenant_id', 'category'], unique=False)
        batch_op.create_index(batch_op.f('ix_knowledge_base_category'), ['category'], unique=False)
        batch_op.create_index(batch_op.f('ix_knowledge_base_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('tenants',
    sa.Column('id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('app_id', sa.String(length=64), nullable=False, comment='应用ID'),
    sa.Column('app_secret', sa.String(length=128), nullable=False, comment='应用密钥'),
    sa.Column('platform_name', sa.String(length=100), nullable=False, comment='平台名称'),
    sa.Column('platform_code', sa.String(length=50), nullable=False, comment='平台编码'),
    sa.Column('contact_name', sa.String(length=50), nullable=False, comment='联系人姓名'),
    sa.Column('contact_email', sa.String(length=100), nullable=False, comment='联系人邮箱'),
    sa.Column('contact_phone', sa.String(length=20), nullable=False, comment='联系人电话'),
    sa.Column('merchant_no', sa.String(length=64), nullable=False, comment='商户号'),
    sa.Column('api_key', sa.String(length=128), nullable=False, comment='API密钥'),
    sa.Column('api_ip_whitelist', sa.Text(), nullable=True, comment='API IP白名单'),
    sa.Column('username', sa.String(length=50), nullable=False, comment='用户名'),
    sa.Column('password_hash', sa.String(length=256), nullable=False, comment='密码哈希'),
    sa.Column('role_id', sa.Integer(), nullable=True, comment='角色ID'),
    sa.Column('last_login', sa.DateTime(), nullable=True, comment='最后登录时间'),
    sa.Column('plan_type', sa.String(length=20), nullable=True, comment='套餐类型'),
    sa.Column('status', sa.Integer(), nullable=True, comment='状态：1-正常，0-禁用'),
    sa.Column('daily_quota', sa.Integer(), nullable=False, comment='每日配额'),
    sa.Column('monthly_quota', sa.Integer(), nullable=True, comment='每月配额'),
    sa.Column('billing_type', sa.String(length=20), nullable=True, comment='计费类型'),
    sa.Column('unit_price', sa.Numeric(precision=10, scale=4), nullable=True, comment='单价'),
    sa.Column('balance', sa.Numeric(precision=12, scale=2), nullable=True, comment='余额'),
    sa.Column('start_date', sa.Date(), nullable=False, comment='开始日期'),
    sa.Column('end_date', sa.Date(), nullable=False, comment='结束日期'),
    sa.Column('remark', sa.Text(), nullable=True, comment='备注'),
    sa.Column('created_by', sa.Integer(), nullable=True, comment='创建人ID'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.ForeignKeyConstraint(['role_id'], ['roles.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('platform_code')
    )
    with op.batch_alter_table('tenants', schema=None) as batch_op:
        batch_op.create_index('idx_tenant_merchant', ['merchant_no'], unique=False)
        batch_op.create_index('idx_tenant_plan', ['plan_type'], unique=False)
        batch_op.create_index('idx_tenant_status', ['status'], unique=False)
        batch_op.create_index('idx_tenant_username', ['username'], unique=False)
        batch_op.create_index(batch_op.f('ix_tenants_app_id'), ['app_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_tenants_merchant_no'), ['merchant_no'], unique=True)
        batch_op.create_index(batch_op.f('ix_tenants_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_tenants_username'), ['username'], unique=True)

    op.create_table('agents',
    sa.Column('id', sa.Integer(), nullable=False, comment='客服ID'),
    sa.Column('username', sa.String(length=50), nullable=False, comment='用户名'),
    sa.Column('password_hash', sa.String(length=256), nullable=False, comment='密码哈希'),
    sa.Column('nickname', sa.String(length=64), nullable=False, comment='昵称'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('status', sa.Integer(), nullable=True, comment='状态：1-在线，0-离线'),
    sa.Column('ip_whitelist', sa.Text(), nullable=True, comment='IP白名单'),
    sa.Column('avatar', sa.String(length=255), nullable=True, comment='头像URL'),
    sa.Column('welcome_message', sa.String(length=200), nullable=True, comment='欢迎语'),
    sa.Column('max_concurrent', sa.Integer(), nullable=True, comment='最大并发数'),
    sa.Column('current_concurrent', sa.Integer(), nullable=True, comment='当前并发数'),
    sa.Column('gender', sa.String(length=16), nullable=True, comment='性别'),
    sa.Column('personality', sa.JSON(), nullable=True, comment='个性特征'),
    sa.Column('style_tags', sa.JSON(), nullable=True, comment='风格标签'),
    sa.Column('active_time_start', sa.Time(), nullable=True, comment='活跃开始时间'),
    sa.Column('active_time_end', sa.Time(), nullable=True, comment='活跃结束时间'),
    sa.Column('priority', sa.Integer(), nullable=True, comment='优先级'),
    sa.Column('usage_count', sa.Integer(), nullable=True, comment='使用次数'),
    sa.Column('avg_rating', sa.Float(), nullable=True, comment='平均评分'),
    sa.Column('last_used', sa.DateTime(), nullable=True, comment='最后使用时间'),
    sa.Column('last_login', sa.DateTime(), nullable=True, comment='最后登录时间'),
    sa.Column('last_login_ip', sa.String(length=50), nullable=True, comment='最后登录IP'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.Column('created_by', sa.Integer(), nullable=True, comment='创建人ID'),
    sa.ForeignKeyConstraint(['created_by'], ['admins.id'], ),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('agents', schema=None) as batch_op:
        batch_op.create_index('idx_agent_tenant', ['tenant_id'], unique=False)
        batch_op.create_index('idx_agent_tenant_status', ['tenant_id', 'status'], unique=False)
        batch_op.create_index('idx_agent_username', ['username'], unique=False)
        batch_op.create_index(batch_op.f('ix_agents_tenant_id'), ['tenant_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_agents_username'), ['username'], unique=True)

    op.create_table('api_calls',
    sa.Column('id', sa.BIGINT(), nullable=False, comment='调用ID'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('api_name', sa.String(length=64), nullable=True, comment='API名称'),
    sa.Column('tokens_used', sa.Integer(), nullable=True, comment='使用的token数'),
    sa.Column('cost', sa.Float(), nullable=True, comment='成本'),
    sa.Column('response_time', sa.Integer(), nullable=True, comment='响应时间(ms)'),
    sa.Column('status_code', sa.Integer(), nullable=True, comment='状态码'),
    sa.Column('cached', sa.Boolean(), nullable=True, comment='是否命中缓存'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('api_calls', schema=None) as batch_op:
        batch_op.create_index('idx_api_name', ['api_name'], unique=False)
        batch_op.create_index('idx_api_tenant_time', ['tenant_id', 'created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_api_calls_api_name'), ['api_name'], unique=False)
        batch_op.create_index(batch_op.f('ix_api_calls_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_api_calls_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('tenant_configs',
    sa.Column('id', sa.Integer(), nullable=False, comment='配置ID'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('config_key', sa.String(length=100), nullable=False, comment='配置键'),
    sa.Column('config_value', sa.Text(), nullable=True, comment='配置值'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('tenant_configs', schema=None) as batch_op:
        batch_op.create_index('idx_tenant_config_key', ['tenant_id', 'config_key'], unique=False)
        batch_op.create_index(batch_op.f('ix_tenant_configs_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('tenant_subscriptions',
    sa.Column('id', sa.Integer(), nullable=False, comment='订阅ID'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('plan_id', sa.Integer(), nullable=False, comment='套餐ID'),
    sa.Column('billing_cycle', sa.String(length=20), nullable=True, comment='结算周期'),
    sa.Column('start_date', sa.DateTime(), nullable=False, comment='开始时间'),
    sa.Column('end_date', sa.DateTime(), nullable=False, comment='结束时间'),
    sa.Column('auto_renew', sa.Boolean(), nullable=True, comment='自动续费'),
    sa.Column('status', sa.String(length=20), nullable=True, comment='状态'),
    sa.Column('agent_used', sa.Integer(), nullable=True, comment='已用客服数'),
    sa.Column('conversation_used', sa.Integer(), nullable=True, comment='已用会话数'),
    sa.Column('message_used', sa.Integer(), nullable=True, comment='已用消息数'),
    sa.Column('api_call_used', sa.Integer(), nullable=True, comment='已用API调用数'),
    sa.Column('knowledge_base_used', sa.Integer(), nullable=True, comment='已用知识库条目数'),
    sa.Column('storage_used', sa.Integer(), nullable=True, comment='已用存储空间'),
    sa.Column('overage_amount', sa.Numeric(precision=10, scale=2), nullable=True, comment='超额费用'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.ForeignKeyConstraint(['plan_id'], ['price_plans.id'], ),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('tenant_subscriptions', schema=None) as batch_op:
        batch_op.create_index('idx_sub_dates', ['start_date', 'end_date'], unique=False)
        batch_op.create_index('idx_sub_status', ['status'], unique=False)
        batch_op.create_index('idx_sub_tenant', ['tenant_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_tenant_subscriptions_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False, comment='用户ID'),
    sa.Column('user_id', sa.String(length=100), nullable=False, comment='用户标识(原始ID@租户ID)'),
    sa.Column('original_user_id', sa.String(length=64), nullable=False, comment='原始用户ID'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('api_key', sa.String(length=64), nullable=True, comment='用户API密钥'),
    sa.Column('api_key_expires_at', sa.DateTime(), nullable=True, comment='API密钥过期时间'),
    sa.Column('nickname', sa.String(length=100), nullable=True, comment='昵称'),
    sa.Column('avatar', sa.String(length=200), nullable=True, comment='头像URL'),
    sa.Column('email', sa.String(length=100), nullable=True, comment='邮箱'),
    sa.Column('phone', sa.String(length=20), nullable=True, comment='手机号'),
    sa.Column('extra_info', sa.JSON(), nullable=True, comment='扩展信息'),
    sa.Column('tags', sa.JSON(), nullable=True, comment='用户标签'),
    sa.Column('profile', sa.JSON(), nullable=True, comment='用户画像'),
    sa.Column('user_level', sa.String(length=50), nullable=True, comment='用户等级'),
    sa.Column('total_conversations', sa.Integer(), nullable=True, comment='总会话次数'),
    sa.Column('total_messages', sa.Integer(), nullable=True, comment='总消息数'),
    sa.Column('avg_response_time', sa.Float(), nullable=True, comment='平均响应时间'),
    sa.Column('total_recharge', sa.Numeric(precision=10, scale=2), nullable=True, comment='总充值金额'),
    sa.Column('total_withdraw', sa.Numeric(precision=10, scale=2), nullable=True, comment='总提现金额'),
    sa.Column('last_recharge_time', sa.DateTime(), nullable=True, comment='最后充值时间'),
    sa.Column('last_withdraw_time', sa.DateTime(), nullable=True, comment='最后提现时间'),
    sa.Column('game_id', sa.String(length=100), nullable=True, comment='游戏ID'),
    sa.Column('game_level', sa.Integer(), nullable=True, comment='游戏等级'),
    sa.Column('game_server', sa.String(length=50), nullable=True, comment='游戏服务器'),
    sa.Column('first_seen', sa.DateTime(), nullable=True, comment='首次访问时间'),
    sa.Column('last_seen', sa.DateTime(), nullable=True, comment='最后访问时间'),
    sa.Column('last_message_time', sa.DateTime(), nullable=True, comment='最后发言时间'),
    sa.Column('is_online', sa.Boolean(), nullable=True, comment='是否在线'),
    sa.Column('status', sa.String(length=20), nullable=True, comment='状态'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.create_index('idx_user_api_key', ['api_key'], unique=False)
        batch_op.create_index('idx_user_level', ['tenant_id', 'user_level'], unique=False)
        batch_op.create_index('idx_user_original', ['tenant_id', 'original_user_id'], unique=False)
        batch_op.create_index('idx_user_status', ['tenant_id', 'status'], unique=False)
        batch_op.create_index('idx_user_tags', ['tenant_id'], unique=False)
        batch_op.create_index('idx_user_tenant', ['tenant_id', 'user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_users_api_key'), ['api_key'], unique=True)
        batch_op.create_index(batch_op.f('ix_users_tenant_id'), ['tenant_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_users_user_id'), ['user_id'], unique=True)

    op.create_table('conversations',
    sa.Column('id', sa.BIGINT(), nullable=False, comment='会话ID'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('agent_id', sa.Integer(), nullable=True, comment='客服ID'),
    sa.Column('user_id', sa.String(length=64), nullable=True, comment='用户ID'),
    sa.Column('session_id', sa.String(length=128), nullable=True, comment='会话标识'),
    sa.Column('question', sa.Text(), nullable=True, comment='用户问题'),
    sa.Column('answer', sa.Text(), nullable=True, comment='AI回复'),
    sa.Column('intent_type', sa.String(length=64), nullable=True, comment='意图类型'),
    sa.Column('intent_confidence', sa.Float(), nullable=True, comment='意图置信度'),
    sa.Column('response_time', sa.Integer(), nullable=True, comment='响应时间(ms)'),
    sa.Column('user_rating', sa.Integer(), nullable=True, comment='用户评分'),
    sa.Column('user_feedback', sa.Text(), nullable=True, comment='用户反馈'),
    sa.Column('resolved', sa.Boolean(), nullable=True, comment='是否解决'),
    sa.Column('need_human', sa.Boolean(), nullable=True, comment='是否需要人工'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.Column('status', sa.String(length=20), nullable=True, comment='会话状态'),
    sa.Column('user_info', sa.JSON(), nullable=True, comment='用户信息'),
    sa.Column('last_message', sa.Text(), nullable=True, comment='最后一条消息'),
    sa.Column('last_message_time', sa.DateTime(), nullable=True, comment='最后消息时间'),
    sa.Column('last_user_activity', sa.DateTime(), nullable=True, comment='用户最后活动时间'),
    sa.Column('message_count', sa.Integer(), nullable=True, comment='消息总数'),
    sa.ForeignKeyConstraint(['agent_id'], ['agents.id'], ),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('conversations', schema=None) as batch_op:
        batch_op.create_index('idx_conv_intent', ['intent_type'], unique=False)
        batch_op.create_index('idx_conv_status', ['tenant_id', 'status'], unique=False)
        batch_op.create_index('idx_conv_tenant_time', ['tenant_id', 'created_at'], unique=False)
        batch_op.create_index('idx_conv_user_session', ['user_id', 'session_id'], unique=False)
        batch_op.create_index('idx_conv_user_tenant', ['tenant_id', 'user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_conversations_agent_id'), ['agent_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_conversations_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_conversations_session_id'), ['session_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_conversations_tenant_id'), ['tenant_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_conversations_user_id'), ['user_id'], unique=False)

    op.create_table('invoices',
    sa.Column('id', sa.Integer(), nullable=False, comment='发票ID'),
    sa.Column('invoice_no', sa.String(length=50), nullable=False, comment='发票号码'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('subscription_id', sa.Integer(), nullable=True, comment='订阅ID'),
    sa.Column('period_start', sa.DateTime(), nullable=False, comment='周期开始'),
    sa.Column('period_end', sa.DateTime(), nullable=False, comment='周期结束'),
    sa.Column('items', sa.JSON(), nullable=True, comment='账单项目'),
    sa.Column('subtotal', sa.Numeric(precision=10, scale=2), nullable=True, comment='小计'),
    sa.Column('discount', sa.Numeric(precision=10, scale=2), nullable=True, comment='折扣'),
    sa.Column('tax', sa.Numeric(precision=10, scale=2), nullable=True, comment='税费'),
    sa.Column('total', sa.Numeric(precision=10, scale=2), nullable=True, comment='总计'),
    sa.Column('status', sa.String(length=20), nullable=True, comment='状态'),
    sa.Column('paid_at', sa.DateTime(), nullable=True, comment='支付时间'),
    sa.Column('payment_method', sa.String(length=50), nullable=True, comment='支付方式'),
    sa.Column('transaction_id', sa.String(length=100), nullable=True, comment='交易ID'),
    sa.Column('invoice_file', sa.String(length=200), nullable=True, comment='发票文件'),
    sa.Column('remark', sa.Text(), nullable=True, comment='备注'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.ForeignKeyConstraint(['subscription_id'], ['tenant_subscriptions.id'], ),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('invoice_no'),
    sa.UniqueConstraint('invoice_no', name='uq_invoice_no')
    )
    with op.batch_alter_table('invoices', schema=None) as batch_op:
        batch_op.create_index('idx_invoice_period', ['period_start', 'period_end'], unique=False)
        batch_op.create_index('idx_invoice_status', ['status'], unique=False)
        batch_op.create_index('idx_invoice_tenant', ['tenant_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_invoices_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('quick_replies',
    sa.Column('id', sa.Integer(), nullable=False, comment='快捷回复ID'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('agent_id', sa.Integer(), nullable=True, comment='客服ID'),
    sa.Column('title', sa.String(length=100), nullable=False, comment='标题'),
    sa.Column('content', sa.Text(), nullable=False, comment='内容'),
    sa.Column('shortcut', sa.String(length=50), nullable=True, comment='快捷指令'),
    sa.Column('category', sa.String(length=50), nullable=True, comment='分类'),
    sa.Column('sort_order', sa.Integer(), nullable=True, comment='排序'),
    sa.Column('use_count', sa.Integer(), nullable=True, comment='使用次数'),
    sa.Column('is_active', sa.Boolean(), nullable=True, comment='是否激活'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.ForeignKeyConstraint(['agent_id'], ['agents.id'], ),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('quick_replies', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_quick_replies_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('tenant_agent_configs',
    sa.Column('id', sa.Integer(), nullable=False, comment='配置ID'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('strategy', sa.String(length=32), nullable=True, comment='分配策略'),
    sa.Column('session_keep', sa.Boolean(), nullable=True, comment='是否保持会话'),
    sa.Column('allow_user_switch', sa.Boolean(), nullable=True, comment='允许用户切换'),
    sa.Column('default_agent_id', sa.Integer(), nullable=True, comment='默认客服ID'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.ForeignKeyConstraint(['default_agent_id'], ['agents.id'], ),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id')
    )
    op.create_table('usage_records',
    sa.Column('id', sa.Integer(), nullable=False, comment='使用记录ID'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('subscription_id', sa.Integer(), nullable=True, comment='订阅ID'),
    sa.Column('usage_type', sa.String(length=50), nullable=False, comment='使用类型'),
    sa.Column('quantity', sa.Integer(), nullable=True, comment='数量'),
    sa.Column('unit_price', sa.Numeric(precision=10, scale=4), nullable=True, comment='单价'),
    sa.Column('amount', sa.Numeric(precision=10, scale=2), nullable=True, comment='金额'),
    sa.Column('is_overage', sa.Boolean(), nullable=True, comment='是否超额'),
    sa.Column('recorded_at', sa.DateTime(), nullable=True, comment='记录时间'),
    sa.Column('description', sa.String(length=200), nullable=True, comment='描述'),
    sa.ForeignKeyConstraint(['subscription_id'], ['tenant_subscriptions.id'], ),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('usage_records', schema=None) as batch_op:
        batch_op.create_index('idx_usage_date', ['recorded_at'], unique=False)
        batch_op.create_index('idx_usage_tenant_type', ['tenant_id', 'usage_type'], unique=False)
        batch_op.create_index(batch_op.f('ix_usage_records_recorded_at'), ['recorded_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_usage_records_subscription_id'), ['subscription_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_usage_records_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('welcome_messages',
    sa.Column('id', sa.Integer(), nullable=False, comment='欢迎语ID'),
    sa.Column('tenant_id', sa.Integer(), nullable=False, comment='租户ID'),
    sa.Column('agent_id', sa.Integer(), nullable=True, comment='客服ID'),
    sa.Column('content', sa.Text(), nullable=False, comment='欢迎内容'),
    sa.Column('trigger_type', sa.String(length=20), nullable=True, comment='触发类型'),
    sa.Column('trigger_value', sa.String(length=200), nullable=True, comment='触发值'),
    sa.Column('sort_order', sa.Integer(), nullable=True, comment='排序'),
    sa.Column('is_active', sa.Boolean(), nullable=True, comment='是否激活'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), nullable=True, comment='更新时间'),
    sa.ForeignKeyConstraint(['agent_id'], ['agents.id'], ),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('welcome_messages', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_welcome_messages_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('messages',
    sa.Column('id', sa.Integer(), nullable=False, comment='消息ID'),
    sa.Column('conversation_id', sa.Integer(), nullable=False, comment='会话ID'),
    sa.Column('direction', sa.String(length=20), nullable=False, comment='方向：user/agent'),
    sa.Column('sender_id', sa.String(length=100), nullable=True, comment='发送者ID'),
    sa.Column('sender_name', sa.String(length=100), nullable=True, comment='发送者名称'),
    sa.Column('sender_avatar', sa.String(length=200), nullable=True, comment='发送者头像'),
    sa.Column('content', sa.Text(), nullable=False, comment='消息内容'),
    sa.Column('content_type', sa.String(length=20), nullable=True, comment='内容类型'),
    sa.Column('attachments', sa.JSON(), nullable=True, comment='附件'),
    sa.Column('status', sa.String(length=20), nullable=True, comment='状态'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_messages_conversation_id'), ['conversation_id'], unique=False)

    op.create_table('user_tokens',
    sa.Column('id', sa.Integer(), nullable=False, comment='令牌ID'),
    sa.Column('user_id', sa.Integer(), nullable=False, comment='用户ID'),
    sa.Column('conversation_id', sa.Integer(), nullable=False, comment='会话ID'),
    sa.Column('token', sa.String(length=64), nullable=False, comment='令牌'),
    sa.Column('expires_at', sa.DateTime(), nullable=False, comment='过期时间'),
    sa.Column('used_count', sa.Integer(), nullable=True, comment='使用次数'),
    sa.Column('last_used_at', sa.DateTime(), nullable=True, comment='最后使用时间'),
    sa.Column('last_ip', sa.String(length=50), nullable=True, comment='最后使用IP'),
    sa.Column('created_at', sa.DateTime(), nullable=True, comment='创建时间'),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('user_tokens', schema=None) as batch_op:
        batch_op.create_index('idx_user_token_expires', ['expires_at'], unique=False)
        batch_op.create_index('idx_user_token_user', ['user_id', 'conversation_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_user_tokens_conversation_id'), ['conversation_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_user_tokens_token'), ['token'], unique=True)
        batch_op.create_index(batch_op.f('ix_user_tokens_user_id'), ['user_id'], unique=False)

    # ### 结束 Alembic 命令 ###


def downgrade():
    # ### 由Alembic自动生成的命令 - 请按需调整 ###
    with op.batch_alter_table('user_tokens', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_user_tokens_user_id'))
        batch_op.drop_index(batch_op.f('ix_user_tokens_token'))
        batch_op.drop_index(batch_op.f('ix_user_tokens_conversation_id'))
        batch_op.drop_index('idx_user_token_user')
        batch_op.drop_index('idx_user_token_expires')

    op.drop_table('user_tokens')
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_messages_conversation_id'))

    op.drop_table('messages')
    with op.batch_alter_table('welcome_messages', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_welcome_messages_tenant_id'))

    op.drop_table('welcome_messages')
    with op.batch_alter_table('usage_records', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_usage_records_tenant_id'))
        batch_op.drop_index(batch_op.f('ix_usage_records_subscription_id'))
        batch_op.drop_index(batch_op.f('ix_usage_records_recorded_at'))
        batch_op.drop_index('idx_usage_tenant_type')
        batch_op.drop_index('idx_usage_date')

    op.drop_table('usage_records')
    op.drop_table('tenant_agent_configs')
    with op.batch_alter_table('quick_replies', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_quick_replies_tenant_id'))

    op.drop_table('quick_replies')
    with op.batch_alter_table('invoices', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_invoices_tenant_id'))
        batch_op.drop_index('idx_invoice_tenant')
        batch_op.drop_index('idx_invoice_status')
        batch_op.drop_index('idx_invoice_period')

    op.drop_table('invoices')
    with op.batch_alter_table('conversations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_conversations_user_id'))
        batch_op.drop_index(batch_op.f('ix_conversations_tenant_id'))
        batch_op.drop_index(batch_op.f('ix_conversations_session_id'))
        batch_op.drop_index(batch_op.f('ix_conversations_created_at'))
        batch_op.drop_index(batch_op.f('ix_conversations_agent_id'))
        batch_op.drop_index('idx_conv_user_tenant')
        batch_op.drop_index('idx_conv_user_session')
        batch_op.drop_index('idx_conv_tenant_time')
        batch_op.drop_index('idx_conv_status')
        batch_op.drop_index('idx_conv_intent')

    op.drop_table('conversations')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_users_user_id'))
        batch_op.drop_index(batch_op.f('ix_users_tenant_id'))
        batch_op.drop_index(batch_op.f('ix_users_api_key'))
        batch_op.drop_index('idx_user_tenant')
        batch_op.drop_index('idx_user_tags')
        batch_op.drop_index('idx_user_status')
        batch_op.drop_index('idx_user_original')
        batch_op.drop_index('idx_user_level')
        batch_op.drop_index('idx_user_api_key')

    op.drop_table('users')
    with op.batch_alter_table('tenant_subscriptions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_tenant_subscriptions_tenant_id'))
        batch_op.drop_index('idx_sub_tenant')
        batch_op.drop_index('idx_sub_status')
        batch_op.drop_index('idx_sub_dates')

    op.drop_table('tenant_subscriptions')
    with op.batch_alter_table('tenant_configs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_tenant_configs_tenant_id'))
        batch_op.drop_index('idx_tenant_config_key')

    op.drop_table('tenant_configs')
    with op.batch_alter_table('api_calls', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_api_calls_tenant_id'))
        batch_op.drop_index(batch_op.f('ix_api_calls_created_at'))
        batch_op.drop_index(batch_op.f('ix_api_calls_api_name'))
        batch_op.drop_index('idx_api_tenant_time')
        batch_op.drop_index('idx_api_name')

    op.drop_table('api_calls')
    with op.batch_alter_table('agents', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_agents_username'))
        batch_op.drop_index(batch_op.f('ix_agents_tenant_id'))
        batch_op.drop_index('idx_agent_username')
        batch_op.drop_index('idx_agent_tenant_status')
        batch_op.drop_index('idx_agent_tenant')

    op.drop_table('agents')
    with op.batch_alter_table('tenants', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_tenants_username'))
        batch_op.drop_index(batch_op.f('ix_tenants_status'))
        batch_op.drop_index(batch_op.f('ix_tenants_merchant_no'))
        batch_op.drop_index(batch_op.f('ix_tenants_app_id'))
        batch_op.drop_index('idx_tenant_username')
        batch_op.drop_index('idx_tenant_status')
        batch_op.drop_index('idx_tenant_plan')
        batch_op.drop_index('idx_tenant_merchant')

    op.drop_table('tenants')
    with op.batch_alter_table('knowledge_base', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_knowledge_base_tenant_id'))
        batch_op.drop_index(batch_op.f('ix_knowledge_base_category'))
        batch_op.drop_index('idx_knowledge_tenant_category')
        batch_op.drop_index('idx_knowledge_tenant_active')

    op.drop_table('knowledge_base')
    with op.batch_alter_table('system_configs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_system_configs_category'))
        batch_op.drop_index('idx_config_category_key')

    op.drop_table('system_configs')
    op.drop_table('roles')
    with op.batch_alter_table('price_plans', schema=None) as batch_op:
        batch_op.drop_index('idx_plan_code')
        batch_op.drop_index('idx_plan_active')

    op.drop_table('price_plans')
    with op.batch_alter_table('operation_logs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_operation_logs_operator'))
        batch_op.drop_index(batch_op.f('ix_operation_logs_operation_time'))
        batch_op.drop_index('idx_operation_logs_time')
        batch_op.drop_index('idx_operation_logs_resource')
        batch_op.drop_index('idx_operation_logs_operator')
        batch_op.drop_index('idx_operation_logs_module')

    op.drop_table('operation_logs')
    with op.batch_alter_table('login_logs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_login_logs_username'))
        batch_op.drop_index(batch_op.f('ix_login_logs_login_time'))
        batch_op.drop_index('idx_login_logs_user')
        batch_op.drop_index('idx_login_logs_time')
        batch_op.drop_index('idx_login_logs_ip')

    op.drop_table('login_logs')
    with op.batch_alter_table('admins', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_admins_username'))
        batch_op.drop_index(batch_op.f('ix_admins_status'))
        batch_op.drop_index(batch_op.f('ix_admins_role'))
        batch_op.drop_index('idx_admin_status')
        batch_op.drop_index('idx_admin_role')

    op.drop_table('admins')
    # ### 结束 Alembic 命令 ###