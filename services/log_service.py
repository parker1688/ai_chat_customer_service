"""
日志服务
处理登录日志和操作日志
"""
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from flask import request, g, current_app
from user_agents import parse
from sqlalchemy import func, text

from extensions import db
from models.operation_log import LoginLog, OperationLog


class LogService:
    """日志服务"""
    
    @staticmethod
    def get_client_ip():
        """获取客户端IP"""
        if request.headers.get('X-Forwarded-For'):
            return request.headers.get('X-Forwarded-For').split(',')[0].strip()
        if request.headers.get('X-Real-IP'):
            return request.headers.get('X-Real-IP')
        return request.remote_addr or 'unknown'
    
    @staticmethod
    def parse_user_agent(user_agent_string):
        """解析User-Agent获取设备信息"""
        try:
            user_agent = parse(user_agent_string)
            return {
                'browser': f"{user_agent.browser.family} {user_agent.browser.version_string}",
                'os': f"{user_agent.os.family} {user_agent.os.version_string}",
                'device': user_agent.device.family or 'Unknown'
            }
        except:
            return {
                'browser': 'Unknown',
                'os': 'Unknown',
                'device': 'Unknown'
            }
    
    # ===================================
    # 登录日志
    # ===================================
    
    @classmethod
    def log_login(cls, username, user_type, user_id, status='success', 
                  fail_reason=None, session_id=None, token=None, 
                  ip_address=None, user_agent=None, request_id=None):
        """
        记录登录日志
        
        Args:
            username: 用户名
            user_type: 用户类型 (admin, tenant, agent)
            user_id: 用户ID
            status: 登录状态 (success, failed)
            fail_reason: 失败原因
            session_id: 会话ID
            token: 认证令牌
            ip_address: IP地址（可选，如果不提供则自动获取）
            user_agent: User-Agent字符串（可选，如果不提供则自动获取）
        """
        if ip_address is None:
            ip_address = cls.get_client_ip()
        
        if user_agent is None:
            user_agent_string = request.headers.get('User-Agent', '')
        else:
            user_agent_string = user_agent
        
        ua_info = cls.parse_user_agent(user_agent_string)
        
        try:
            log = LoginLog(
                username=username,
                user_type=user_type,
                user_id=user_id,
                ip_address=ip_address,
                user_agent=user_agent_string,
                device=ua_info['device'],
                browser=ua_info['browser'],
                os=ua_info['os'],
                status=status,
                fail_reason=fail_reason,
                session_id=session_id,
                token=token,
                request_id=request_id or getattr(g, 'request_id', None),
                login_time=datetime.utcnow()
            )

            db.session.add(log)
            db.session.commit()
            return log
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"写入登录日志失败: {str(e)}")
            return None
    
    @classmethod
    def log_logout(cls, username, user_type, user_id, session_id=None):
        """
        记录登出日志（作为操作日志记录）
        """
        return cls.log_operation(
            operator=username,
            operator_type=user_type,
            operator_id=user_id,
            module='auth',
            action='logout',
            description=f'用户 {username} 登出系统',
            ip_address=cls.get_client_ip(),
            user_agent=request.headers.get('User-Agent', '')
        )
    
    @classmethod
    def get_login_logs(cls, page=1, per_page=20, username=None, 
                       status=None, start_date=None, end_date=None, request_id=None):
        """
        获取登录日志列表
        """
        query = LoginLog.query.order_by(LoginLog.login_time.desc())
        
        if username:
            query = query.filter(LoginLog.username.ilike(f'%{username}%'))
        if status:
            query = query.filter_by(status=status)
        if request_id:
            query = query.filter_by(request_id=request_id)
        if start_date:
            query = query.filter(LoginLog.login_time >= start_date)
        if end_date:
            query = query.filter(LoginLog.login_time <= end_date)
        
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        return {
            'items': [log.to_dict() for log in pagination.items],
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        }
    
    @classmethod
    def get_login_stats(cls, days=7):
        """
        获取登录统计
        
        使用原生SQL避免数据库兼容性问题
        """
        from sqlalchemy import func, text
        from datetime import datetime, timedelta
        
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)
        
        # 根据数据库类型选择合适的日期函数
        # PostgreSQL使用DATE(login_time)，MySQL使用DATE(login_time)，SQLite使用DATE(login_time)
        sql = """
        SELECT 
            DATE(login_time) as date,
            COUNT(*) as total,
            SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) as success,
            SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed
        FROM login_log
        WHERE login_time BETWEEN :start_date AND :end_date
        GROUP BY DATE(login_time)
        ORDER BY date
        """
        
        try:
            daily_stats = db.session.execute(
                text(sql),
                {'start_date': start_date, 'end_date': end_date}
            ).fetchall()
            
            daily_result = []
            for row in daily_stats:
                daily_result.append({
                    'date': str(row.date),
                    'total': row.total,
                    'success': row.success or 0,
                    'failed': row.failed or 0
                })
            
            # 失败原因分布
            fail_sql = """
            SELECT 
                fail_reason,
                COUNT(*) as count
            FROM login_log
            WHERE status = 'failed' 
            AND login_time BETWEEN :start_date AND :end_date
            GROUP BY fail_reason
            """
            
            fail_reasons = db.session.execute(
                text(fail_sql),
                {'start_date': start_date, 'end_date': end_date}
            ).fetchall()
            
            fail_result = []
            for row in fail_reasons:
                fail_result.append({
                    'reason': row.fail_reason if row.fail_reason else '未知',
                    'count': row.count
                })
            
            # 如果没有数据，返回空数组
            if not daily_result:
                # 生成最近days天的日期数据
                current_date = start_date.date()
                while current_date <= end_date.date():
                    daily_result.append({
                        'date': str(current_date),
                        'total': 0,
                        'success': 0,
                        'failed': 0
                    })
                    current_date += timedelta(days=1)
            
            return {
                'daily': daily_result,
                'fail_reasons': fail_result
            }
            
        except Exception as e:
            print(f"获取登录统计失败: {e}")
            # 发生错误时返回空数据
            return {
                'daily': [],
                'fail_reasons': []
            }
    
    # ===================================
    # 操作日志
    # ===================================
    
    @classmethod
    def log_operation(cls, operator, operator_type, operator_id,
                      module, action, description=None,
                      resource_type=None, resource_id=None, resource_name=None,
                      detail=None, status='success', error_message=None,
                      ip_address=None, user_agent=None,
                      request_method=None, request_path=None, request_id=None):
        """
        记录操作日志
        """
        if ip_address is None:
            ip_address = cls.get_client_ip()
        if user_agent is None:
            user_agent = request.headers.get('User-Agent', '')
        if request_method is None:
            request_method = request.method
        if request_path is None:
            request_path = request.path
        if request_id is None:
            request_id = getattr(g, 'request_id', None)
        
        try:
            log = OperationLog(
                operator=operator,
                operator_type=operator_type,
                operator_id=operator_id,
                module=module,
                action=action,
                description=description,
                resource_type=resource_type,
                resource_id=resource_id,
                resource_name=resource_name,
                detail=detail,
                status=status,
                error_message=error_message,
                ip_address=ip_address,
                user_agent=user_agent,
                request_method=request_method,
                request_path=request_path,
                request_id=request_id,
                operation_time=datetime.utcnow()
            )

            db.session.add(log)
            db.session.commit()
            return log
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"写入操作日志失败: {str(e)}")
            return None
    
    @classmethod
    def get_operation_logs(cls, page=1, per_page=20, operator=None,
                           module=None, action=None, resource_type=None,
                           status=None, start_date=None, end_date=None, request_id=None):
        """
        获取操作日志列表
        """
        query = OperationLog.query.order_by(OperationLog.operation_time.desc())
        
        if operator:
            query = query.filter(OperationLog.operator.ilike(f'%{operator}%'))
        if module:
            query = query.filter_by(module=module)
        if action:
            query = query.filter_by(action=action)
        if resource_type:
            query = query.filter_by(resource_type=resource_type)
        if status:
            query = query.filter_by(status=status)
        if request_id:
            query = query.filter_by(request_id=request_id)
        if start_date:
            query = query.filter(OperationLog.operation_time >= start_date)
        if end_date:
            query = query.filter(OperationLog.operation_time <= end_date)
        
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        return {
            'items': [log.to_dict() for log in pagination.items],
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        }
    
    @classmethod
    def get_operation_stats(cls, days=7):
        """
        获取操作统计
        """
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)
        
        try:
            # 按模块统计
            module_stats = db.session.query(
                OperationLog.module,
                db.func.count().label('count')
            ).filter(
                OperationLog.operation_time >= start_date,
                OperationLog.operation_time <= end_date
            ).group_by(OperationLog.module).all()
            
            # 按操作类型统计
            action_stats = db.session.query(
                OperationLog.action,
                db.func.count().label('count')
            ).filter(
                OperationLog.operation_time >= start_date,
                OperationLog.operation_time <= end_date
            ).group_by(OperationLog.action).all()
            
            return {
                'by_module': [{'module': m[0], 'count': m[1]} for m in module_stats],
                'by_action': [{'action': a[0], 'count': a[1]} for a in action_stats]
            }
        except Exception as e:
            print(f"获取操作统计失败: {e}")
            return {
                'by_module': [],
                'by_action': []
            }


# 便捷装饰器，用于自动记录操作日志
def log_operation(module, action, resource_type=None):
    """
    操作日志装饰器
    
    用法：
    @log_operation(module='user', action='add', resource_type='user')
    def add_user():
        ...
    """
    def decorator(f):
        def wrapper(*args, **kwargs):
            from flask import g, request
            from functools import wraps
            
            @wraps(f)
            def decorated_function(*args, **kwargs):
                # 执行原函数
                result = f(*args, **kwargs)
                
                try:
                    # 获取操作人信息
                    operator = getattr(g, 'username', 'system')
                    operator_type = getattr(g, 'user_type', 'system')
                    operator_id = getattr(g, 'user_id', 0)
                    
                    # 获取资源信息（可以从结果或参数中提取）
                    resource_id = None
                    resource_name = None
                    if result and isinstance(result, dict):
                        data = result.get('data', {})
                        if data:
                            resource_id = data.get('id')
                            resource_name = data.get('name') or data.get('username')
                    
                    # 记录日志
                    LogService.log_operation(
                        operator=operator,
                        operator_type=operator_type,
                        operator_id=operator_id,
                        module=module,
                        action=action,
                        resource_type=resource_type,
                        resource_id=resource_id,
                        resource_name=resource_name,
                        description=f'{module}模块执行{action}操作'
                    )
                except Exception as e:
                    print(f"记录操作日志失败: {e}")
                
                return result
            
            return decorated_function(*args, **kwargs)
        return wrapper
    return decorator