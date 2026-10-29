import hashlib
import hmac
from typing import Any

import httpx


class WebhookIntegration:
    """Dispatches outbound alerts and verifies cryptographic signatures on inbound webhooks."""

    @staticmethod
    def verify_signature(payload_bytes: bytes, signature_header: str, secret: str) -> bool:
        if not signature_header or not secret:
            return False
        expected = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
        return hmac.compare_digest(f"sha256={expected}", signature_header)

    @staticmethod
    def dispatch_alert(webhook_url: str, payload: dict[str, Any], timeout: float = 5.0) -> bool:
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(webhook_url, json=payload)
                resp.raise_for_status()
                return True
        except Exception:
            return False
