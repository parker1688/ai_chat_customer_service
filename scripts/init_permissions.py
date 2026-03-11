# scripts/init_permissions.py
from app import create_app
from extensions import db
from models.permission import Permission
from models.role import Role  # 确保正确导入

def init_permissions():
    app = create_app()
    with app.app_context():
        # 定义所有权限
        permissions = [
            # 租户管理
            {"name": "查看租户", "code": "tenant:view", "module": "tenants"},
            {"name": "创建租户", "code": "tenant:create", "module": "tenants"},
            {"name": "编辑租户", "code": "tenant:edit", "module": "tenants"},
            {"name": "删除租户", "code": "tenant:delete", "module": "tenants"},
            {"name": "冻结租户", "code": "tenant:freeze", "module": "tenants"},
            {"name": "重置密码", "code": "tenant:reset-password", "module": "tenants"},
            {"name": "重置API密钥", "code": "tenant:reset-api-key", "module": "tenants"},
            
            # 客服管理
            {"name": "查看客服", "code": "agent:view", "module": "agents"},
            {"name": "创建客服", "code": "agent:create", "module": "agents"},
            {"name": "编辑客服", "code": "agent:edit", "module": "agents"},
            {"name": "删除客服", "code": "agent:delete", "module": "agents"},
            {"name": "启用/禁用客服", "code": "agent:toggle", "module": "agents"},
            
            # 知识库
            {"name": "查看知识", "code": "knowledge:view", "module": "knowledge"},
            {"name": "创建知识", "code": "knowledge:create", "module": "knowledge"},
            {"name": "编辑知识", "code": "knowledge:edit", "module": "knowledge"},
            {"name": "删除知识", "code": "knowledge:delete", "module": "knowledge"},
            {"name": "审核知识", "code": "knowledge:audit", "module": "knowledge"},
            {"name": "导入知识", "code": "knowledge:import", "module": "knowledge"},
            {"name": "导出知识", "code": "knowledge:export", "module": "knowledge"},
            
            # 会话管理
            {"name": "查看会话", "code": "conversation:view", "module": "conversations"},
            {"name": "发送消息", "code": "chat:send", "module": "conversations"},
            {"name": "查看历史", "code": "history:read", "module": "conversations"},
            
            # 统计分析
            {"name": "查看统计", "code": "stats:view", "module": "stats"},
            {"name": "导出报表", "code": "stats:export", "module": "stats"},
            
            # 系统配置
            {"name": "查看系统配置", "code": "system:view", "module": "system"},
            {"name": "编辑系统配置", "code": "system:edit", "module": "system"},
            {"name": "AI配置", "code": "system:ai", "module": "system"},
            {"name": "学习配置", "code": "system:learning", "module": "system"},
            
            # 管理员管理
            {"name": "查看管理员", "code": "admin:view", "module": "admins"},
            {"name": "创建管理员", "code": "admin:create", "module": "admins"},
            {"name": "编辑管理员", "code": "admin:edit", "module": "admins"},
            {"name": "删除管理员", "code": "admin:delete", "module": "admins"},
            
            # 角色管理
            {"name": "查看角色", "code": "role:view", "module": "roles"},
            {"name": "创建角色", "code": "role:create", "module": "roles"},
            {"name": "编辑角色", "code": "role:edit", "module": "roles"},
            {"name": "删除角色", "code": "role:delete", "module": "roles"},
            {"name": "分配权限", "code": "role:assign-permissions", "module": "roles"},
            
            # 日志管理
            {"name": "查看操作日志", "code": "log:operation", "module": "logs"},
            {"name": "查看登录日志", "code": "log:login", "module": "logs"},
            
            # 学习系统
            {"name": "查看学习进度", "code": "learning:view", "module": "learning"},
            {"name": "审核优化", "code": "learning:audit", "module": "learning"},
            {"name": "触发学习", "code": "learning:trigger", "module": "learning"},
            
            # 计费系统
            {"name": "查看账单", "code": "billing:view", "module": "billing"},
            {"name": "管理套餐", "code": "billing:manage", "module": "billing"},
            {"name": "财务统计", "code": "billing:stats", "module": "billing"},
        ]
        
        # 创建权限
        created_count = 0
        for perm_data in permissions:
            existing = Permission.query.filter_by(code=perm_data["code"]).first()
            if not existing:
                perm = Permission(**perm_data)
                db.session.add(perm)
                created_count += 1
                print(f"✅ 创建权限: {perm_data['name']}")
            else:
                print(f"⏭️ 权限已存在: {perm_data['name']}")
        
        db.session.commit()
        print(f"📊 共创建 {created_count} 个新权限")
        
        # 为超级管理员分配所有权限
        from models.role import Role
        super_admin = Role.query.filter_by(code='super_admin').first()
        if super_admin:
            all_perms = Permission.query.all()
            super_admin.role_permissions = all_perms
            db.session.commit()
            print(f"✅ 为超级管理员分配了 {len(all_perms)} 个权限")
        else:
            print("⚠️ 超级管理员角色不存在，请先运行 init_roles.py")
        
        print("\n✅ 权限初始化完成")

if __name__ == "__main__":
    init_permissions()