from flask import Blueprint, request, g, current_app
from flasgger import swag_from
from models.knowledge_base import KnowledgeBase
from services.knowledge_service import KnowledgeService
from middleware.auth import require_admin
from extensions import db

# 蓝图定义
bp = Blueprint("admin_knowledge", __name__, url_prefix="/api/admin/knowledge")

knowledge_service = KnowledgeService()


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
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))

        result = knowledge_service.get_knowledge_list(
            tenant_id=tenant_id,
            category=category,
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
        success = knowledge_service.delete_knowledge(knowledge_id)

        if not success:
            return error("knowledge_not_found", 404)

        return success({"deleted": True})

    except Exception as e:
        current_app.logger.error(f"删除知识失败: {str(e)}")
        return error("delete_knowledge_failed", 500)


# ===================================
# 7. 搜索知识库（供AI调用）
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

        results = knowledge_service.search(
            tenant_id=tenant_id,
            query=query,
            top_k=top_k
        )

        return success({
            "query": query,
            "results": results
        })

    except Exception as e:
        current_app.logger.error(f"搜索知识库失败: {str(e)}")
        return error("search_knowledge_failed", 500)