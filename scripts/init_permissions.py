# scripts/init_permissions.py
from app import create_app
from extensions import db
from models.permission import Permission
from models.role import Role


def init_permissions():
    app = create_app()
    with app.app_context():
        # 定义所有权限
        permissions = [
            # 系统配置
            {"name": "系统配置管理", "code": "system:configure", "module": "system"},
            {"name": "基础配置", "code": "system:base", "module": "system"},
            {"name": "AI配置", "code": "system:ai", "module": "system"},
            {"name": "学习配置", "code": "system:learning", "module": "system"},
            
            # 计费管理
            {"name": "查看计费", "code": "billing:read", "module": "billing"},
            {"name": "管理计费", "code": "billing:write", "module": "billing"},
            {"name": "套餐管理", "code": "billing:plan", "module": "billing"},
            {"name": "账单管理", "code": "billing:invoice", "module": "billing"},
            
            # 管理员管理
            {"name": "新增管理员", "code": "admin:create", "module": "admin"},
            {"name": "查看管理员", "code": "admin:read", "module": "admin"},
            {"name": "编辑管理员", "code": "admin:update", "module": "admin"},
            {"name": "删除管理员", "code": "admin:delete", "module": "admin"},
            {"name": "导出管理员", "code": "admin:export", "module": "admin"},
            {"name": "导入管理员", "code": "admin:import", "module": "admin"},
            
            # 客服管理
            {"name": "新增客服", "code": "agent:create", "module": "agent"},
            {"name": "查看客服", "code": "agent:read", "module": "agent"},
            {"name": "编辑客服", "code": "agent:update", "module": "agent"},
            {"name": "删除客服", "code": "agent:delete", "module": "agent"},
            {"name": "修改客服状态", "code": "agent:status", "module": "agent"},
            
            # 用户管理
            {"name": "新增用户", "code": "user:create", "module": "user"},
            {"name": "查看用户", "code": "user:read", "module": "user"},
            {"name": "编辑用户", "code": "user:update", "module": "user"},
            {"name": "删除用户", "code": "user:delete", "module": "user"},
            {"name": "管理用户标签", "code": "user:tag", "module": "user"},
            {"name": "导出用户", "code": "user:export", "module": "user"},
            {"name": "批量操作用户", "code": "user:batch", "module": "user"},
            
            # 租户管理
            {"name": "新增租户", "code": "tenant:create", "module": "tenant"},
            {"name": "查看租户", "code": "tenant:read", "module": "tenant"},
            {"name": "编辑租户", "code": "tenant:update", "module": "tenant"},
            {"name": "删除租户", "code": "tenant:delete", "module": "tenant"},
            {"name": "冻结/解冻租户", "code": "tenant:freeze", "module": "tenant"},
            {"name": "重置租户密钥", "code": "tenant:reset", "module": "tenant"},
            
            # 知识库管理
            {"name": "新增知识", "code": "knowledge:create", "module": "knowledge"},
            {"name": "查看知识", "code": "knowledge:read", "module": "knowledge"},
            {"name": "编辑知识", "code": "knowledge:update", "module": "knowledge"},
            {"name": "删除知识", "code": "knowledge:delete", "module": "knowledge"},
            {"name": "审核知识", "code": "knowledge:audit", "module": "knowledge"},
            {"name": "管理分类", "code": "knowledge:category", "module": "knowledge"},
            {"name": "导入知识", "code": "knowledge:import", "module": "knowledge"},
            {"name": "导出知识", "code": "knowledge:export", "module": "knowledge"},
            
            # 会话管理
            {"name": "查看会话", "code": "conversation:read", "module": "conversation"},
            {"name": "回复会话", "code": "conversation:update", "module": "conversation"},
            {"name": "删除会话", "code": "conversation:delete", "module": "conversation"},
            {"name": "转接会话", "code": "conversation:transfer", "module": "conversation"},
            {"name": "关闭会话", "code": "conversation:close", "module": "conversation"},
            
            # 统计分析
            {"name": "查看统计", "code": "stats:read", "module": "stats"},
            {"name": "导出统计", "code": "stats:export", "module": "stats"},
            {"name": "查看概览", "code": "stats:overview", "module": "stats"},
            {"name": "查看趋势", "code": "stats:trend", "module": "stats"},
            
            # 日志管理
            {"name": "查看日志", "code": "log:read", "module": "log"},
            {"name": "导出日志", "code": "log:export", "module": "log"},
            {"name": "清理日志", "code": "log:clean", "module": "log"},
            
            # 学习系统
            {"name": "查看学习", "code": "learning:read", "module": "learning"},
            {"name": "应用优化", "code": "learning:apply", "module": "learning"},
            {"name": "拒绝优化", "code": "learning:reject", "module": "learning"},
            {"name": "触发学习", "code": "learning:trigger", "module": "learning"},
            
            # 角色管理
            {"name": "新增角色", "code": "role:create", "module": "role"},
            {"name": "查看角色", "code": "role:read", "module": "role"},
            {"name": "编辑角色", "code": "role:update", "module": "role"},
            {"name": "删除角色", "code": "role:delete", "module": "role"},
            {"name": "分配权限", "code": "role:permission", "module": "role"},
            
            # 权限管理
            {"name": "新增权限", "code": "permission:create", "module": "permission"},
            {"name": "查看权限", "code": "permission:read", "module": "permission"},
            {"name": "编辑权限", "code": "permission:update", "module": "permission"},
            {"name": "删除权限", "code": "permission:delete", "module": "permission"},
        ]
        
        # 创建权限
        created_count = 0
        for perm_data in permissions:
            existing = Permission.query.filter_by(code=perm_data["code"]).first()
            if not existing:
                perm = Permission(**perm_data)
                db.session.add(perm)
                created_count += 1
                print(f"✅ 创建权限: {perm_data['name']} ({perm_data['code']})")
            else:
                # 更新已有权限的名称
                existing.name = perm_data["name"]
                existing.module = perm_data["module"]
                print(f"🔄 更新权限: {perm_data['name']} ({perm_data['code']})")
        
        db.session.commit()
        print(f"📊 共处理 {len(permissions)} 个权限")
        
        # 为超级管理员分配所有权限
        super_admin = Role.query.filter_by(code='super_admin').first()
        if super_admin:
            all_perms = Permission.query.all()
            super_admin.permissions = all_perms
            db.session.commit()
            print(f"✅ 为超级管理员分配了 {len(all_perms)} 个权限")
        else:
            print("⚠️ 超级管理员角色不存在，请先创建角色")
        
        print("\n✅ 权限初始化完成")


if __name__ == "__main__":
    init_permissions()