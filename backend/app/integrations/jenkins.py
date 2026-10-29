from typing import Any

import httpx

from app.core.exceptions import RecoverySimException


class JenkinsIntegration:
    """Isolated adapter for triggering allowlisted Jenkins recovery or verification jobs."""

    def __init__(self, base_url: str, username: str | None = None, api_token: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.auth: Any = (username, api_token) if username and api_token else None

    def trigger_job(self, job_name: str, parameters: dict[str, Any] | None = None) -> bool:
        if not self.base_url:
            raise RecoverySimException(
                "Jenkins base URL not configured.",
                code="INTEGRATION_CONFIG_MISSING",
                status_code=503,
            )

        url = f"{self.base_url}/job/{job_name}/buildWithParameters"
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(url, auth=self.auth, data=parameters or {})
            resp.raise_for_status()
            return True
