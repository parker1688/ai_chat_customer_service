import time
from flask import request, g

from prometheus_client import Counter, Histogram, Gauge, generate_latest


REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP Requests",
    ["method", "endpoint"]
)

REQUEST_LATENCY = Histogram(
    "http_request_latency_seconds",
    "Request latency",
    ["endpoint"]
)

ACTIVE_REQUESTS = Gauge(
    "active_requests",
    "Active requests"
)


def before_request():

    g.start_time = time.time()

    ACTIVE_REQUESTS.inc()


def after_request(response):

    ACTIVE_REQUESTS.dec()

    latency = time.time() - g.start_time

    REQUEST_COUNT.labels(
        request.method,
        request.path
    ).inc()

    REQUEST_LATENCY.labels(
        request.path
    ).observe(latency)

    return response


def metrics_endpoint():

    return generate_latest()


def init_metrics(app):

    app.before_request(before_request)
    app.after_request(after_request)

    app.add_url_rule(
        "/metrics",
        "metrics",
        metrics_endpoint
    )