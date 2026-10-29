from typing import Any

import httpx


class PrometheusIntegration:
    """Queries Prometheus metric endpoints to verify service reliability and error rates."""

    def __init__(self, prometheus_url: str = "http://localhost:9090"):
        self.prometheus_url = prometheus_url.rstrip("/")

    def query_instant(self, query: str) -> dict[str, Any] | None:
        url = f"{self.prometheus_url}/api/v1/query"
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(url, params={"query": query})
                resp.raise_for_status()
                return resp.json().get("data", {})
        except Exception:
            return None
