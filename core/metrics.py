import time
from flask import request, g, Response
from prometheus_client import (
    Counter,
    Histogram,
    Gauge,
    generate_latest,
    CONTENT_TYPE_LATEST
)

# ==========================================
# HTTP请求指标
# ==========================================

request_count = Counter(
    "ai_customer_http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"]
)

# 兼容旧代码
api_requests = request_count

request_duration = Histogram(
    "ai_customer_http_request_duration_seconds",
    "HTTP request duration",
    ["endpoint"],
    buckets=(0.05, 0.1, 0.2, 0.5, 1, 2, 5)
)

active_requests = Gauge(
    "ai_customer_active_requests",
    "Active HTTP requests"
)

# ==========================================
# Chat性能指标
# ==========================================

chat_latency = Histogram(
    "ai_customer_chat_latency_seconds",
    "Chat request latency",
    buckets=(0.1, 0.3, 0.5, 1, 2, 3, 5, 10)
)

# ==========================================
# 租户指标
# ==========================================

tenant_quota_usage = Gauge(
    "ai_customer_tenant_quota_usage_ratio",
    "Tenant quota usage ratio",
    ["tenant_id"]
)

# ==========================================
# API调用指标
# ==========================================

api_call_count = Counter(
    "ai_customer_api_calls_total",
    "External API call count",
    ["provider", "model"]
)

api_latency = Histogram(
    "ai_customer_api_latency_seconds",
    "External AI API latency",
    ["provider", "model"]
)

# ==========================================
# 缓存指标
# ==========================================

cache_hit_count = Counter(
    "ai_customer_cache_hits_total",
    "Cache hits"
)

cache_miss_count = Counter(
    "ai_customer_cache_miss_total",
    "Cache miss"
)

cache_hit_ratio = Gauge(
    "ai_customer_cache_hit_ratio",
    "Cache hit ratio"
)

# ==========================================
# AI成本指标
# ==========================================

doubao_cost = Counter(
    "ai_customer_doubao_cost_total",
    "Total Doubao cost",
    ["model"]
)

# ==========================================
# 错误统计
# ==========================================

error_count = Counter(
    "ai_customer_errors_total",
    "Error count",
    ["type", "endpoint"]
)

# ==========================================
# 业务指标
# ==========================================

conversation_count = Counter(
    "ai_customer_conversations_total",
    "Total conversations",
    ["tenant_id"]
)

satisfaction_score = Gauge(
    "ai_customer_satisfaction_score",
    "Average satisfaction score",
    ["tenant_id"]
)

resolution_rate = Gauge(
    "ai_customer_resolution_rate",
    "Issue resolution rate",
    ["tenant_id"]
)

chat_source_count = Counter(
    "ai_customer_chat_source_total",
    "Chat response source count",
    ["source"]
)

rule_handler_hit_count = Counter(
    "ai_customer_rule_handler_hits_total",
    "Rule handler hit count",
    ["tenant_id", "handler", "intent", "result_source"]
)

rule_handler_duration = Histogram(
    "ai_customer_rule_handler_duration_seconds",
    "Rule handler execution duration",
    ["tenant_id", "handler", "intent"],
    buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.2, 0.5)
)

rule_handler_fallback_count = Counter(
    "ai_customer_rule_handler_fallback_total",
    "Rule handler fallback count",
    ["tenant_id", "reason"]
)

# ==========================================
# 请求中间件
# ==========================================

def before_request():

    g.request_start_time = time.time()

    active_requests.inc()

def after_request(response):

    try:

        duration = time.time() - g.request_start_time

        endpoint = request.endpoint or "unknown"

        request_duration.labels(endpoint).observe(duration)

        request_count.labels(
            request.method,
            endpoint,
            response.status_code
        ).inc()

    finally:

        active_requests.dec()

    return response

# ==========================================
# 错误统计
# ==========================================

def record_error(error_type, endpoint):

    error_count.labels(
        error_type,
        endpoint
    ).inc()

# ==========================================
# API调用统计
# ==========================================

def record_api_call(provider, model):

    api_call_count.labels(
        provider,
        model
    ).inc()

def record_api_latency(provider, model, duration):

    api_latency.labels(
        provider,
        model
    ).observe(duration)

# ==========================================
# AI成本记录
# ==========================================

def record_doubao_cost(model, cost):

    doubao_cost.labels(
        model
    ).inc(cost)

# ==========================================
# 缓存统计
# ==========================================

_cache_hits = 0
_cache_miss = 0

def record_cache_hit():

    global _cache_hits

    _cache_hits += 1

    cache_hit_count.inc()

    _update_cache_ratio()

def record_cache_miss():

    global _cache_miss

    _cache_miss += 1

    cache_miss_count.inc()

    _update_cache_ratio()

def _update_cache_ratio():

    total = _cache_hits + _cache_miss

    if total > 0:

        cache_hit_ratio.set(_cache_hits / total)

# ==========================================
# 租户指标
# ==========================================

def update_tenant_quota(tenant_id, usage_ratio):

    tenant_quota_usage.labels(
        tenant_id
    ).set(usage_ratio)

# ==========================================
# 业务指标
# ==========================================

def record_conversation(tenant_id):

    conversation_count.labels(
        tenant_id
    ).inc()

def update_satisfaction(tenant_id, score):

    satisfaction_score.labels(
        tenant_id
    ).set(score)

def update_resolution_rate(tenant_id, rate):

    resolution_rate.labels(
        tenant_id
    ).set(rate)


def record_chat_source(source):

    chat_source_count.labels(
        source or "unknown"
    ).inc()


def record_rule_handler_hit(tenant_id, handler, intent, result_source):

    rule_handler_hit_count.labels(
        tenant_id or "unknown",
        handler or "unknown",
        intent or "unknown",
        result_source or "none"
    ).inc()


def record_rule_handler_duration(tenant_id, handler, intent, duration_seconds):

    rule_handler_duration.labels(
        tenant_id or "unknown",
        handler or "unknown",
        intent or "unknown"
    ).observe(max(0.0, float(duration_seconds or 0.0)))


def record_rule_handler_fallback(tenant_id, reason):

    rule_handler_fallback_count.labels(
        tenant_id or "unknown",
        reason or "unknown"
    ).inc()

# ==========================================
# Metrics Endpoint
# ==========================================

def metrics_endpoint():

    return Response(
        generate_latest(),
        mimetype=CONTENT_TYPE_LATEST
    )

# ==========================================
# 初始化
# ==========================================

def init_metrics(app):

    app.before_request(before_request)

    app.after_request(after_request)

    app.add_url_rule(
        "/metrics",
        "metrics",
        metrics_endpoint
    )