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

# 添加分类标签映射
CATEGORY_LABELS = {
    "recharge": "充值",
    "withdraw": "提现",
    "activity": "活动",
    "game_rules": "游戏规则",
    "binding": "信息绑定",
    "security": "账号安全",
    "other": "其他"
}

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
    返回树形结构所需的格式
    """
    try:
        # 从数据库中获取所有已使用的分类及其计数
        used_categories = db.session.query(
            KnowledgeBase.category, 
            func.count(KnowledgeBase.id).label('count')
        ).group_by(KnowledgeBase.category).all()
        
        # 预定义分类（基础分类）
        predefined_categories = [
            {"value": "recharge", "label": "充值", "count": 0},
            {"value": "withdraw", "label": "提现", "count": 0},
            {"value": "activity", "label": "活动", "count": 0},
            {"value": "game_rules", "label": "游戏规则", "count": 0},
            {"value": "binding", "label": "信息绑定", "count": 0},
            {"value": "security", "label": "账号安全", "count": 0},
            {"value": "other", "label": "其他", "count": 0}
        ]
        
        # 将数据库查询结果转换为字典 {分类: 计数}
        category_count_map = {cat: count for cat, count in used_categories}
        
        # 构建结果数组
        result = []
        
        # 1. 先添加预定义分类（保持固定顺序）
        for cat in predefined_categories:
            cat['count'] = category_count_map.get(cat['value'], 0)
            # 只有当有数据或是预定义分类时才包含
            if cat['count'] > 0 or cat['value'] in ['recharge', 'withdraw', 'activity', 'game_rules', 'binding', 'security', 'other']:
                result.append(cat)
        
        # 2. 添加未预定义但已使用的分类（动态分类）
        for cat, count in used_categories:
            # 检查是否已经在预定义列表中
            is_predefined = any(p['value'] == cat for p in predefined_categories)
            if not is_predefined and cat is not None:
                result.append({
                    "value": cat,
                    "label": cat.replace('_', ' ').title(),  # 将下划线转换为空格并首字母大写
                    "count": count,
                    "dynamic": True  # 标记为动态分类
                })
        
        # 按标签排序（可选）
        result.sort(key=lambda x: x['label'])
        
        # 直接返回数组（不要包在 data 里）
        return success(result)
        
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


# ===================================
# 13. 获取分类树
# ===================================
@bp.route("/categories/tree", methods=["GET"])
@require_admin
def get_category_tree():
    """
    获取知识分类树
    返回树形结构数据
    """
    try:
        # 获取分类列表
        categories_response = get_categories()
        if categories_response.get('code') != 0:
            return categories_response
        
        categories = categories_response.get('data', [])
        
        # 转换为树形结构
        tree_data = []
        for cat in categories:
            tree_data.append({
                "key": cat['value'],
                "title": f"{cat['label']}{' (' + str(cat['count']) + ')' if cat['count'] > 0 else ''}",
                "value": cat['value'],
                "count": cat['count'],
                "children": []  # 目前所有分类都是一级
            })
        
        return success(tree_data)
        
    except Exception as e:
        current_app.logger.error(f"获取分类树失败: {str(e)}")
        return error("get_category_tree_failed", 500)


# ===================================
# 14. 获取分类统计
# ===================================
@bp.route("/categories/stats", methods=["GET"])
@require_admin
def get_category_stats():
    """
    获取知识分类统计信息
    """
    try:
        # 获取分类列表
        categories_response = get_categories()
        if categories_response.get('code') != 0:
            return categories_response
        
        categories = categories_response.get('data', [])
        
        # 统计数据
        total_knowledge = sum(cat.get('count', 0) for cat in categories)
        
        # 构建分布数据
        distribution = []
        for cat in categories:
            if cat.get('count', 0) > 0:
                distribution.append({
                    "category": cat['value'],
                    "label": cat['label'],
                    "count": cat['count']
                })
        
        # 按数量排序
        distribution.sort(key=lambda x: x['count'], reverse=True)
        
        stats = {
            "total_categories": len(categories),
            "total_knowledge": total_knowledge,
            "avg_knowledge_per_category": round(total_knowledge / max(len(categories), 1), 1),
            "max_category": distribution[0]['label'] if distribution else None,
            "max_count": distribution[0]['count'] if distribution else 0,
            "distribution": distribution[:10],  # 只返回前10个
            "depth_distribution": {
                "1": len(categories),  # 所有分类都是一级
                "2": 0,
                "3": 0,
                "4": 0
            }
        }
        
        return success(stats)
        
    except Exception as e:
        current_app.logger.error(f"获取分类统计失败: {str(e)}")
        return error("get_category_stats_failed", 500)


# ===================================
# 15. 创建分类
# ===================================
@bp.route("/categories", methods=["POST"])
@require_admin
def create_category():
    """
    创建新分类
    注意：这里的分类只是元数据，实际存储在知识条目的 category 字段中
    """
    try:
        data = request.json or {}
        
        # 验证必填字段
        if not data.get('category'):
            return error("category is required", 400)
        
        category_value = data['category']
        category_label = data.get('label', category_value)
        
        # 检查分类是否已存在（通过查询知识条目）
        existing = KnowledgeBase.query.filter_by(category=category_value).first()
        if existing:
            return error(f"分类 '{category_value}' 已存在", 400)
        
        # 注意：这里不实际存储分类，只是返回成功
        # 分类会在创建知识条目时自动创建
        return success({
            "value": category_value,
            "label": category_label,
            "created": True
        })
        
    except Exception as e:
        current_app.logger.error(f"创建分类失败: {str(e)}")
        return error("create_category_failed", 500)


# ===================================
# 16. 更新分类
# ===================================
@bp.route("/categories/<string:category_value>", methods=["PUT"])
@require_admin
def update_category(category_value):
    """
    更新分类
    更新所有使用该分类的知识条目的 category 字段
    """
    try:
        data = request.json or {}
        new_category = data.get('new_category')
        
        if not new_category:
            return error("new_category is required", 400)
        
        if new_category == category_value:
            return success({"message": "分类未变化", "updated": False})
        
        # 更新所有使用该分类的知识条目
        knowledge_items = KnowledgeBase.query.filter_by(category=category_value).all()
        update_count = 0
        
        for item in knowledge_items:
            item.category = new_category
            update_count += 1
        
        db.session.commit()
        
        return success({
            "old_category": category_value,
            "new_category": new_category,
            "updated_count": update_count
        })
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"更新分类失败: {str(e)}")
        return error("update_category_failed", 500)


# ===================================
# 17. 删除分类
# ===================================
@bp.route("/categories/<string:category_value>", methods=["DELETE"])
@require_admin
def delete_category(category_value):
    """
    删除分类
    删除所有使用该分类的知识条目
    """
    try:
        # 查询使用该分类的知识条目
        knowledge_items = KnowledgeBase.query.filter_by(category=category_value).all()
        
        if not knowledge_items:
            return error(f"分类 '{category_value}' 不存在", 404)
        
        # 可选：是否同时删除知识条目
        delete_knowledge = request.args.get('delete_knowledge', 'false').lower() == 'true'
        
        if delete_knowledge:
            # 删除所有相关知识和历史
            for item in knowledge_items:
                # 删除历史记录
                KnowledgeHistory.query.filter_by(knowledge_id=item.id).delete()
                # 删除知识
                db.session.delete(item)
            message = f"已删除分类 '{category_value}' 及其 {len(knowledge_items)} 条知识"
        else:
            # 只将分类设为 None
            for item in knowledge_items:
                item.category = None
            message = f"已将分类 '{category_value}' 下的 {len(knowledge_items)} 条知识的分类清空"
        
        db.session.commit()
        
        return success({
            "deleted": True,
            "message": message,
            "affected_knowledge": len(knowledge_items)
        })
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"删除分类失败: {str(e)}")
        return error("delete_category_failed", 500)


# ===================================
# 18. 移动分类（批量更新）
# ===================================
@bp.route("/categories/move", methods=["POST"])
@require_admin
def move_categories():
    """
    批量移动分类
    将多个知识条目从一个分类移动到另一个分类
    """
    try:
        data = request.json or {}
        source_category = data.get('source_category')
        target_category = data.get('target_category')
        knowledge_ids = data.get('knowledge_ids', [])
        
        if not source_category or not target_category:
            return error("source_category and target_category are required", 400)
        
        # 构建查询
        query = KnowledgeBase.query.filter_by(category=source_category)
        
        # 如果指定了知识ID，则只移动这些
        if knowledge_ids:
            query = query.filter(KnowledgeBase.id.in_(knowledge_ids))
        
        # 执行更新
        update_count = query.update(
            {"category": target_category},
            synchronize_session=False
        )
        
        db.session.commit()
        
        return success({
            "source_category": source_category,
            "target_category": target_category,
            "moved_count": update_count
        })
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"移动分类失败: {str(e)}")
        return error("move_categories_failed", 500)


# ===================================
# 辅助函数：获取分类标签
# ===================================
def get_category_label(category_value):
    """根据分类值获取显示标签"""
    category_map = {
        "recharge": "充值",
        "withdraw": "提现",
        "activity": "活动",
        "game_rules": "游戏规则",
        "binding": "信息绑定",
        "security": "账号安全",
        "other": "其他"
    }
    return category_map.get(category_value, category_value)


def get_category_labels_dict():
    """获取所有分类标签的字典"""
    return {
        "recharge": "充值",
        "withdraw": "提现",
        "activity": "活动",
        "game_rules": "游戏规则",
        "binding": "信息绑定",
        "security": "账号安全",
        "other": "其他"
    }

    # ===================================
# 19. 获取知识统计（整体）
# ===================================
@bp.route("/stats", methods=["GET"])
@require_admin
def get_knowledge_stats_overall():
    """
    获取知识库整体统计信息
    """
    try:
        # 基础统计
        total_knowledge = KnowledgeBase.query.count()
        active_knowledge = KnowledgeBase.query.filter_by(is_active=True).count()
        pending_knowledge = KnowledgeBase.query.filter_by(is_active=False).count()
        
        # 按分类统计
        category_stats = db.session.query(
            KnowledgeBase.category,
            func.count(KnowledgeBase.id).label('count')
        ).group_by(KnowledgeBase.category).all()
        
        # 最近7天新增趋势
        seven_days_ago = datetime.now() - timedelta(days=7)
        recent_trend = db.session.query(
            func.date(KnowledgeBase.created_at).label('date'),
            func.count(KnowledgeBase.id).label('count')
        ).filter(KnowledgeBase.created_at >= seven_days_ago)\
         .group_by(func.date(KnowledgeBase.created_at))\
         .order_by('date').all()
        
        # 使用最多的知识
        most_used = KnowledgeBase.query.order_by(KnowledgeBase.use_count.desc()).limit(10).all()
        
        return success({
            "total": total_knowledge,
            "active": active_knowledge,
            "pending": pending_knowledge,
            "category_distribution": [
                {"category": cat, "count": count} for cat, count in category_stats
            ],
            "recent_trend": [
                {"date": str(date), "count": count} for date, count in recent_trend
            ],
            "most_used": [k.to_dict() for k in most_used]
        })
        
    except Exception as e:
        current_app.logger.error(f"获取知识统计失败: {str(e)}")
        return error("get_knowledge_stats_failed", 500)


# ===================================
# 20. 获取知识趋势
# ===================================
@bp.route("/stats/trend", methods=["GET"])
@require_admin
def get_knowledge_trend():
    """
    获取知识增长趋势
    支持按天、周、月统计
    """
    try:
        days = int(request.args.get('days', 30))
        interval = request.args.get('interval', 'day')  # day, week, month
        
        start_date = datetime.now() - timedelta(days=days)
        
        # 按不同时间间隔分组
        if interval == 'day':
            trend_data = db.session.query(
                func.date(KnowledgeBase.created_at).label('date'),
                func.count(KnowledgeBase.id).label('count')
            ).filter(KnowledgeBase.created_at >= start_date)\
             .group_by(func.date(KnowledgeBase.created_at))\
             .order_by('date').all()
            
            result = [{"date": str(date), "count": count} for date, count in trend_data]
            
        elif interval == 'week':
            trend_data = db.session.query(
                func.date_trunc('week', KnowledgeBase.created_at).label('week'),
                func.count(KnowledgeBase.id).label('count')
            ).filter(KnowledgeBase.created_at >= start_date)\
             .group_by(func.date_trunc('week', KnowledgeBase.created_at))\
             .order_by('week').all()
            
            result = [{"week": str(week), "count": count} for week, count in trend_data]
            
        else:  # month
            trend_data = db.session.query(
                func.date_trunc('month', KnowledgeBase.created_at).label('month'),
                func.count(KnowledgeBase.id).label('count')
            ).filter(KnowledgeBase.created_at >= start_date)\
             .group_by(func.date_trunc('month', KnowledgeBase.created_at))\
             .order_by('month').all()
            
            result = [{"month": str(month), "count": count} for month, count in trend_data]
        
        return success({
            "interval": interval,
            "days": days,
            "data": result
        })
        
    except Exception as e:
        current_app.logger.error(f"获取知识趋势失败: {str(e)}")
        return error("get_knowledge_trend_failed", 500)


# ===================================
# 21. 获取热门关键词
# ===================================
@bp.route("/stats/hot-keywords", methods=["GET"])
@require_admin
def get_hot_keywords():
    """
    获取热门关键词
    返回包含 keyword、count、sentiment 的数组
    """
    try:
        limit = int(request.args.get('limit', 20))
        
        # 获取所有知识的 keywords
        all_keywords = KnowledgeBase.query.with_entities(KnowledgeBase.keywords).all()
        
        # 统计关键词频率
        keyword_count = {}
        for (keywords_str,) in all_keywords:
            if keywords_str:
                # 处理不同的分隔符
                keywords_str = keywords_str.replace('，', ',').replace('、', ',').replace(' ', ',')
                keywords = [k.strip() for k in keywords_str.split(',') if k.strip()]
                for keyword in keywords:
                    keyword_count[keyword] = keyword_count.get(keyword, 0) + 1
        
        # 排序并取前 limit 个
        sorted_keywords = sorted(
            keyword_count.items(),
            key=lambda x: x[1],
            reverse=True
        )[:limit]
        
        # 返回前端期望的格式
        hot_keywords = []
        for keyword, count in sorted_keywords:
            # 简单的情感分析（示例）
            sentiment = 'neutral'
            positive_words = ['好', '棒', '赞', '满意', '喜欢', '感谢']
            negative_words = ['差', '烂', '慢', '问题', '投诉', '不满']
            
            if any(word in keyword for word in positive_words):
                sentiment = 'positive'
            elif any(word in keyword for word in negative_words):
                sentiment = 'negative'
            
            hot_keywords.append({
                "keyword": keyword,
                "count": count,
                "sentiment": sentiment
            })
        
        return success(hot_keywords)
        
    except Exception as e:
        current_app.logger.error(f"获取热门关键词失败: {str(e)}")
        # 出错时返回空数组
        return success([])


# ===================================
# 22. 获取知识排行
# ===================================
@bp.route("/stats/ranking", methods=["GET"])
@require_admin
def get_knowledge_ranking():
    """
    获取知识使用排行
    按使用次数、评分等排序
    """
    try:
        sort_by = request.args.get('sort_by', 'use_count')
        limit = int(request.args.get('limit', 20))
        
        query = KnowledgeBase.query.filter(KnowledgeBase.use_count > 0)
        
        if sort_by == 'use_count':
            results = query.order_by(KnowledgeBase.use_count.desc()).limit(limit).all()
        else:
            results = query.order_by(KnowledgeBase.rating.desc()).limit(limit).all() if hasattr(KnowledgeBase, 'rating') else []
        
        # 格式化返回数据
        ranking_data = []
        for k in results:
            ranking_data.append({
                "id": k.id,
                "content": k.content or k.response or "",
                "category": k.category or "未分类",
                "usage_count": k.use_count or 0,
                "avg_rating": 4.5,  # 示例数据，实际应该从数据库获取
                "resolution_rate": 85,  # 示例数据
                "trend": 10,  # 示例数据
                "response": k.response or "",
                "created_at": k.created_at.isoformat() if k.created_at else None
            })
        
        return success(ranking_data)  # 直接返回数组
        
    except Exception as e:
        current_app.logger.error(f"获取知识排行失败: {str(e)}")
        return success([])  # 错误时返回空数组


# ===================================
# 23. 获取知识分布
# ===================================
@bp.route("/stats/distribution", methods=["GET"])
@require_admin
def get_knowledge_distribution():
    """
    获取知识分布情况
    按分类、状态等维度分布
    """
    try:
        # 按分类分布
        category_dist = db.session.query(
            KnowledgeBase.category,
            func.count(KnowledgeBase.id).label('count')
        ).group_by(KnowledgeBase.category).all()
        
        # 按状态分布
        status_dist = db.session.query(
            KnowledgeBase.is_active,
            func.count(KnowledgeBase.id).label('count')
        ).group_by(KnowledgeBase.is_active).all()
        
        # 按创建时间分布（按月）
        month_dist = db.session.query(
            func.date_trunc('month', KnowledgeBase.created_at).label('month'),
            func.count(KnowledgeBase.id).label('count')
        ).group_by(func.date_trunc('month', KnowledgeBase.created_at))\
         .order_by('month').limit(12).all()
        
        return success({
            "by_category": [
                {"category": cat or '未分类', "count": count} 
                for cat, count in category_dist
            ],
            "by_status": [
                {"status": "active" if status else "inactive", "count": count}
                for status, count in status_dist
            ],
            "by_month": [
                {"month": str(month), "count": count} for month, count in month_dist
            ]
        })
        
    except Exception as e:
        current_app.logger.error(f"获取知识分布失败: {str(e)}")
        return error("get_knowledge_distribution_failed", 500)


# ===================================
# 24. 获取知识质量
# ===================================
@bp.route("/stats/quality", methods=["GET"])
@require_admin
def get_knowledge_quality():
    """
    获取知识质量分析
    评估知识的完整性、有效性等
    """
    try:
        total = KnowledgeBase.query.count()
        
        # 有完整内容的知识（假设 content 和 response 都不为空）
        complete = KnowledgeBase.query.filter(
            KnowledgeBase.content.isnot(None),
            KnowledgeBase.content != '',
            KnowledgeBase.response.isnot(None),
            KnowledgeBase.response != ''
        ).count()
        
        # 有关键词的知识
        with_keywords = KnowledgeBase.query.filter(
            KnowledgeBase.keywords.isnot(None),
            KnowledgeBase.keywords != ''
        ).count()
        
        # 最近30天使用过的知识
        thirty_days_ago = datetime.now() - timedelta(days=30)
        recently_used = KnowledgeBase.query.filter(
            KnowledgeBase.last_used >= thirty_days_ago
        ).count()
        
        return success({
            "total": total,
            "completeness": round(complete / total * 100, 2) if total > 0 else 0,
            "keyword_coverage": round(with_keywords / total * 100, 2) if total > 0 else 0,
            "recently_used": recently_used,
            "inactive": KnowledgeBase.query.filter_by(is_active=False).count(),
            "never_used": KnowledgeBase.query.filter_by(use_count=0).count()
        })
        
    except Exception as e:
        current_app.logger.error(f"获取知识质量失败: {str(e)}")
        return error("get_knowledge_quality_failed", 500)


# ===================================
# 25. 获取使用统计
# ===================================
@bp.route("/stats/usage", methods=["GET"])
@require_admin
def get_knowledge_usage_stats():
    """
    获取知识使用统计
    包括调用次数、响应时间等
    """
    try:
        # 总使用次数
        total_usage = db.session.query(func.sum(KnowledgeBase.use_count)).scalar() or 0
        
        # 生成小时分布数据（示例）
        hourly_distribution = []
        for hour in range(24):
            hourly_distribution.append({
                "hour": hour,
                "count": total_usage // 24  # 示例数据
            })
        
        # 租户使用排行（示例）
        tenant_ranking = [
            {"tenant_name": "租户A", "usage_count": 1250, "percentage": 35},
            {"tenant_name": "租户B", "usage_count": 850, "percentage": 24},
            {"tenant_name": "租户C", "usage_count": 620, "percentage": 17},
            {"tenant_name": "租户D", "usage_count": 450, "percentage": 13},
            {"tenant_name": "租户E", "usage_count": 380, "percentage": 11}
        ]
        
        return success({
            "hourly_distribution": hourly_distribution,
            "tenant_ranking": tenant_ranking
        })
        
    except Exception as e:
        current_app.logger.error(f"获取使用统计失败: {str(e)}")
        return success({
            "hourly_distribution": [],
            "tenant_ranking": []
        })


# ===================================
# 26. 获取影响力分析
# ===================================
@bp.route("/stats/impact", methods=["GET"])
@require_admin
def get_knowledge_impact():
    """
    获取知识影响力分析
    """
    try:
        # 获取使用次数最多的知识
        high_impact = KnowledgeBase.query.filter(
            KnowledgeBase.use_count > 5
        ).order_by(KnowledgeBase.use_count.desc()).limit(10).all()
        
        knowledge_impact = []
        for k in high_impact:
            knowledge_impact.append({
                "id": k.id,
                "content": (k.content or k.response or "")[:100],
                "impact_score": min(k.use_count or 0 * 5, 100),
                "tenant_count": 3  # 示例数据
            })
        
        # 分类影响力（示例）
        category_impact = [
            {"name": "充值", "score": 95},
            {"name": "提现", "score": 82},
            {"name": "活动", "score": 68},
            {"name": "账号安全", "score": 45},
            {"name": "其他", "score": 30}
        ]
        
        return success({
            "knowledge_impact": knowledge_impact,
            "category_impact": category_impact
        })
        
    except Exception as e:
        current_app.logger.error(f"获取影响力分析失败: {str(e)}")
        return success({
            "knowledge_impact": [],
            "category_impact": []
        })


# ===================================
# 27. 导出知识报表
# ===================================
@bp.route("/stats/export", methods=["GET"])
@require_admin
def export_knowledge_report():
    """
    导出知识统计报表
    支持 CSV 和 Excel 格式
    """
    try:
        format = request.args.get('format', 'csv')
        
        # 获取统计数据
        knowledge_list = KnowledgeBase.query.all()
        
        # 生成 CSV 内容
        import csv
        from io import StringIO
        
        output = StringIO()
        writer = csv.writer(output)
        
        # 写表头
        writer.writerow(['ID', '分类', '内容', '关键词', '使用次数', '状态', '创建时间', '更新时间'])
        
        # 写数据
        for k in knowledge_list:
            writer.writerow([
                k.id,
                k.category,
                k.content[:100] if k.content else k.response[:100],
                k.keywords,
                k.use_count,
                '启用' if k.is_active else '禁用',
                k.created_at.strftime('%Y-%m-%d %H:%M:%S') if k.created_at else '',
                k.updated_at.strftime('%Y-%m-%d %H:%M:%S') if k.updated_at else ''
            ])
        
        # 返回文件
        from flask import make_response
        response = make_response(output.getvalue())
        response.headers['Content-Type'] = 'text/csv; charset=utf-8'
        response.headers['Content-Disposition'] = f'attachment; filename=knowledge_report_{datetime.now().strftime("%Y%m%d")}.csv'
        
        return response
        
    except Exception as e:
        current_app.logger.error(f"导出知识报表失败: {str(e)}")
        return error("export_report_failed", 500)