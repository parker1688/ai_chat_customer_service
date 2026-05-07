from flask import Blueprint, request, g, current_app, jsonify
from werkzeug.security import generate_password_hash
from middleware.auth import require_admin
from extensions import db
from models.admin import Admin
from datetime import datetime

bp = Blueprint("admin_admins", __name__, url_prefix="/api/admin/admins")


def success(data=None):
    return {"code": 0, "message": "success", "data": data or {}}


def error(message, code=400):
    return {"code": code, "message": message}


@bp.route("", methods=["GET"])
@require_admin
def list_admins():
    """获取管理员列表"""
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        search = request.args.get("search", "")

        query = Admin.query

        if search:
            query = query.filter(
                Admin.username.ilike(f"%{search}%") |
                Admin.real_name.ilike(f"%{search}%") |
                Admin.email.ilike(f"%{search}%")
            )

        pagination = query.order_by(Admin.id.desc()).paginate(page=page, per_page=per_page, error_out=False)

        items = []
        for admin in pagination.items:
            items.append({
                "id": admin.id,
                "username": admin.username,
                "real_name": admin.real_name,
                "email": admin.email,
                "phone": admin.phone,
                "role": admin.role,
                "status": admin.status,
                "last_login": admin.last_login.isoformat() if admin.last_login else None,
                "created_at": admin.created_at.isoformat() if admin.created_at else None,
            })

        return success({
            "items": items,
            "total": pagination.total,
            "page": page,
            "per_page": per_page,
            "pages": pagination.pages
        })
    except Exception as e:
        current_app.logger.error(f"获取管理员列表失败: {str(e)}")
        return error("list_admins_failed", 500)


@bp.route("", methods=["POST"])
@require_admin
def create_admin():
    """创建管理员"""
    try:
        data = request.json or {}
        username = data.get("username")
        password = data.get("password")
        real_name = data.get("real_name")
        email = data.get("email")
        phone = data.get("phone")
        role = data.get("role", "normal")
        status = data.get("status", 1)

        if not username or not password:
            return error("username and password are required", 400)

        existing = Admin.query.filter_by(username=username).first()
        if existing:
            return error("username already exists", 400)

        admin = Admin(
            username=username,
            password_hash=generate_password_hash(password),
            real_name=real_name,
            email=email,
            phone=phone,
            role=role,
            status=status,
            created_at=datetime.utcnow()
        )
        db.session.add(admin)
        db.session.commit()

        return success({
            "id": admin.id,
            "username": admin.username,
            "real_name": admin.real_name,
            "email": admin.email,
            "phone": admin.phone,
            "role": admin.role,
            "status": admin.status,
        })
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"创建管理员失败: {str(e)}")
        return error("create_admin_failed", 500)


@bp.route("/<int:admin_id>", methods=["PUT"])
@require_admin
def update_admin(admin_id):
    """更新管理员"""
    try:
        admin = db.session.get(Admin, admin_id)
        if not admin:
            return error("admin_not_found", 404)

        data = request.json or {}

        if "real_name" in data:
            admin.real_name = data["real_name"]
        if "email" in data:
            admin.email = data["email"]
        if "phone" in data:
            admin.phone = data["phone"]
        if "role" in data:
            admin.role = data["role"]
        if "status" in data:
            admin.status = data["status"]
        if "password" in data and data["password"]:
            admin.password_hash = generate_password_hash(data["password"])

        db.session.commit()

        return success({
            "id": admin.id,
            "username": admin.username,
            "real_name": admin.real_name,
            "email": admin.email,
            "phone": admin.phone,
            "role": admin.role,
            "status": admin.status,
        })
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"更新管理员失败: {str(e)}")
        return error("update_admin_failed", 500)


@bp.route("/<int:admin_id>", methods=["DELETE"])
@require_admin
def delete_admin(admin_id):
    """删除管理员"""
    try:
        admin = db.session.get(Admin, admin_id)
        if not admin:
            return error("admin_not_found", 404)

        db.session.delete(admin)
        db.session.commit()

        return success({"deleted": True})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"删除管理员失败: {str(e)}")
        return error("delete_admin_failed", 500)