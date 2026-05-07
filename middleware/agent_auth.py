# middleware/agent_auth.py
"""
客服认证中间件
验证客服token，并将客服信息存入g对象
"""
from functools import wraps
from flask import request, jsonify, g
from core.auth import verify_token
from services.agent_service import AgentService

agent_service = AgentService()

def require_agent(f):
    """
    客服认证中间件装饰器
    验证请求头中的 Authorization: Bearer <token>
    验证成功后，将客服信息存入 g 对象：
        - g.agent_id: 客服ID
        - g.tenant_id: 租户ID
        - g.agent: 客服对象
        - g.user_type: 'agent'
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get('Authorization', '')
        
        if not auth_header.startswith('Bearer '):
            return jsonify({
                "code": 401,
                "message": "missing_token"
            }), 401
        
        token = auth_header[7:]  # 去掉 'Bearer ' 前缀
        
        try:
            # 验证token
            data = verify_token(token)
            
            agent_id = data.get('agent_id')
            tenant_id = data.get('tenant_id')
            
            if not agent_id or data.get('type') != 'agent':
                return jsonify({
                    "code": 401,
                    "message": "invalid_token"
                }), 401
            
            # 获取客服信息
            agent = agent_service.get_agent(agent_id)
            
            if not agent:
                return jsonify({
                    "code": 401,
                    "message": "agent_not_found"
                }), 401
            
            if agent.status == 4:  # 禁用状态
                return jsonify({
                    "code": 403,
                    "message": "agent_disabled"
                }), 403
            
            # 验证租户ID是否匹配
            if agent.tenant_id != tenant_id:
                return jsonify({
                    "code": 401,
                    "message": "tenant_mismatch"
                }), 401
            
            # 将客服信息存入g对象
            g.agent_id = agent_id
            g.tenant_id = tenant_id
            g.agent = agent
            g.user_type = 'agent'
            
        except Exception as e:
            return jsonify({
                "code": 401,
                "message": str(e)
            }), 401
        
        return f(*args, **kwargs)
    
    return decorated