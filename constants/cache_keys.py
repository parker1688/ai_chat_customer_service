# 默认 TTL

DEFAULT_TTL = 300
TENANT_CACHE_TTL = 600
AGENT_CACHE_TTL = 600
INTENT_CACHE_TTL = 3600

# -------------------------
# 缓存键
# -------------------------

TENANT_INFO = "tenant:info:{}"

TENANT_CONFIG = "tenant:config:{}"

AGENT_LIST = "tenant:{}:agents"

AGENT_INFO = "agent:{}"

INTENT_RESULT = "intent:{}"

SESSION_AGENT = "session:{}:agent"

CHAT_RESPONSE = "chat:{}"

TOKEN_BLACKLIST = "token:blacklist:{}"


# -------------------------
# Key 生成
# -------------------------

def tenant_key(tenant_id, key):

    return f"tenant:{tenant_id}:{key}"


def agent_key(agent_id):

    return f"agent:{agent_id}"


def intent_key(text_hash):

    return f"intent:{text_hash}"


def session_key(session_id):

    return f"session:{session_id}"