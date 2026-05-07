"""
系统设置服务层
处理系统配置、日志管理等功能
"""
from datetime import datetime, timedelta
from sqlalchemy import func, desc
from extensions import db
from models.system_config import SystemConfig
from models.operation_log import LoginLog, OperationLog
import json


class SystemService:

    def __init__(self):
        pass

    # =====================================
    # 系统配置管理
    # =====================================

    def get_all_configs(self, category=None):
        """获取所有系统配置"""
        query = SystemConfig.query
        if category:
            query = query.filter_by(category=category)
        return query.order_by(SystemConfig.category, SystemConfig.id).all()

    def get_config(self, key, default=None):
        """获取单个配置值"""
        config = SystemConfig.query.filter_by(config_key=key).first()
        if config:
            return config.get_typed_value()
        return default

    def get_configs_by_category(self, category):
        """获取分类下的所有配置"""
        configs = SystemConfig.query.filter_by(category=category).all()
        return {c.config_key: c.get_typed_value() for c in configs}

    def update_config(self, key, value, operator_id=None, operator_name=None):
        """更新单个配置"""
        config = SystemConfig.query.filter_by(config_key=key).first()
        if not config:
            return None
        
        old_value = config.get_typed_value()
        config.set_typed_value(value)
        config.updated_at = datetime.utcnow()
        db.session.commit()

        # 记录操作日志
        if operator_id and operator_name:
            log = OperationLog(
                operator=operator_name,
                operator_type='admin',
                operator_id=operator_id,
                module='system',
                action='update_config',
                resource_type='config',
                resource_name=key,
                description=f'更新系统配置: {key}',
                detail={
                    'old_value': old_value,
                    'new_value': value
                },
                status='success'
            )
            db.session.add(log)
            db.session.commit()
        
        return config.to_dict()

    def batch_update_configs(self, configs, operator_id=None, operator_name=None):
        """批量更新配置"""
        results = []
        for key, value in configs.items():
            config = SystemConfig.query.filter_by(config_key=key).first()
            if config and config.is_editable:
                config.set_typed_value(value)
                results.append(key)
        
        db.session.commit()
        
        # 记录操作日志
        if operator_id and operator_name and results:
            log = OperationLog(
                operator=operator_name,
                operator_type='admin',
                operator_id=operator_id,
                module='system',
                action='batch_update_configs',
                resource_type='config',
                description=f'批量更新系统配置，共 {len(results)} 项',
                detail={'updated_keys': results},
                status='success'
            )
            db.session.add(log)
            db.session.commit()
        
        return results

    def reset_config(self, key, operator_id=None, operator_name=None):
        """重置配置为默认值"""
        # 这里需要从默认配置中获取
        default_configs = self.get_default_configs()
        if key in default_configs:
            return self.update_config(key, default_configs[key], operator_id, operator_name)
        return None

    def get_default_configs(self):
        """获取默认配置"""
        return {
            # 基础设置
            'system_name': 'AI客服平台',
            'system_logo': '',
            'system_favicon': '',
            'icp_number': '',
            'copyright': f'© {datetime.now().year} AI客服平台. All rights reserved.',
            'system_version': '1.0.0',
            'default_language': 'zh-CN',
            'timezone': 'Asia/Shanghai',
            'date_format': 'YYYY-MM-DD',
            'time_format': 'HH:mm:ss',
            
            # 安全设置
            'login_max_attempts': 5,
            'login_lockout_minutes': 30,
            'captcha_enabled': True,
            'captcha_type': 'image',  # image, sms
            'session_timeout_minutes': 120,
            'single_session': False,
            'password_min_length': 8,
            'password_require_upper': True,
            'password_require_lower': True,
            'password_require_number': True,
            'password_require_special': True,
            'password_expiry_days': 90,
            'password_history_count': 5,
            'ip_whitelist_enabled': False,
            'ip_whitelist': '',
            
            # 日志设置
            'log_retention_days': 30,
            'log_level': 'INFO',
            'audit_log_enabled': True,
            
            # AI客服设置
            'robot_name': '智能客服',
            'robot_avatar': '',
            'welcome_message': '您好，我是智能客服，请问有什么可以帮您？',
            'fallback_message': '抱歉，我没有理解您的问题，请稍后再试或转人工服务。',
            'human_transfer_keywords': '人工,客服,投诉',
            'human_service_start': '09:00',
            'human_service_end': '18:00',
            'queue_message': '正在为您转接人工客服，请稍候...',
            'satisfaction_enabled': True,
            
            # 数据设置
            'backup_enabled': False,
            'backup_frequency': 'daily',  # daily, weekly, monthly
            'backup_retention_days': 7,
            'data_retention_days': 365,
            
            # 通知设置
            'smtp_server': '',
            'smtp_port': 587,
            'smtp_username': '',
            'smtp_password': '',
            'smtp_use_tls': True,
            'notify_email': '',
            
            # 功能开关
            'debug_mode': False,
            'maintenance_mode': False,
            'upload_max_size': 10,  # MB
            'concurrent_limit': 100
        }

    def init_default_configs(self):
        """初始化默认配置"""
        default_configs = self.get_default_configs()
        
        # 分类定义
        categories = {
            'basic': ['system_name', 'system_logo', 'system_favicon', 'icp_number', 'copyright', 
                     'system_version', 'default_language', 'timezone', 'date_format', 'time_format'],
            'security': ['login_max_attempts', 'login_lockout_minutes', 'captcha_enabled', 'captcha_type',
                        'session_timeout_minutes', 'single_session', 'password_min_length',
                        'password_require_upper', 'password_require_lower', 'password_require_number',
                        'password_require_special', 'password_expiry_days', 'password_history_count',
                        'ip_whitelist_enabled', 'ip_whitelist'],
            'log': ['log_retention_days', 'log_level', 'audit_log_enabled'],
            'ai': ['robot_name', 'robot_avatar', 'welcome_message', 'fallback_message',
                  'human_transfer_keywords', 'human_service_start', 'human_service_end',
                  'queue_message', 'satisfaction_enabled'],
            'data': ['backup_enabled', 'backup_frequency', 'backup_retention_days', 'data_retention_days'],
            'notification': ['smtp_server', 'smtp_port', 'smtp_username', 'smtp_password', 
                            'smtp_use_tls', 'notify_email'],
            'advanced': ['debug_mode', 'maintenance_mode', 'upload_max_size', 'concurrent_limit']
        }

        # 类型定义
        types = {
            'system_name': 'string',
            'system_logo': 'string',
            'system_favicon': 'string',
            'icp_number': 'string',
            'copyright': 'string',
            'system_version': 'string',
            'default_language': 'string',
            'timezone': 'string',
            'date_format': 'string',
            'time_format': 'string',
            'login_max_attempts': 'number',
            'login_lockout_minutes': 'number',
            'captcha_enabled': 'boolean',
            'captcha_type': 'string',
            'session_timeout_minutes': 'number',
            'single_session': 'boolean',
            'password_min_length': 'number',
            'password_require_upper': 'boolean',
            'password_require_lower': 'boolean',
            'password_require_number': 'boolean',
            'password_require_special': 'boolean',
            'password_expiry_days': 'number',
            'password_history_count': 'number',
            'ip_whitelist_enabled': 'boolean',
            'ip_whitelist': 'string',
            'log_retention_days': 'number',
            'log_level': 'string',
            'audit_log_enabled': 'boolean',
            'robot_name': 'string',
            'robot_avatar': 'string',
            'welcome_message': 'string',
            'fallback_message': 'string',
            'human_transfer_keywords': 'string',
            'human_service_start': 'string',
            'human_service_end': 'string',
            'queue_message': 'string',
            'satisfaction_enabled': 'boolean',
            'backup_enabled': 'boolean',
            'backup_frequency': 'string',
            'backup_retention_days': 'number',
            'data_retention_days': 'number',
            'smtp_server': 'string',
            'smtp_port': 'number',
            'smtp_username': 'string',
            'smtp_password': 'string',
            'smtp_use_tls': 'boolean',
            'notify_email': 'string',
            'debug_mode': 'boolean',
            'maintenance_mode': 'boolean',
            'upload_max_size': 'number',
            'concurrent_limit': 'number'
        }

        # 创建配置
        for category, keys in categories.items():
            for key in keys:
                if key in default_configs:
                    existing = SystemConfig.query.filter_by(config_key=key).first()
                    if not existing:
                        config = SystemConfig(
                            category=category,
                            config_key=key,
                            config_type=types.get(key, 'string'),
                            description=self._get_description(key)
                        )
                        config.set_typed_value(default_configs[key])
                        db.session.add(config)
        
        db.session.commit()

    def _get_description(self, key):
        """获取配置描述"""
        descriptions = {
            'system_name': '系统名称',
            'system_logo': '系统Logo URL',
            'system_favicon': '浏览器图标',
            'icp_number': 'ICP备案号',
            'copyright': '版权信息',
            'system_version': '系统版本',
            'default_language': '默认语言',
            'timezone': '时区设置',
            'date_format': '日期格式',
            'time_format': '时间格式',
            'login_max_attempts': '最大登录尝试次数',
            'login_lockout_minutes': '登录锁定时间(分钟)',
            'captcha_enabled': '启用验证码',
            'captcha_type': '验证码类型',
            'session_timeout_minutes': '会话超时时间(分钟)',
            'single_session': '单点登录',
            'password_min_length': '密码最小长度',
            'password_require_upper': '需要大写字母',
            'password_require_lower': '需要小写字母',
            'password_require_number': '需要数字',
            'password_require_special': '需要特殊字符',
            'password_expiry_days': '密码有效期(天)',
            'password_history_count': '历史密码不能重复次数',
            'ip_whitelist_enabled': '启用IP白名单',
            'ip_whitelist': 'IP白名单列表',
            'log_retention_days': '日志保留天数',
            'log_level': '日志级别',
            'audit_log_enabled': '启用审计日志',
            'robot_name': '机器人名称',
            'robot_avatar': '机器人头像',
            'welcome_message': '欢迎语',
            'fallback_message': '兜底回复',
            'human_transfer_keywords': '转人工关键词',
            'human_service_start': '人工服务开始时间',
            'human_service_end': '人工服务结束时间',
            'queue_message': '排队提示语',
            'satisfaction_enabled': '启用满意度评价',
            'backup_enabled': '启用自动备份',
            'backup_frequency': '备份频率',
            'backup_retention_days': '备份保留天数',
            'data_retention_days': '数据保留天数',
            'smtp_server': 'SMTP服务器',
            'smtp_port': 'SMTP端口',
            'smtp_username': 'SMTP用户名',
            'smtp_password': 'SMTP密码',
            'smtp_use_tls': '启用TLS加密',
            'notify_email': '通知邮箱',
            'debug_mode': '调试模式',
            'maintenance_mode': '维护模式',
            'upload_max_size': '上传文件大小限制(MB)',
            'concurrent_limit': '并发限制'
        }
        return descriptions.get(key, key)

    # =====================================
    # 登录日志管理
    # =====================================

    def get_login_logs(self, page=1, per_page=20, username=None, status=None, start_date=None, end_date=None, request_id=None):
        """获取登录日志"""
        query = LoginLog.query

        if username and len(username.strip()) >= 2:
            query = query.filter(LoginLog.username.ilike(f"%{username.strip()}%"))
        if status:
            query = query.filter_by(status=status)
        if request_id:
            query = query.filter_by(request_id=request_id)
        if start_date:
            query = query.filter(LoginLog.login_time >= start_date)
        if end_date:
            query = query.filter(LoginLog.login_time <= end_date)

        pagination = query.order_by(LoginLog.login_time.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )

        return {
            'items': [log.to_dict() for log in pagination.items],
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        }

    def get_login_stats(self, days=7):
        """获取登录统计"""
        since_date = datetime.utcnow() - timedelta(days=days)
        
        # 每日登录统计
        daily_stats = db.session.query(
            func.date(LoginLog.login_time).label('date'),
            func.count(LoginLog.id).label('total'),
            func.sum(func.case([(LoginLog.status == 'success', 1)], else_=0)).label('success'),
            func.sum(func.case([(LoginLog.status == 'failed', 1)], else_=0)).label('failed')
        ).filter(LoginLog.login_time >= since_date)\
         .group_by('date')\
         .order_by('date').all()

        # 失败原因统计
        failure_reasons = db.session.query(
            LoginLog.fail_reason,
            func.count(LoginLog.id).label('count')
        ).filter(
            LoginLog.login_time >= since_date,
            LoginLog.status == 'failed'
        ).group_by(LoginLog.fail_reason).all()

        return {
            'daily': [{
                'date': str(d[0]),
                'total': d[1],
                'success': d[2] or 0,
                'failed': d[3] or 0
            } for d in daily_stats],
            'failure_reasons': [{'reason': r[0] or '未知', 'count': r[1]} for r in failure_reasons]
        }

    # =====================================
    # 操作日志管理
    # =====================================

    def get_operation_logs(self, page=1, per_page=20, operator=None, module=None, action=None, start_date=None, end_date=None, request_id=None):
        """获取操作日志"""
        query = OperationLog.query

        if operator and len(operator.strip()) >= 2:
            query = query.filter(OperationLog.operator.ilike(f"%{operator.strip()}%"))
        if module:
            query = query.filter_by(module=module)
        if action:
            query = query.filter_by(action=action)
        if request_id:
            query = query.filter_by(request_id=request_id)
        if start_date:
            query = query.filter(OperationLog.operation_time >= start_date)
        if end_date:
            query = query.filter(OperationLog.operation_time <= end_date)

        pagination = query.order_by(OperationLog.operation_time.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )

        return {
            'items': [log.to_dict() for log in pagination.items],
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        }

    def get_operation_modules(self):
        """获取所有操作模块"""
        modules = db.session.query(OperationLog.module).distinct().all()
        return [m[0] for m in modules if m[0]]

    def get_operation_actions(self, module=None):
        """获取操作类型"""
        query = db.session.query(OperationLog.action).distinct()
        if module:
            query = query.filter_by(module=module)
        actions = query.all()
        return [a[0] for a in actions if a[0]]

    def cleanup_old_logs(self, days=30):
        """清理旧日志"""
        cutoff_date = datetime.utcnow() - timedelta(days=days)
        
        # 删除登录日志
        deleted_login = LoginLog.query.filter(LoginLog.login_time < cutoff_date).delete()
        
        # 删除操作日志
        deleted_operation = OperationLog.query.filter(OperationLog.operation_time < cutoff_date).delete()
        
        db.session.commit()
        return {
            'deleted_login': deleted_login,
            'deleted_operation': deleted_operation
        }

    # =====================================
    # 系统状态
    # =====================================

    def get_system_status(self):
        """获取系统状态"""
        import platform
        import os
        
        # 获取系统信息
        system_info = {
            'system': platform.system(),
            'release': platform.release(),
            'version': platform.version(),
            'machine': platform.machine(),
            'processor': platform.processor(),
            'python_version': platform.python_version()
        }

        # 获取运行时间
        import time
        boot_time = None
        if os.path.exists('/proc/uptime'):
            with open('/proc/uptime', 'r') as f:
                uptime_seconds = float(f.readline().split()[0])
                boot_time = datetime.now() - timedelta(seconds=uptime_seconds)

        # 获取进程信息
        try:
            import psutil
            process = psutil.Process(os.getpid())
            memory_info = process.memory_info()
            
            process_info = {
                'pid': process.pid,
                'memory_rss': memory_info.rss / 1024 / 1024,  # MB
                'memory_vms': memory_info.vms / 1024 / 1024,  # MB
                'cpu_percent': process.cpu_percent(interval=0.1),
                'threads': process.num_threads(),
                'connections': len(process.connections())
            }
        except:
            process_info = {
                'pid': os.getpid(),
                'memory_rss': 0,
                'memory_vms': 0,
                'cpu_percent': 0,
                'threads': 0,
                'connections': 0
            }
        
        return {
            'system': system_info,
            'boot_time': boot_time.isoformat() if boot_time else None,
            'process': process_info,
            'database': {
                'status': 'ok',
                'connections': 5  # 简化处理
            },
            'cache': {
                'status': 'ok',
                'hits': 0,
                'misses': 0
            }
        }