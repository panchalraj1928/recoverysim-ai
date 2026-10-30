import math
from typing import Any

import httpx

from app.core.config import settings
from app.core.exceptions import RecoverySimException
from app.llm.base import BaseLLMProvider

DEFAULT_GEMINI_CHAT_MODEL = "gemini-3.6-flash"
DEFAULT_GEMINI_EMBEDDING_MODEL = "gemini-embedding-001"
LEGACY_GEMINI_EMBEDDING_MODEL = "text-embedding-004"


def resolve_gemini_chat_model(model: str | None = None) -> str:
    """Resolves the active Gemini chat model from explicit arg or settings.LLM_MODEL."""
    if model and model.strip():
        return model.strip().removeprefix("models/")
    cfg_model = (settings.LLM_MODEL or "").strip().removeprefix("models/")
    if cfg_model and not cfg_model.startswith(("gpt-", "o1", "o3", "text-")):
        return cfg_model
    return DEFAULT_GEMINI_CHAT_MODEL


def resolve_gemini_embedding_model(embedding_model: str | None = None) -> str:
    """Resolves the active Gemini embedding model from explicit arg or settings."""
    if embedding_model and embedding_model.strip():
        return embedding_model.strip().removeprefix("models/")
    cfg_embed = (settings.EMBEDDING_MODEL or "").strip().removeprefix("models/")
    if cfg_embed and not cfg_embed.startswith(("text-embedding-3", "text-embedding-ada")):
        return cfg_embed
    if (settings.EMBEDDING_PROVIDER or "").strip().lower() == "gemini":
        return DEFAULT_GEMINI_EMBEDDING_MODEL
    return LEGACY_GEMINI_EMBEDDING_MODEL


def parse_gemini_error_response(response: httpx.Response) -> tuple[str, str, list[str]]:
    """Extracts (message, status, reasons) safely from a Gemini REST error response."""
    try:
        err_body = response.json().get("error", {})
        if isinstance(err_body, str):
            return err_body, "", []
        if not isinstance(err_body, dict):
            return "", "", []
        err_msg = str(err_body.get("message", "") or "")
        err_status = str(err_body.get("status", "") or "")
        details = err_body.get("details", [])
        reasons: list[str] = []
        if isinstance(details, list):
            for item in details:
                if isinstance(item, dict) and item.get("reason"):
                    reasons.append(str(item["reason"]))
        return err_msg, err_status, reasons
    except Exception:
        return "", "", []


class GeminiProvider(BaseLLMProvider):
    """Provider for Google Gemini models and embeddings via Gemini REST API."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        embedding_model: str | None = None,
        embedding_dimensions: int | None = None,
    ):
        self.api_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        self.model = resolve_gemini_chat_model(model)
        self.embedding_model = resolve_gemini_embedding_model(embedding_model)
        self.embedding_dimensions = (
            embedding_dimensions
            if embedding_dimensions is not None
            else settings.EMBEDDING_DIMENSIONS
        )

    def _ensure_api_key(self) -> None:
        if not self.api_key or not str(self.api_key).strip():
            raise RecoverySimException(
                "GEMINI_API_KEY is not configured.",
                code="LLM_CREDENTIALS_MISSING",
                status_code=503,
            )

    def _headers(self) -> dict[str, str]:
        self._ensure_api_key()
        return {
            "x-goog-api-key": str(self.api_key).strip(),
            "Content-Type": "application/json",
        }

    def _raise_for_error_response(
        self,
        response: httpx.Response,
        model_name: str,
        operation: str,
    ) -> None:
        err_msg, err_status, reasons = parse_gemini_error_response(response)
        err_msg_lower = err_msg.lower()

        if response.status_code == 429:
            is_quota = (
                "quota" in err_msg_lower
                or "billing" in err_msg_lower
                or "QUOTA_EXCEEDED" in reasons
                or "BILLING_DISABLED" in reasons
            )
            if is_quota:
                raise RecoverySimException(
                    "Google Gemini API quota exceeded. Please check quota allowances in Google AI Studio / Google Cloud Console.",
                    code="LLM_QUOTA_EXHAUSTED",
                    status_code=502,
                    details={
                        "provider": "gemini",
                        "error_status": err_status or "RESOURCE_EXHAUSTED",
                    },
                )

            retry_after_str = response.headers.get("retry-after")
            retry_after = (
                int(retry_after_str) if retry_after_str and retry_after_str.isdigit() else 60
            )
            raise RecoverySimException(
                "Gemini rate limit exceeded (429). Please wait a moment before retrying.",
                code="LLM_RATE_LIMIT",
                status_code=429,
                details={"retry_after_seconds": retry_after, "provider": "gemini"},
            )

        if (
            response.status_code in (401, 403)
            or "API_KEY_INVALID" in reasons
            or "api key not valid" in err_msg_lower
            or "invalid api key" in err_msg_lower
        ):
            raise RecoverySimException(
                f"Gemini authentication failed for {operation}. Please verify your GEMINI_API_KEY.",
                code="LLM_AUTHENTICATION_ERROR",
                status_code=502,
                details={"provider": "gemini", "reason": "API_KEY_INVALID"},
            )

        if (
            response.status_code == 404
            or "not found for api version" in err_msg_lower
            or "no longer available" in err_msg_lower
            or "is not supported for" in err_msg_lower
        ):
            raise RecoverySimException(
                f"Configured Gemini model '{model_name}' is unsupported or unavailable for {operation}.",
                code="LLM_MODEL_UNSUPPORTED",
                status_code=502,
                details={"provider": "gemini", "model": model_name, "operation": operation},
            )

        if response.status_code == 503:
            raise RecoverySimException(
                f"Gemini model '{model_name}' is temporarily unavailable due to high demand (503). Please retry shortly.",
                code="LLM_SERVICE_UNAVAILABLE",
                status_code=503,
                details={"provider": "gemini", "model": model_name},
            )

        if response.status_code >= 400:
            raise RecoverySimException(
                f"Gemini service returned HTTP {response.status_code}.",
                code="LLM_PROVIDER_ERROR",
                status_code=502,
                details={"provider": "gemini", "status_code": response.status_code},
            )

    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> str:
        self._ensure_api_key()
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        )

        contents = []
        if system_prompt:
            contents.append({"role": "user", "parts": [{"text": f"Instructions: {system_prompt}"}]})
        messages_prompt = contents + [{"role": "user", "parts": [{"text": prompt}]}]

        payload = {
            "contents": messages_prompt,
            "generationConfig": {
                "temperature": (
                    temperature if temperature is not None else settings.LLM_TEMPERATURE
                ),
                "maxOutputTokens": max_tokens or settings.LLM_MAX_TOKENS,
            },
        }

        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(url, headers=self._headers(), json=payload)
        except httpx.TimeoutException:
            raise RecoverySimException(
                "Gemini chat completion request timed out.",
                code="LLM_TIMEOUT",
                status_code=504,
            )
        except httpx.RequestError as exc:
            raise RecoverySimException(
                f"Unable to connect to Gemini service: {str(exc)}",
                code="LLM_NETWORK_ERROR",
                status_code=502,
            )

        if response.status_code >= 400:
            self._raise_for_error_response(response, self.model, "generateContent")

        try:
            data = response.json()
            parts = data["candidates"][0]["content"]["parts"]
            text_parts = [
                p["text"]
                for p in parts
                if isinstance(p, dict) and "text" in p and not p.get("thought", False)
            ]
            if not text_parts:
                text_parts = [p["text"] for p in parts if isinstance(p, dict) and "text" in p]
            if not text_parts:
                raise KeyError("No text parts found in Gemini response")
            return "\n".join(text_parts)
        except (KeyError, IndexError, TypeError, ValueError):
            raise RecoverySimException(
                "Unexpected response format from Gemini generateContent.",
                code="LLM_RESPONSE_INVALID",
                status_code=502,
            )

    def embed(self, texts: list[str]) -> list[list[float]]:
        self._ensure_api_key()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.embedding_model}:batchEmbedContents"
        supports_output_dim = self.embedding_model.startswith("gemini-embedding-")
        requests: list[dict[str, Any]] = []
        for t in texts:
            item: dict[str, Any] = {
                "model": f"models/{self.embedding_model}",
                "content": {"parts": [{"text": t}]},
            }
            if supports_output_dim and self.embedding_dimensions:
                item["outputDimensionality"] = self.embedding_dimensions
            requests.append(item)

        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(url, headers=self._headers(), json={"requests": requests})
        except httpx.TimeoutException:
            raise RecoverySimException(
                "Gemini embeddings request timed out.",
                code="LLM_TIMEOUT",
                status_code=504,
            )
        except httpx.RequestError as exc:
            raise RecoverySimException(
                f"Unable to connect to Gemini service: {str(exc)}",
                code="LLM_NETWORK_ERROR",
                status_code=502,
            )

        if response.status_code >= 400:
            self._raise_for_error_response(response, self.embedding_model, " embeddings")

        try:
            data = response.json()
            raw_vectors: list[list[float]] = [e["values"] for e in data["embeddings"]]
            if not supports_output_dim:
                return raw_vectors

            normalized_vectors: list[list[float]] = []
            for vec in raw_vectors:
                norm = math.sqrt(sum(v * v for v in vec))
                if norm > 0.0:
                    normalized_vectors.append([v / norm for v in vec])
                else:
                    normalized_vectors.append(vec)
            return normalized_vectors
        except (KeyError, IndexError, TypeError, ValueError):
            raise RecoverySimException(
                "Unexpected response format from Gemini batchEmbedContents.",
                code="LLM_RESPONSE_INVALID",
                status_code=502,
            )
