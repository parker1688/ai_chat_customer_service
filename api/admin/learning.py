"""
学习系统管理API
提供学习状态监控、样本管理、优化建议审核等功能
"""
from flask import Blueprint, request, g, current_app, jsonify
from flasgger import swag_from
from middleware.auth import require_admin
from services.learning_service import LearningService
from models.learning_sample import LearningSample
from models.learning_task import LearningTask
from datetime import datetime, timedelta
from sqlalchemy import func

bp = Blueprint("admin_learning", __name__, url_prefix="/api/admin/learning")
learning_service = LearningService()


def success(data=None):
    return {
        "code": 0,
        "message": "success",
        "data": data or {}
    }


def error(message, code=400):
    return {
        "code": code,
        "message": message
    }


@bp.route("/status", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取学习系统状态"
})
def get_learning_status():
    """获取学习系统整体状态"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        
        if tenant_id:
            # 获取指定租户的学习状态
            status = learning_service.get_learning_status(tenant_id)
            return success(status)
        else:
            # 获取所有租户的汇总状态
            from models.tenant import Tenant
            tenants = Tenant.query.filter_by(status=1).all()
            
            total_samples = 0
            total_pending = 0
            total_optimized = 0
            total_applied = 0
            
            for tenant in tenants:
                status = learning_service.get_learning_status(tenant.id)
                total_samples += status.get('today_samples', 0)
                total_pending += status.get('pending_samples', 0)
                total_optimized += status.get('optimized_count', 0)
                total_applied += status.get('applied_count', 0)
            
            return success({
                'total_tenants': len(tenants),
                'total_samples': total_samples,
                'total_pending': total_pending,
                'total_optimized': total_optimized,
                'total_applied': total_applied,
                'timestamp': datetime.utcnow().isoformat()
            })
    except Exception as e:
        current_app.logger.error(f"获取学习状态失败: {str(e)}")
        return error("get_learning_status_failed", 500)


@bp.route("/samples", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取学习样本列表"
})
def get_samples():
    """获取学习样本列表"""
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        tenant_id = request.args.get("tenant_id", type=int)
        status = request.args.get("status")  # pending, optimized, applied, rejected
        source = request.args.get("source")  # ai, human, knowledge
        min_rating = request.args.get("min_rating", type=float)
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")

        query = LearningSample.query

        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        if status:
            query = query.filter_by(status=status)
        if source:
            query = query.filter_by(source=source)
        if min_rating is not None:
            query = query.filter(LearningSample.user_rating >= min_rating)
        if start_date:
            query = query.filter(LearningSample.created_at >= datetime.fromisoformat(start_date))
        if end_date:
            query = query.filter(LearningSample.created_at <= datetime.fromisoformat(end_date))

        pagination = query.order_by(LearningSample.created_at.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )

        # 增强返回数据，添加租户名称
        items = []
        for sample in pagination.items:
            item_dict = sample.to_dict()
            if sample.tenant:
                item_dict['tenant_name'] = sample.tenant.platform_name
            items.append(item_dict)

        return success({
            'items': items,
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        })
    except Exception as e:
        current_app.logger.error(f"获取学习样本失败: {str(e)}")
        return error("get_samples_failed", 500)


@bp.route("/optimizations", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取优化建议列表"
})
def get_optimizations():
    """获取优化建议列表（已优化的样本）"""
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        tenant_id = request.args.get("tenant_id", type=int)
        status = request.args.get("status", "pending")  # pending, approved, rejected

        query = LearningSample.query.filter(
            LearningSample.status.in_(['optimized', 'applied', 'rejected'])
        )

        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        if status:
            if status == 'pending':
                query = query.filter(LearningSample.status == 'optimized')
            else:
                query = query.filter_by(status=status)

        pagination = query.order_by(LearningSample.optimized_at.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )

        items = []
        for sample in pagination.items:
            item_dict = sample.to_dict()
            if sample.tenant:
                item_dict['tenant_name'] = sample.tenant.platform_name
            items.append(item_dict)

        return success({
            'items': items,
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        })
    except Exception as e:
        current_app.logger.error(f"获取优化建议失败: {str(e)}")
        return error("get_optimizations_failed", 500)


@bp.route("/apply/<int:sample_id>", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "应用优化建议"
})
def apply_optimization(sample_id):
    """应用优化建议到知识库"""
    try:
        sample = LearningSample.query.get(sample_id)
        if not sample:
            return error("sample_not_found", 404)

        if sample.status not in ['optimized', 'pending']:
            return error("invalid_status", 400)

        # 应用到知识库
        kb = sample.apply_to_knowledge_base(created_by=g.admin_id)
        
        if not kb:
            return error("apply_failed", 500)

        return success({
            'sample_id': sample.id,
            'knowledge_id': kb.id,
            'status': 'applied'
        })
    except Exception as e:
        current_app.logger.error(f"应用优化失败: {str(e)}")
        return error("apply_optimization_failed", 500)


@bp.route("/reject/<int:sample_id>", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "拒绝优化建议"
})
def reject_optimization(sample_id):
    """拒绝优化建议"""
    try:
        data = request.json or {}
        sample = LearningSample.query.get(sample_id)
        if not sample:
            return error("sample_not_found", 404)

        if sample.status != 'optimized':
            return error("invalid_status", 400)

        sample.status = 'rejected'
        sample.reviewed_by = g.admin_id
        sample.reviewed_at = datetime.utcnow()
        sample.review_comment = data.get('comment', '')
        
        from extensions import db
        db.session.commit()

        return success({
            'sample_id': sample.id,
            'status': 'rejected'
        })
    except Exception as e:
        current_app.logger.error(f"拒绝优化失败: {str(e)}")
        return error("reject_optimization_failed", 500)


@bp.route("/trigger", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "手动触发学习"
})
def trigger_learning():
    """手动触发学习任务"""
    try:
        data = request.json or {}
        tenant_id = data.get("tenant_id")
        force = data.get("force", False)

        if tenant_id:
            # 异步触发指定租户的学习
            result = learning_service.trigger_learning_async(tenant_id, force)
        else:
            # 使用新增的简单版本（触发所有租户的学习）
            from services.learning_service import run_learning
            run_learning()
            result = {"message": "learning triggered", "tenant_id": "all"}

        return success(result)
    except Exception as e:
        current_app.logger.error(f"触发学习失败: {str(e)}")
        return error("trigger_learning_failed", 500)


@bp.route("/report", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取学习报告"
})
def get_learning_report():
    """获取学习报告"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        days = int(request.args.get("days", 7))

        if tenant_id:
            # 获取指定租户的报告
            report = learning_service.get_learning_report(tenant_id, days)
            return success(report)
        else:
            # 使用新增的简单版本（获取所有租户的汇总报告）
            from services.learning_service import get_report
            report = get_report()
            return success(report)
    except Exception as e:
        current_app.logger.error(f"获取学习报告失败: {str(e)}")
        return error("get_learning_report_failed", 500)