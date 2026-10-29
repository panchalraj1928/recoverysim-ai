from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

# Prometheus Metrics Definitions
HTTP_REQUESTS_TOTAL = Counter(
    "recoverysim_http_requests_total",
    "Total count of HTTP requests processed",
    ["method", "endpoint", "status_code"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "recoverysim_http_request_duration_seconds",
    "HTTP request latency duration in seconds",
    ["method", "endpoint"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
)

SIMULATIONS_EXECUTED_TOTAL = Counter(
    "recoverysim_simulations_executed_total",
    "Total count of simulated incident scenarios executed",
    ["scenario_type", "status"],
)

RECOVERY_ACTIONS_TOTAL = Counter(
    "recoverysim_recovery_actions_total",
    "Total count of disaster recovery actions authorized and executed",
    ["action_type", "status"],
)


def get_latest_metrics() -> tuple[bytes, str]:
    """Serializes recorded metrics into Prometheus exposition format."""
    return generate_latest(), CONTENT_TYPE_LATEST
