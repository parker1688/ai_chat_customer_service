# api/admin/users.py
from flask import Blueprint, request, jsonify, g, current_app
from werkzeug.security import check_password_hash
import jwt
import datetime
from flasgger import swag_from

from models.admin import Admin
from services.user_service import UserService
from services.log_service import LogService
from middleware.auth import require_admin
from extensions import db
from config import Config

bp = Blueprint("admin_users", __name__, url_prefix="/api/admin/users")
user_service = UserService()
log_service = LogService()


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
# 管理员登录
# ===================================
@bp.route("/login", methods=["POST"])
def login():
    """
    管理员登录接口
    """
    data = request.get_json()

    username = data.get("username")
    password = data.get("password")

    if not username or not password:
        # 记录参数错误日志
        LogService.log_login(
            username=username or 'unknown',
            user_type='admin',
            user_id=0,
            status='failed',
            fail_reason='缺少用户名或密码'
        )
        return jsonify({"code": 400, "message": "参数错误"}), 400

    admin = Admin.query.filter_by(username=username).first()
    
    ip = LogService.get_client_ip()
    ua = request.headers.get('User-Agent', '')

    if not admin:
        # 记录用户不存在
        LogService.log_login(
            username=username,
            user_type='admin',
            user_id=0,
            status='failed',
            fail_reason='账号或密码错误'
        )
        return jsonify({"code": 401, "message": "账号或密码错误"}), 401

    if not check_password_hash(admin.password_hash, password):
        # 记录密码错误
        LogService.log_login(
            username=username,
            user_type='admin',
            user_id=admin.id,
            status='failed',
            fail_reason='账号或密码错误'
        )
        return jsonify({"code": 401, "message": "账号或密码错误"}), 401

    if admin.status != 1:
        # 记录账号禁用
        LogService.log_login(
            username=username,
            user_type='admin',
            user_id=admin.id,
            status='failed',
            fail_reason='账号已被禁用'
        )
        return jsonify({"code": 403, "message": "账号已禁用"}), 403

    # 更新最后登录时间
    admin.last_login = datetime.datetime.now()
    admin.last_login_ip = ip
    db.session.commit()

    payload = {
        "admin_id": admin.id,
        "username": admin.username,
        "role": admin.role,
        "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=12)
    }

    token = jwt.encode(
        payload,
        Config.JWT_SECRET_KEY,
        algorithm="HS256"
    )

    # 记录成功登录日志
    LogService.log_login(
        username=username,
        user_type='admin',
        user_id=admin.id,
        status='success',
        ip_address=ip,
        user_agent=ua,
        session_id=request.headers.get('X-Session-ID'),
        token=token
    )

    # 记录操作日志
    LogService.log_operation(
        operator=username,
        operator_type='admin',
        operator_id=admin.id,
        module='auth',
        action='login',
        description=f'管理员 {username} 登录系统',
        ip_address=ip,
        user_agent=ua,
        request_method='POST',
        request_path='/api/admin/users/login',
        request_id=getattr(g, 'request_id', None)
    )

    return jsonify({
        "code": 0,
        "message": "success",
        "data": {
            "token": token,
            "admin": {
                "id": admin.id,
                "username": admin.username,
                "role": admin.role
            }
        }
    })


# ===================================
# 管理员登出
# ===================================
@bp.route("/logout", methods=["POST"])
@require_admin
def logout():
    """
    管理员登出接口
    """
    try:
        # 记录登出日志
        LogService.log_logout(
            username=g.get('admin_username') or g.get('username') or 'system',
            user_type='admin',
            user_id=g.get('admin_id', 0)
        )

        # 记录操作日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.get('admin_id', 0),
            module='auth',
            action='logout',
            description=f'管理员登出系统',
            request_method='POST',
            request_path='/api/admin/users/logout',
            request_id=getattr(g, 'request_id', None)
        )

        return jsonify({"code": 0, "message": "登出成功", "data": {}})

    except Exception as e:
        current_app.logger.error(f"登出失败: {str(e)}")
        return jsonify({"code": 500, "message": "登出失败"}), 500


# ===================================
# 获取用户列表
# ===================================
@bp.route("", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin User Management"],
    "summary": "获取用户列表"
})
def list_users():
    """
    获取用户列表
    支持多条件筛选：租户、搜索、状态、等级、标签
    """
    try:
        # 获取查询参数
        tenant_id = request.args.get("tenant_id", type=int)
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        search = request.args.get("search")
        status = request.args.get("status")
        level = request.args.get("level")
        tags = request.args.get("tags")
        sort_by = request.args.get("sort_by", "last_seen")
        sort_order = request.args.get("sort_order", "desc")

        # 参数验证
        if page < 1:
            return error("page must be greater than 0", 400)
        if per_page < 1 or per_page > 100:
            return error("per_page must be between 1 and 100", 400)

        result = user_service.get_users(
            tenant_id=tenant_id,
            search=search,
            status=status,
            level=level,
            tags=tags,
            page=page,
            per_page=per_page,
            sort_by=sort_by,
            sort_order=sort_order
        )

        return success(result)

    except ValueError as e:
        current_app.logger.error(f"参数错误: {str(e)}")
        return error(str(e), 400)
    except Exception as e:
        current_app.logger.error(f"获取用户列表失败: {str(e)}")
        return error("get_users_failed", 500)


@bp.route("/<int:user_id>", methods=["GET"])
@require_admin
def get_user(user_id):
    """
    获取用户详情
    """
    try:
        current_app.logger.info(f"========== 开始处理用户详情请求 ==========")
        current_app.logger.info(f"user_id: {user_id}")
        current_app.logger.info(f"admin_id: {g.get('admin_id')}")
        current_app.logger.info(f"admin_username: {g.get('admin_username')}")
        
        # 获取用户
        user = user_service.get_user(user_id)
        current_app.logger.info(f"查询用户结果: {user is not None}")
        
        if not user:
            current_app.logger.warning(f"用户不存在: {user_id}")
            return error("user_not_found", 404)

        # 记录用户基本信息
        current_app.logger.info(f"用户基本信息: id={user.id}, user_id={user.user_id}, nickname={user.nickname}, tenant_id={user.tenant_id}")
        
        # 检查租户关系
        current_app.logger.info(f"user.tenant: {user.tenant}")
        if user.tenant:
            current_app.logger.info(f"user.tenant.platform_name: {user.tenant.platform_name}")
        
        # 获取用户名称用于日志
        user_name = user.nickname or user.user_id or str(user_id)

        # 记录查看详情日志
        try:
            LogService.log_operation(
                operator=g.get('admin_username') or g.get('username') or 'system',
                operator_type='admin',
                operator_id=g.get('admin_id', 0),
                module='user',
                action='view',
                resource_type='user',
                resource_id=user.id,
                resource_name=user_name,
                description=f'查看用户 {user_name} 详情',
                request_method='GET',
                request_path=f'/api/admin/users/{user_id}',
                request_id=getattr(g, 'request_id', None)
            )
            current_app.logger.info("日志记录成功")
        except Exception as e:
            current_app.logger.error(f"日志记录失败: {str(e)}")

        # 调用 to_dict
        try:
            user_dict = user.to_dict()
            current_app.logger.info(f"to_dict 成功, 返回字段数: {len(user_dict)}")
            return success(user_dict)
        except Exception as e:
            current_app.logger.error(f"to_dict 失败: {str(e)}", exc_info=True)
            return error("user_to_dict_failed", 500)

    except Exception as e:
        current_app.logger.error(f"获取用户详情失败: {str(e)}", exc_info=True)
        return error("get_user_failed", 500)


# ===================================
# 更新用户信息
# ===================================
@bp.route("/<int:user_id>", methods=["PUT"])
@require_admin
def update_user(user_id):
    """
    更新用户信息
    """
    try:
        data = request.json or {}
        
        # 获取原用户信息用于日志
        old_user = user_service.get_user(user_id)
        if not old_user:
            return error("user_not_found", 404)
        
        old_data = old_user.to_dict()
        
        user = user_service.update_user(user_id, data)

        if not user:
            return error("user_not_found", 404)

        # 获取用户名称用于日志
        user_name = user.nickname or user.user_id or str(user_id)

        # 记录操作日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.get('admin_id', 0),
            module='user',
            action='update',
            resource_type='user',
            resource_id=user.id,
            resource_name=user_name,
            description=f'更新用户 {user_name} 信息',
            detail={
                'before': {
                    'nickname': old_data.get('nickname'),
                    'email': old_data.get('email'),
                    'phone': old_data.get('phone'),
                    'status': old_data.get('status'),
                    'user_level': old_data.get('user_level')
                },
                'after': {
                    'nickname': user.nickname,
                    'email': user.email,
                    'phone': user.phone,
                    'status': user.status,
                    'user_level': user.user_level
                }
            },
            request_method='PUT',
            request_path=f'/api/admin/users/{user_id}',
            request_id=getattr(g, 'request_id', None)
        )

        return success(user.to_dict())

    except Exception as e:
        current_app.logger.error(f"更新用户失败: {str(e)}")
        return error("update_user_failed", 500)


# ===================================
# 删除用户
# ===================================
@bp.route("/<int:user_id>", methods=["DELETE"])
@require_admin
def delete_user(user_id):
    """
    删除用户
    """
    try:
        hard_delete = request.args.get("hard", "false").lower() == "true"
        
        # 获取用户信息用于日志
        user = user_service.get_user(user_id)
        if not user:
            return error("user_not_found", 404)
        
        user_name = user.nickname or user.user_id or str(user_id)
        success = user_service.delete_user(user_id, hard_delete)

        if not success:
            return error("user_not_found", 404)

        # 记录操作日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.get('admin_id', 0),
            module='user',
            action='delete' if hard_delete else 'soft_delete',
            resource_type='user',
            resource_id=user_id,
            resource_name=user_name,
            description=f'{"永久删除" if hard_delete else "软删除"}用户 {user_name}',
            detail={'hard_delete': hard_delete},
            request_method='DELETE',
            request_path=f'/api/admin/users/{user_id}',
            request_id=getattr(g, 'request_id', None)
        )

        return success({"deleted": True})

    except Exception as e:
        current_app.logger.error(f"删除用户失败: {str(e)}")
        return error("delete_user_failed", 500)


# ===================================
# 获取用户画像
# ===================================
@bp.route("/<int:user_id>/profile", methods=["GET"])
@require_admin
def get_user_profile(user_id):
    """
    获取用户完整画像
    """
    try:
        profile = user_service.get_user_profile(user_id)

        if not profile:
            return error("user_not_found", 404)

        # 获取用户名称用于日志
        user_name = profile.get('nickname') or profile.get('user_id') or str(user_id)

        # 记录查看画像日志
        try:
            LogService.log_operation(
                operator=g.get('admin_username') or g.get('username') or 'system',
                operator_type='admin',
                operator_id=g.get('admin_id', 0),
                module='user',
                action='view_profile',
                resource_type='user',
                resource_id=user_id,
                resource_name=user_name,
                description=f'查看用户 {user_name} 画像',
                request_method='GET',
                request_path=f'/api/admin/users/{user_id}/profile',
                request_id=getattr(g, 'request_id', None)
            )
        except Exception as log_error:
            current_app.logger.error(f"日志记录失败: {str(log_error)}")
            # 继续执行，不中断主流程

        return success(profile)

    except Exception as e:
        current_app.logger.error(f"获取用户画像失败: {str(e)}", exc_info=True)
        return error("get_profile_failed", 500)


# ===================================
# 获取用户行为分析
# ===================================
@bp.route("/<int:user_id>/behavior", methods=["GET"])
@require_admin
def analyze_user_behavior(user_id):
    """
    分析用户行为（用于AI推荐）
    """
    try:
        analysis = user_service.analyze_user_behavior(user_id)

        if not analysis:
            return error("user_not_found", 404)

        return success(analysis)

    except Exception as e:
        current_app.logger.error(f"分析用户行为失败: {str(e)}")
        return error("analyze_behavior_failed", 500)


# ===================================
# 用户标签管理
# ===================================
@bp.route("/<int:user_id>/tags", methods=["POST"])
@require_admin
def add_user_tag(user_id):
    """
    添加用户标签
    """
    try:
        data = request.json or {}
        tag = data.get("tag")

        if not tag:
            return error("tag is required", 400)

        # 获取用户信息用于日志
        user = user_service.get_user(user_id)
        if not user:
            return error("user_not_found", 404)
        
        old_tags = user.tags.copy() if user.tags else []
        user_name = user.nickname or user.user_id or str(user_id)
        
        success = user_service.add_tag(user_id, tag)

        if not success:
            return error("user_not_found", 404)

        user = user_service.get_user(user_id)
        
        # 记录操作日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.get('admin_id', 0),
            module='user',
            action='add_tag',
            resource_type='user',
            resource_id=user_id,
            resource_name=user_name,
            description=f'为用户 {user_name} 添加标签: {tag}',
            detail={
                'tag': tag,
                'old_tags': old_tags,
                'new_tags': user.tags
            },
            request_method='POST',
            request_path=f'/api/admin/users/{user_id}/tags',
            request_id=getattr(g, 'request_id', None)
        )

        return success({"tags": user.tags})

    except Exception as e:
        current_app.logger.error(f"添加标签失败: {str(e)}")
        return error("add_tag_failed", 500)


@bp.route("/<int:user_id>/tags/<tag>", methods=["DELETE"])
@require_admin
def remove_user_tag(user_id, tag):
    """
    移除用户标签
    """
    try:
        # 获取用户信息用于日志
        user = user_service.get_user(user_id)
        if not user:
            return error("user_not_found", 404)
        
        old_tags = user.tags.copy() if user.tags else []
        user_name = user.nickname or user.user_id or str(user_id)
        
        success = user_service.remove_tag(user_id, tag)

        if not success:
            return error("user_not_found", 404)

        user = user_service.get_user(user_id)
        
        # 记录操作日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.get('admin_id', 0),
            module='user',
            action='remove_tag',
            resource_type='user',
            resource_id=user_id,
            resource_name=user_name,
            description=f'移除用户 {user_name} 标签: {tag}',
            detail={
                'tag': tag,
                'old_tags': old_tags,
                'new_tags': user.tags
            },
            request_method='DELETE',
            request_path=f'/api/admin/users/{user_id}/tags/{tag}',
            request_id=getattr(g, 'request_id', None)
        )

        return success({"tags": user.tags})

    except Exception as e:
        current_app.logger.error(f"移除标签失败: {str(e)}")
        return error("remove_tag_failed", 500)


# ===================================
# 获取标签统计
# ===================================
@bp.route("/tags/stats", methods=["GET"])
@require_admin
def get_tags_stats():
    """
    获取租户下所有标签的统计
    """
    try:
        tenant_id = request.args.get("tenant_id", type=int)

        if not tenant_id:
            return error("tenant_id is required", 400)

        stats = user_service.get_tags_stats(tenant_id)

        return success(stats)

    except Exception as e:
        current_app.logger.error(f"获取标签统计失败: {str(e)}")
        return error("get_tags_stats_failed", 500)


# ===================================
# 获取用户统计
# ===================================
@bp.route("/stats", methods=["GET"])
@require_admin
def get_user_stats():
    """
    获取用户统计信息
    """
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        days = int(request.args.get("days", 30))

        if not tenant_id:
            return error("tenant_id is required", 400)

        stats = user_service.get_user_stats(tenant_id, days)

        return success(stats)

    except Exception as e:
        current_app.logger.error(f"获取用户统计失败: {str(e)}")
        return error("get_user_stats_failed", 500)


# ===================================
# 批量操作
# ===================================
@bp.route("/batch/tags", methods=["POST"])
@require_admin
def batch_add_tags():
    """
    批量给多个用户添加标签
    """
    try:
        data = request.json or {}
        user_ids = data.get("user_ids", [])
        tags = data.get("tags", [])

        if not user_ids:
            return error("user_ids is required", 400)
        if not tags:
            return error("tags is required", 400)

        results = {'success': [], 'failed': []}
        success_users = []

        for user_id in user_ids:
            try:
                user = user_service.get_user(user_id)
                if user:
                    for tag in tags:
                        user_service.add_tag(user_id, tag)
                    results['success'].append(user_id)
                    success_users.append({
                        'id': user_id,
                        'name': user.nickname or user.user_id or str(user_id)
                    })
                else:
                    results['failed'].append(user_id)
            except Exception as e:
                results['failed'].append(user_id)

        # 记录操作日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.get('admin_id', 0),
            module='user',
            action='batch_add_tags',
            resource_type='user',
            description=f'批量添加标签 {tags} 到 {len(success_users)} 个用户',
            detail={
                'tags': tags,
                'user_ids': user_ids,
                'success_users': success_users,
                'failed_users': results['failed']
            },
            request_method='POST',
            request_path='/api/admin/users/batch/tags',
            request_id=getattr(g, 'request_id', None)
        )

        return success(results)

    except Exception as e:
        current_app.logger.error(f"批量添加标签失败: {str(e)}")
        return error("batch_add_tags_failed", 500)


@bp.route("/batch/status", methods=["POST"])
@require_admin
def batch_update_status():
    """
    批量更新用户状态
    """
    try:
        data = request.json or {}
        user_ids = data.get("user_ids", [])
        status = data.get("status")

        if not user_ids:
            return error("user_ids is required", 400)
        if not status or status not in ['active', 'blocked', 'deleted']:
            return error("invalid status", 400)

        results = {'success': [], 'failed': []}
        success_users = []

        for user_id in user_ids:
            try:
                user = user_service.get_user(user_id)
                if user:
                    user.status = status
                    db.session.commit()
                    results['success'].append(user_id)
                    success_users.append({
                        'id': user_id,
                        'name': user.nickname or user.user_id or str(user_id)
                    })
                else:
                    results['failed'].append(user_id)
            except Exception as e:
                results['failed'].append(user_id)

        # 记录操作日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.get('admin_id', 0),
            module='user',
            action='batch_update_status',
            resource_type='user',
            description=f'批量更新用户状态为 {status}，共 {len(success_users)} 个用户',
            detail={
                'status': status,
                'user_ids': user_ids,
                'success_users': success_users,
                'failed_users': results['failed']
            },
            request_method='POST',
            request_path='/api/admin/users/batch/status',
            request_id=getattr(g, 'request_id', None)
        )

        return success(results)

    except Exception as e:
        current_app.logger.error(f"批量更新状态失败: {str(e)}")
        return error("batch_update_status_failed", 500)


# ===================================
# 导出用户数据
# ===================================
@bp.route("/export", methods=["GET"])
@require_admin
def export_users():
    """
    导出用户数据
    """
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        format = request.args.get("format", "csv")  # csv, excel

        if not tenant_id:
            return error("tenant_id is required", 400)

        # 获取用户数据
        from models.user import User
        users = User.query.filter_by(tenant_id=tenant_id).all()

        # 记录操作日志
        LogService.log_operation(
            operator=g.get('admin_username') or g.get('username') or 'system',
            operator_type='admin',
            operator_id=g.get('admin_id', 0),
            module='user',
            action='export',
            resource_type='user',
            description=f'导出用户数据，共 {len(users)} 条',
            detail={'format': format, 'count': len(users)},
            request_method='GET',
            request_path='/api/admin/users/export',
            request_id=getattr(g, 'request_id', None)
        )

        if format == 'csv':
            import csv
            from io import StringIO
            from flask import make_response

            output = StringIO()
            writer = csv.writer(output)
            writer.writerow(['ID', '用户ID', '昵称', '邮箱', '手机', '等级', '状态', '最后登录', '注册时间'])

            for user in users:
                writer.writerow([
                    user.id,
                    user.user_id,
                    user.nickname,
                    user.email,
                    user.phone,
                    user.user_level,
                    user.status,
                    user.last_seen,
                    user.first_seen
                ])

            response = make_response(output.getvalue())
            response.headers["Content-Disposition"] = "attachment; filename=users.csv"
            response.headers["Content-type"] = "text/csv"
            return response

        return success({"message": "导出功能开发中"})

    except Exception as e:
        current_app.logger.error(f"导出用户失败: {str(e)}")
        return error("export_users_failed", 500)


# ===================================
# 搜索用户（用于选择器）
# ===================================
@bp.route("/search", methods=["GET"])
@require_admin
def search_users():
    """
    搜索用户（用于下拉选择器）
    """
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        keyword = request.args.get("keyword", "")

        if not tenant_id:
            return error("tenant_id is required", 400)

        from models.user import User
        from sqlalchemy import or_

        users = User.query.filter(
            User.tenant_id == tenant_id,
            or_(
                User.user_id.ilike(f"%{keyword}%"),
                User.nickname.ilike(f"%{keyword}%"),
                User.email.ilike(f"%{keyword}%"),
                User.phone.ilike(f"%{keyword}%")
            )
        ).limit(20).all()

        return success([{
            "id": u.id,
            "user_id": u.user_id,
            "nickname": u.nickname,
            "avatar": u.avatar
        } for u in users])

    except Exception as e:
        current_app.logger.error(f"搜索用户失败: {str(e)}")
        return error("search_users_failed", 500)


# ===================================
# 测试路由
# ===================================
@bp.route("/test", methods=["GET"])
def test():
    return jsonify({"code": 0, "message": "users blueprint is working"})


# ===================================
# 调试路由 - 用于排查用户详情问题
# ===================================
@bp.route("/debug/<int:user_id>", methods=["GET"])
@require_admin
def debug_user(user_id):
    """
    调试路由：详细输出用户信息
    """
    try:
        from models.user import User
        from sqlalchemy.orm import joinedload
        import traceback
        
        current_app.logger.info(f"调试用户: user_id={user_id}, admin_id={g.get('admin_id')}")
        
        # 使用 joinedload 预加载租户关系
        user = User.query.options(joinedload(User.tenant)).get(user_id)
        
        if not user:
            return jsonify({"code": 404, "message": "user_not_found"}), 404
        
        # 收集调试信息
        debug_info = {
            "user_exists": True,
            "user_id": user.id,
            "user_id_str": user.user_id,
            "tenant_id": user.tenant_id,
            "tenant_exists": user.tenant is not None,
        }
        
        if user.tenant:
            debug_info["tenant_name"] = user.tenant.platform_name
            debug_info["tenant_status"] = user.tenant.status
        else:
            # 尝试直接查询租户
            from models.tenant import Tenant
            tenant = Tenant.query.get(user.tenant_id)
            debug_info["direct_tenant_query"] = tenant is not None
            if tenant:
                debug_info["direct_tenant_name"] = tenant.platform_name
        
        # 测试 to_dict
        try:
            user_dict = user.to_dict()
            debug_info["to_dict_success"] = True
            debug_info["dict_keys"] = list(user_dict.keys())
        except Exception as e:
            debug_info["to_dict_success"] = False
            debug_info["to_dict_error"] = str(e)
            debug_info["traceback"] = traceback.format_exc()
        
        return jsonify({
            "code": 0,
            "data": debug_info
        })
        
    except Exception as e:
        current_app.logger.error(f"调试失败: {str(e)}", exc_info=True)
        return jsonify({"code": 500, "message": str(e)}), 500


# ===================================
# 简化版用户详情 - 用于测试
# ===================================
@bp.route("/simple/<int:user_id>", methods=["GET"])
@require_admin
def get_user_simple(user_id):
    """
    简化版获取用户详情
    """
    try:
        from models.user import User
        
        user = User.query.get(user_id)
        
        if not user:
            return jsonify({"code": 404, "message": "user_not_found"}), 404
        
        # 手动构建返回数据，避免使用 to_dict
        data = {
            "id": user.id,
            "user_id": user.user_id,
            "nickname": user.nickname,
            "tenant_id": user.tenant_id,
            "status": user.status
        }
        
        return jsonify({"code": 0, "data": data})
        
    except Exception as e:
        current_app.logger.error(f"简化版获取用户失败: {str(e)}", exc_info=True)
        return jsonify({"code": 500, "message": str(e)}), 500