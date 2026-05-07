#!/usr/bin/env python3
"""
迁移脚本：将现有的 agents 表中的 created_by 数据迁移到新的 creator 字段
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from models import Agent
from extensions import db

def migrate_agent_creator():
    """迁移客服创建者信息"""
    app = create_app()
    with app.app_context():
        agents = Agent.query.all()
        count = 0
        skipped = 0
        
        for agent in agents:
            # 如果已经设置过 creator 字段，跳过
            if agent.creator_type is not None:
                skipped += 1
                continue
            
            # 根据 created_by 字段推断创建者类型
            if hasattr(agent, 'created_by') and agent.created_by:
                # 如果有 created_by 值，认为是管理员创建
                agent.creator_type = 'admin'
                agent.creator_admin_id = agent.created_by
                print(f"代理 ID {agent.id}: 管理员创建 (admin_id={agent.created_by})")
            else:
                # 如果 created_by 为 None 或 0，认为是租户自己创建
                agent.creator_type = 'tenant'
                agent.creator_tenant_id = agent.tenant_id
                print(f"代理 ID {agent.id}: 租户创建 (tenant_id={agent.tenant_id})")
            
            count += 1
        
        db.session.commit()
        print(f"\n✅ 迁移完成!")
        print(f"   - 已迁移: {count} 个客服")
        print(f"   - 已跳过: {skipped} 个客服")
        print(f"   - 总数: {len(agents)} 个客服")

if __name__ == '__main__':
    migrate_agent_creator()
