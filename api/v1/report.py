# -*- coding: utf-8 -*-
"""
报告接口 - 运营级别
"""
from flask import Blueprint, request, jsonify, g
from flasgger import swag_from
from datetime import datetime, timedelta

from middleware.auth import require_auth
from services.learning_service import LearningService
from services.chat_service import ChatService
from core.monitor import metrics_collector

bp = Blueprint('report', __name__, url_prefix='/api/v1/report')
learning_service = LearningService()
chat_service = ChatService()


def success(data=None):
    return jsonify({
        'code': 0,
        'message': 'success',
        'data': data or {}
    })


def error(message, code=400):
    return jsonify({
        'code': code,
        'message': message
    }), code


@bp.route('/learning/status', methods=['GET'])
@require_auth
@swag_from({
    'tags': ['Report'],
    'summary': '获取学习状态',
    'responses': {
        200: {
            'description': '学习状态',
            'examples': {
                'application/json': {
                    'code': 0,
                    'data': {
                        'status': 'idle',
                        'pending_samples': 150,
                        'today_samples': 45,
                        'avg_rating': 4.2
                    }
                }
            }
        }
    }
})
def get_learning_status():
    """获取学习状态"""
    try:
        tenant_id = g.tenant_id
        status = learning_service.get_learning_status(tenant_id)
        return success(status)
    except Exception as e:
        return error(str(e), 500)


@bp.route('/learning/report', methods=['GET'])
@require_auth
@swag_from({
    'tags': ['Report'],
    'summary': '获取学习报告'
})
def get_learning_report():
    """获取学习报告"""
    try:
        tenant_id = g.tenant_id
        days = request.args.get('days', 7, type=int)

        if days not in [1, 7, 30, 90]:
            return error('days must be 1, 7, 30, or 90', 400)

        report = learning_service.get_learning_report(tenant_id, days)
        return success(report)
    except Exception as e:
        return error(str(e), 500)


@bp.route('/learning/metrics', methods=['GET'])
@require_auth
@swag_from({
    'tags': ['Report'],
    'summary': '获取实时学习指标'
})
def get_realtime_metrics():
    """获取实时学习指标"""
    try:
        tenant_id = g.tenant_id
        metrics = learning_service.get_realtime_metrics(tenant_id)
        return success(metrics)
    except Exception as e:
        return error(str(e), 500)


@bp.route('/learning/trigger', methods=['POST'])
@require_auth
@swag_from({
    'tags': ['Report'],
    'summary': '手动触发学习'
})
def trigger_learning():
    """手动触发学习"""
    try:
        tenant_id = g.tenant_id
        data = request.get_json() or {}
        force = data.get('force', False)

        result = learning_service.trigger_learning_async(tenant_id, force)

        if result.get('status') == 'already_running':
            return success({
                'message': 'Learning already in progress',
                'task': result
            })

        return success({
            'message': 'Learning triggered',
            'task_id': result.get('task_id')
        })
    except Exception as e:
        return error(str(e), 500)


@bp.route('/learning/settings', methods=['GET'])
@require_auth
@swag_from({
    'tags': ['Report'],
    'summary': '获取学习设置'
})
def get_learning_settings():
    """获取学习设置"""
    try:
        tenant_id = g.tenant_id
        settings = learning_service.get_tenant_settings(tenant_id)
        return success(settings)
    except Exception as e:
        return error(str(e), 500)


@bp.route('/learning/settings', methods=['PUT'])
@require_auth
@swag_from({
    'tags': ['Report'],
    'summary': '更新学习设置'
})
def update_learning_settings():
    """更新学习设置"""
    try:
        tenant_id = g.tenant_id
        data = request.get_json() or {}

        # 验证参数
        if 'auto_learn' in data and not isinstance(data['auto_learn'], bool):
            return error('auto_learn must be boolean', 400)

        if 'sample_threshold' in data and (data['sample_threshold'] < 10 or data['sample_threshold'] > 1000):
            return error('sample_threshold must be between 10 and 1000', 400)

        success = learning_service.update_tenant_settings(tenant_id, data)

        if success:
            return success({'message': 'Settings updated'})
        else:
            return error('Failed to update settings', 500)
    except Exception as e:
        return error(str(e), 500)


@bp.route('/circuit-breaker/status', methods=['GET'])
@require_auth
@swag_from({
    'tags': ['Report'],
    'summary': '获取熔断器状态'
})
def get_circuit_breaker_status():
    """获取熔断器状态"""
    try:
        tenant_id = g.tenant_id
        status = chat_service.get_circuit_breaker_status(tenant_id)
        return success(status)
    except Exception as e:
        return error(str(e), 500)


@bp.route('/circuit-breaker/reset', methods=['POST'])
@require_auth
@swag_from({
    'tags': ['Report'],
    'summary': '重置熔断器'
})
def reset_circuit_breaker():
    """重置熔断器"""
    try:
        tenant_id = g.tenant_id
        data = request.get_json() or {}
        provider = data.get('provider')

        chat_service.reset_circuit_breaker(tenant_id, provider)
        return success({'message': 'Circuit breaker reset'})
    except Exception as e:
        return error(str(e), 500)


@bp.route('/quality/dashboard', methods=['GET'])
@require_auth
@swag_from({
    'tags': ['Report'],
    'summary': '获取质量看板数据'
})
def get_quality_dashboard():
    """获取质量看板数据"""
    try:
        tenant_id = g.tenant_id
        days = request.args.get('days', 7, type=int)

        # 获取学习报告
        learning_report = learning_service.get_learning_report(tenant_id, days)

        # 获取实时指标
        realtime_metrics = learning_service.get_realtime_metrics(tenant_id)

        # 获取熔断器状态
        breaker_status = chat_service.get_circuit_breaker_status(tenant_id)

        # 组合数据
        dashboard = {
            'summary': {
                'total_samples': learning_report.get('total_samples', 0),
                'avg_rating': learning_report.get('avg_rating', 0),
                'optimization_rate': learning_report.get('optimization_rate', 0),
                'pending_samples': realtime_metrics.get('pending_samples', 0)
            },
            'trends': learning_report.get('trends', []),
            'issues': learning_report.get('top_issues', []),
            'realtime': realtime_metrics,
            'circuit_breakers': breaker_status,
            'generated_at': datetime.utcnow().isoformat()
        }

        return success(dashboard)
    except Exception as e:
        return error(str(e), 500)