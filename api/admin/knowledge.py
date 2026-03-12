# /Users/parker/ai_chat_customer_service/api/admin/knowledge.py
"""
知识库管理 API
支持知识的增删改查、批量导入、审核等功能
"""
from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from models.knowledge_base import KnowledgeBase
from models.knowledge_history import KnowledgeHistory
from services.knowledge_service import KnowledgeService
from middleware.auth import require_admin
from extensions import db
from sqlalchemy import desc, func
from datetime import datetime, timedelta

# 注意：工具类在函数内延迟导入，避免启动时依赖问题
# from utils.excel_parser import ExcelParser
# from utils.txt_parser import TxtParser

# 蓝图定义
bp = Blueprint("admin_knowledge", __name__, url_prefix="/api/admin/knowledge")

knowledge_service = KnowledgeService()


def success(data=None):
    """成功响应"""
    return {
        "code": 0,
        "message": "success",
        "data": data or {}
    }


def error(message, code=400):
    """错误响应"""
    return {
        "code": code,
        "message": message
    }


# ===================================
# 1. 获取知识库列表
# ===================================
@bp.route("", methods=["GET"])
@require_admin
def list_knowledge():
    """
    获取知识库列表
    支持按租户、分类筛选和分页
    """
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        category = request.args.get("category")
        status = request.args.get("status")  # pending, active
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))

        result = knowledge_service.get_knowledge_list(
            tenant_id=tenant_id,
            category=category,
            status=status,
            page=page,
            per_page=per_page
        )

        return success(result)

    except Exception as e:
        current_app.logger.error(f"获取知识库列表失败: {str(e)}")
        return error("get_knowledge_failed", 500)


# ===================================
# 2. 获取知识分类列表
# ===================================
@bp.route("/categories", methods=["GET"])
@require_admin
def get_categories():
    """
    获取所有知识分类
    """
    try:
        # 预定义分类（也可从数据库中动态获取）
        categories = [
            {"value": "recharge", "label": "充值"},
            {"value": "withdraw", "label": "提现"},
            {"value": "activity", "label": "活动"},
            {"value": "game_rules", "label": "游戏规则"},
            {"value": "binding", "label": "信息绑定"},
            {"value": "security", "label": "账号安全"},
            {"value": "other", "label": "其他"}
        ]
        return success(categories)
    except Exception as e:
        current_app.logger.error(f"获取分类列表失败: {str(e)}")
        return error("get_categories_failed", 500)


# ===================================
# 3. 创建知识条目
# ===================================
@bp.route("", methods=["POST"])
@require_admin
def create_knowledge():
    """
    创建知识条目
    必填字段：tenant_id, category, response
    可选字段：keywords, title, content, is_active
    """
    try:
        data = request.json or {}

        # 验证必填字段
        required_fields = ["tenant_id", "category", "response"]
        for field in required_fields:
            if field not in data:
                return error(f"missing required field: {field}", 400)

        knowledge = knowledge_service.create_knowledge(
            data=data,
            created_by=g.admin_id
        )

        return success(knowledge.to_dict())

    except Exception as e:
        current_app.logger.error(f"创建知识失败: {str(e)}")
        return error("create_knowledge_failed", 500)


# ===================================
# 4. 获取知识详情
# ===================================
@bp.route("/<int:knowledge_id>", methods=["GET"])
@require_admin
def get_knowledge(knowledge_id):
    """
    获取知识详情
    """
    try:
        knowledge = KnowledgeBase.query.get(knowledge_id)

        if not knowledge:
            return error("knowledge_not_found", 404)

        return success(knowledge.to_dict())

    except Exception as e:
        current_app.logger.error(f"获取知识详情失败: {str(e)}")
        return error("get_knowledge_failed", 500)


# ===================================
# 5. 更新知识条目
# ===================================
@bp.route("/<int:knowledge_id>", methods=["PUT"])
@require_admin
def update_knowledge(knowledge_id):
    """
    更新知识条目
    可更新字段：category, keywords, response, title, content, is_active
    """
    try:
        data = request.json or {}

        # 获取原知识用于历史记录
        old_knowledge = KnowledgeBase.query.get(knowledge_id)
        if not old_knowledge:
            return error("knowledge_not_found", 404)

        # 添加修改人信息
        data['changed_by'] = g.admin_id

        knowledge = knowledge_service.update_knowledge(knowledge_id, data)

        if not knowledge:
            return error("knowledge_not_found", 404)

        return success(knowledge.to_dict())

    except Exception as e:
        current_app.logger.error(f"更新知识失败: {str(e)}")
        return error("update_knowledge_failed", 500)


# ===================================
# 6. 删除知识条目
# ===================================
@bp.route("/<int:knowledge_id>", methods=["DELETE"])
@require_admin
def delete_knowledge(knowledge_id):
    """
    删除知识条目
    """
    try:
        deleted = knowledge_service.delete_knowledge(knowledge_id)

        if not deleted:
            return error("knowledge_not_found", 404)

        return success({"deleted": True})

    except Exception as e:
        current_app.logger.error(f"删除知识失败: {str(e)}")
        return error("delete_knowledge_failed", 500)


# ===================================
# 7. 获取知识历史版本
# ===================================
@bp.route("/<int:knowledge_id>/history", methods=["GET"])
@require_admin
def get_knowledge_history(knowledge_id):
    """
    获取知识历史版本
    """
    try:
        # 检查知识是否存在
        knowledge = KnowledgeBase.query.get(knowledge_id)
        if not knowledge:
            return error("knowledge_not_found", 404)

        # 获取历史记录
        histories = KnowledgeHistory.query\
            .filter_by(knowledge_id=knowledge_id)\
            .order_by(desc(KnowledgeHistory.version))\
            .all()

        result = []
        for h in histories:
            # 安全地获取修改人名称
            changer_name = 'system'
            if h.changer:
                changer_name = h.changer.username
            elif h.changed_by:
                from models.admin import Admin
                admin = Admin.query.get(h.changed_by)
                if admin:
                    changer_name = admin.username
            
            result.append({
                "id": h.id,
                "version": h.version,
                "content": h.content or '',
                "response": h.response,
                "category": h.category,
                "keywords": h.keywords,
                "changed_by": h.changed_by,
                "changed_by_name": changer_name,
                "change_type": h.change_type,
                "change_description": h.change_description or '',
                "created_at": h.created_at.isoformat() if h.created_at else None
            })

        return success(result)

    except Exception as e:
        current_app.logger.error(f"获取知识历史失败: {str(e)}", exc_info=True)
        return error("get_history_failed", 500)


# ===================================
# 8. 获取知识统计
# ===================================
@bp.route("/<int:knowledge_id>/stats", methods=["GET"])
@require_admin
def get_knowledge_stats(knowledge_id):
    """
    获取知识统计信息
    """
    try:
        # 检查知识是否存在
        knowledge = KnowledgeBase.query.get(knowledge_id)
        if not knowledge:
            return error("knowledge_not_found", 404)

        # 获取使用次数
        usage_count = knowledge.use_count or 0

        return success({
            "usage_count": usage_count,
            "avg_rating": 0,
            "recent_conversations": [],
            "last_used": knowledge.last_used.isoformat() if knowledge.last_used else None,
            "created_at": knowledge.created_at.isoformat() if knowledge.created_at else None,
            "updated_at": knowledge.updated_at.isoformat() if knowledge.updated_at else None
        })

    except Exception as e:
        current_app.logger.error(f"获取知识统计失败: {str(e)}")
        return error("get_stats_failed", 500)


# ===================================
# 9. 搜索知识库（供AI调用）
# ===================================
@bp.route("/search", methods=["GET", "POST"])
def search_knowledge():
    """
    搜索知识库（供AI模块调用）
    支持向量搜索和关键词搜索
    """
    try:
        # 支持 GET 和 POST 两种方式
        if request.method == "POST":
            data = request.json or {}
            tenant_id = data.get("tenant_id")
            query = data.get("query")
            top_k = data.get("top_k", 5)
        else:
            tenant_id = request.args.get("tenant_id", type=int)
            query = request.args.get("query")
            top_k = int(request.args.get("top_k", 5))

        if not tenant_id or not query:
            return error("tenant_id and query are required", 400)

        # 简单关键词搜索（暂时不用向量）
        search_pattern = f"%{query}%"
        results = KnowledgeBase.query.filter(
            KnowledgeBase.tenant_id == tenant_id,
            KnowledgeBase.is_active == True,
            db.or_(
                KnowledgeBase.content.ilike(search_pattern),
                KnowledgeBase.response.ilike(search_pattern),
                KnowledgeBase.keywords.ilike(search_pattern)
            )
        ).limit(top_k).all()

        return success({
            "query": query,
            "results": [k.to_dict() for k in results]
        })

    except Exception as e:
        current_app.logger.error(f"搜索知识库失败: {str(e)}")
        return error("search_knowledge_failed", 500)


# ===================================
# 10. 批量导入知识（优化版）
# ===================================
@bp.route("/import", methods=["POST"])
@require_admin
def import_knowledge():
    """
    批量导入知识条目
    支持 Excel 和 TXT 格式
    """
    try:
        # 延迟导入工具类，避免启动时依赖问题
        from utils.excel_parser import ExcelParser
        from utils.txt_parser import TxtParser
        
        # 检查是否有文件上传
        if 'file' not in request.files:
            return error("请上传文件", 400)
        
        file = request.files['file']
        if file.filename == '':
            return error("请选择文件", 400)
        
        # 获取租户ID（必填）
        tenant_id = request.form.get('tenant_id', type=int)
        if not tenant_id:
            return error("tenant_id is required", 400)
        
        # 读取文件内容
        file_content = file.read()
        filename = file.filename.lower()
        
        # 根据文件类型解析
        items = []
        if filename.endswith(('.xlsx', '.xls', '.csv')):
            items = ExcelParser.parse_excel(file_content, filename)
        elif filename.endswith('.txt'):
            # TXT文件需要解码
            try:
                text_content = file_content.decode('utf-8')
            except UnicodeDecodeError:
                text_content = file_content.decode('gbk', errors='ignore')
            items = TxtParser.parse_txt(text_content)
        else:
            return error("不支持的文件格式，请上传 Excel 或 TXT 文件", 400)
        
        if not items:
            return error("文件中没有有效的知识条目", 400)
        
        # 添加租户ID
        for item in items:
            item['tenant_id'] = tenant_id
        
        # 批量创建
        result = knowledge_service.batch_create_knowledge(
            items=items,
            created_by=g.admin_id
        )
        
        return success({
            'success_count': result['success'],
            'fail_count': result['fail'],
            'fail_details': result['fail_details']
        })
        
    except ImportError as e:
        current_app.logger.error(f"导入工具类失败: {str(e)}")
        return error("请先安装 pandas: pip install pandas openpyxl xlrd", 500)
    except Exception as e:
        current_app.logger.error(f"批量导入失败: {str(e)}", exc_info=True)
        return error("import_failed", 500)


# ===================================
# 11. 下载导入模板
# ===================================
@bp.route("/import/template", methods=["GET"])
@require_admin
def download_template():
    """
    下载导入模板
    支持 Excel 和 TXT 格式
    """
    try:
        # 延迟导入工具类
        from utils.excel_parser import ExcelParser
        from utils.txt_parser import TxtParser
        
        format = request.args.get('format', 'excel')
        
        if format == 'excel':
            content = ExcelParser.generate_template()
            filename = 'knowledge_import_template.xlsx'
            mimetype = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        else:
            content = TxtParser.generate_template().encode('utf-8')
            filename = 'knowledge_import_template.txt'
            mimetype = 'text/plain'
        
        from flask import make_response
        response = make_response(content)
        response.headers['Content-Type'] = mimetype
        response.headers['Content-Disposition'] = f'attachment; filename={filename}'
        
        return response
        
    except ImportError as e:
        current_app.logger.error(f"导入工具类失败: {str(e)}")
        return error("请先安装 pandas: pip install pandas openpyxl xlrd", 500)
    except Exception as e:
        current_app.logger.error(f"下载模板失败: {str(e)}")
        return error("download_template_failed", 500)


# ===================================
# 12. 审核知识
# ===================================
@bp.route("/<int:knowledge_id>/audit", methods=["POST"])
@require_admin
def audit_knowledge(knowledge_id):
    """
    审核知识条目
    审核通过时自动启用（is_active = true）
    """
    try:
        data = request.json or {}
        approved = data.get('approved', True)  # true=通过, false=拒绝
        comment = data.get('comment', '')
        
        knowledge = KnowledgeBase.query.get(knowledge_id)
        if not knowledge:
            return error("knowledge_not_found", 404)
        
        # 调用服务层审核
        success = knowledge_service.audit_knowledge(
            knowledge_id=knowledge_id,
            approved=approved,
            auditor_id=g.admin_id,
            comment=comment
        )
        
        if not success:
            return error("audit_failed", 500)
        
        return success({
            'id': knowledge.id,
            'is_active': knowledge.is_active,
            'status': 'active' if knowledge.is_active else 'rejected'
        })
        
    except Exception as e:
        current_app.logger.error(f"审核失败: {str(e)}")
        return error("audit_failed", 500)