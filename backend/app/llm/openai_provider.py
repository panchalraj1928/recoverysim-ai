from typing import Any

import httpx

from app.core.config import settings
from app.core.exceptions import RecoverySimException
from app.llm.base import BaseLLMProvider


class OpenAIProvider(BaseLLMProvider):
    """Provider for OpenAI GPT models and embeddings using direct HTTPX calls."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key or settings.OPENAI_API_KEY
        self.model = model or settings.LLM_MODEL
        self.embedding_model = settings.EMBEDDING_MODEL

    def _headers(self) -> dict:
        if not self.api_key:
            raise RecoverySimException(
                "OPENAI_API_KEY is not configured.",
                code="LLM_CREDENTIALS_MISSING",
                status_code=503,
            )
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> str:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature if temperature is not None else settings.LLM_TEMPERATURE,
            "max_tokens": max_tokens or settings.LLM_MAX_TOKENS,
        }

        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
        except httpx.TimeoutException:
            raise RecoverySimException(
                "OpenAI chat completion request timed out.",
                code="LLM_TIMEOUT",
                status_code=504,
            )
        except httpx.RequestError as exc:
            raise RecoverySimException(
                f"Unable to connect to OpenAI service: {str(exc)}",
                code="LLM_NETWORK_ERROR",
                status_code=502,
            )

        if response.status_code == 429:
            try:
                err_body = response.json().get("error", {})
                err_code = err_body.get("code")
                err_type = err_body.get("type")
                err_msg = err_body.get("message", "")
            except Exception:
                err_code, err_type, err_msg = None, None, ""

            if (
                err_code == "credit_balance_exhausted"
                or err_type == "insufficient_quota"
                or "credits remaining" in err_msg.lower()
            ):
                raise RecoverySimException(
                    "OpenAI credit balance exhausted: insufficient quota remaining. Please add credits at platform.openai.com/settings/organization/billing.",
                    code="LLM_QUOTA_EXHAUSTED",
                    status_code=502,
                    details={"provider": "openai", "error_code": "credit_balance_exhausted"},
                )

            retry_after_str = response.headers.get("retry-after")
            retry_after = (
                int(retry_after_str) if retry_after_str and retry_after_str.isdigit() else 60
            )
            raise RecoverySimException(
                "OpenAI rate limit exceeded (429). Please wait a moment before retrying.",
                code="LLM_RATE_LIMIT",
                status_code=429,
                details={"retry_after_seconds": retry_after, "provider": "openai"},
            )
        elif response.status_code in (401, 403):
            raise RecoverySimException(
                "OpenAI authentication failed. Please verify your OPENAI_API_KEY.",
                code="LLM_AUTHENTICATION_ERROR",
                status_code=502,
            )
        elif response.status_code >= 400:
            raise RecoverySimException(
                f"OpenAI service returned HTTP {response.status_code}.",
                code="LLM_PROVIDER_ERROR",
                status_code=502,
            )

        try:
            data = response.json()
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError):
            raise RecoverySimException(
                "Unexpected response format from OpenAI chat completions.",
                code="LLM_RESPONSE_INVALID",
                status_code=502,
            )

    def embed(self, texts: list[str]) -> list[list[float]]:
        payload = {
            "model": self.embedding_model,
            "input": texts,
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(
                    "https://api.openai.com/v1/embeddings",
                    headers=self._headers(),
                    json=payload,
                )
        except httpx.TimeoutException:
            raise RecoverySimException(
                "OpenAI embeddings request timed out.",
                code="LLM_TIMEOUT",
                status_code=504,
            )
        except httpx.RequestError as exc:
            raise RecoverySimException(
                f"Unable to connect to OpenAI service: {str(exc)}",
                code="LLM_NETWORK_ERROR",
                status_code=502,
            )

        if response.status_code == 429:
            try:
                err_body = response.json().get("error", {})
                err_code = err_body.get("code")
                err_type = err_body.get("type")
                err_msg = err_body.get("message", "")
            except Exception:
                err_code, err_type, err_msg = None, None, ""

            if (
                err_code == "credit_balance_exhausted"
                or err_type == "insufficient_quota"
                or "credits remaining" in err_msg.lower()
            ):
                raise RecoverySimException(
                    "OpenAI credit balance exhausted: insufficient quota remaining. Please add credits at platform.openai.com/settings/organization/billing.",
                    code="LLM_QUOTA_EXHAUSTED",
                    status_code=502,
                    details={"provider": "openai", "error_code": "credit_balance_exhausted"},
                )

            retry_after_str = response.headers.get("retry-after")
            retry_after = (
                int(retry_after_str) if retry_after_str and retry_after_str.isdigit() else 60
            )
            raise RecoverySimException(
                "OpenAI rate limit exceeded (429). Please wait a moment before retrying.",
                code="LLM_RATE_LIMIT",
                status_code=429,
                details={"retry_after_seconds": retry_after, "provider": "openai"},
            )
        elif response.status_code in (401, 403):
            raise RecoverySimException(
                "OpenAI authentication failed for embeddings. Please verify your OPENAI_API_KEY.",
                code="LLM_AUTHENTICATION_ERROR",
                status_code=502,
            )
        elif response.status_code >= 400:
            raise RecoverySimException(
                f"OpenAI service returned HTTP {response.status_code}.",
                code="LLM_PROVIDER_ERROR",
                status_code=502,
            )

        try:
            data = response.json()
            return [item["embedding"] for item in data["data"]]
        except (KeyError, IndexError, TypeError, ValueError):
            raise RecoverySimException(
                "Unexpected response format from OpenAI embeddings.",
                code="LLM_RESPONSE_INVALID",
                status_code=502,
            )
