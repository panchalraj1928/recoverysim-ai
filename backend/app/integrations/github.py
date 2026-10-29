from typing import Any

import httpx

from app.core.exceptions import RecoverySimException


class GitHubIntegration:
    """Isolated adapter for GitHub repository and workflow dispatch operations."""

    def __init__(self, token: str | None = None):
        self.token = token
        self.base_url = "https://api.github.com"

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/vnd.github.v3+json"}
        if self.token:
            headers["Authorization"] = f"token {self.token}"
        return headers

    def trigger_workflow_dispatch(
        self,
        owner: str,
        repo: str,
        workflow_id: str,
        ref: str = "main",
        inputs: dict[str, Any] | None = None,
    ) -> bool:
        """Triggers an allowlisted repository workflow dispatch."""
        if not self.token:
            raise RecoverySimException(
                "GitHub token is not configured.",
                code="INTEGRATION_CONFIG_MISSING",
                status_code=503,
            )

        url = f"{self.base_url}/repos/{owner}/{repo}/actions/workflows/{workflow_id}/dispatches"
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                url, headers=self._headers(), json={"ref": ref, "inputs": inputs or {}}
            )
            resp.raise_for_status()
            return True
