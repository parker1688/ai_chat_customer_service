def build_user_id(original_user_id: str, tenant_id: int) -> str:
    """
    构建全局唯一用户ID
    格式：原始用户ID@租户ID
    """
    return f"{original_user_id}@{tenant_id}"


def parse_user_id(full_user_id: str):
    """
    解析用户ID，返回原始用户ID和租户ID
    """
    if '@' not in full_user_id:
        return full_user_id, None
    
    parts = full_user_id.split('@')
    original_user_id = parts[0]
    tenant_id = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
    
    return original_user_id, tenant_id


def get_original_user_id(full_user_id: str) -> str:
    """获取原始用户ID（去掉租户后缀）"""
    if '@' not in full_user_id:
        return full_user_id
    return full_user_id.split('@')[0]


def get_tenant_id_from_user(full_user_id: str) -> int:
    """从用户ID中提取租户ID"""
    if '@' not in full_user_id:
        return None
    parts = full_user_id.split('@')
    return int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None