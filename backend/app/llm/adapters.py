"""
Native LangChain ChatModel adapters for RecoverySim AI providers.

Provides BaseChatModel / SimpleChatModel implementations for:
- LocalChatModelAdapter: Deterministic mock responses for tests/offline
- OpenAIChatModelAdapter: OpenAI chat completions via HTTPX with secure credential handling
- GeminiChatModelAdapter: Google Gemini via REST API using header authentication (x-goog-api-key)
"""

from typing import Any

import httpx
from langchain_core.callbacks.manager import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import SimpleChatModel
from langchain_core.messages import BaseMessage
from pydantic import Field, PrivateAttr, SecretStr

from app.core.config import settings
from app.core.exceptions import RecoverySimException
from app.llm.gemini_provider import (
    DEFAULT_GEMINI_CHAT_MODEL,
    parse_gemini_error_response,
    resolve_gemini_chat_model,
)
from app.llm.local_provider import LocalLLMProvider

# Registry of persistent HTTPX clients created by adapters that require lifecycle cleanup
_persistent_clients: list[httpx.Client] = []


def register_persistent_client(client: httpx.Client) -> None:
    """Registers an adapter-created persistent client for application lifespan cleanup."""
    if client not in _persistent_clients:
        _persistent_clients.append(client)


def unregister_persistent_client(client: httpx.Client) -> None:
    """Removes a client from the persistent registry."""
    if client in _persistent_clients:
        _persistent_clients.remove(client)


def close_all_persistent_clients() -> None:
    """Closes all adapter-created persistent clients during application shutdown."""
    for client in list(_persistent_clients):
        try:
            if not client.is_closed:
                client.close()
        except Exception:
            pass
    _persistent_clients.clear()


class LocalChatModelAdapter(SimpleChatModel):
    """
    Local LangChain chat-model adapter for offline and testing environments.
    Deterministic completions matching LocalLLMProvider behavior.
    """

    dimension: int = 1536
    _provider: LocalLLMProvider = PrivateAttr()

    def __init__(self, dimension: int = 1536, **kwargs: Any):
        super().__init__(**kwargs)
        self.dimension = dimension
        self._provider = LocalLLMProvider(dimension=dimension)

    @property
    def _llm_type(self) -> str:
        return "local-chat"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {"dimension": self.dimension}

    def _call(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> str:
        system_text: str | None = None
        user_parts: list[str] = []
        for msg in messages:
            if msg.type == "system":
                system_text = str(msg.content)
            else:
                user_parts.append(str(msg.content))
        user_text = "\n\n".join(user_parts) if user_parts else ""
        return self._provider.generate(
            prompt=user_text,
            system_prompt=system_text,
            **kwargs,
        )


class OpenAIChatModelAdapter(SimpleChatModel):
    """
    Native LangChain ChatModel adapter for OpenAI chat completions.
    Uses direct HTTPX requests with secure credential handling and persistent connection pooling.
    """

    model: str = Field(default_factory=lambda: settings.LLM_MODEL)
    temperature: float = Field(default_factory=lambda: settings.LLM_TEMPERATURE)
    max_tokens: int = Field(default_factory=lambda: settings.LLM_MAX_TOKENS)
    api_key: SecretStr | None = None
    timeout: float = 30.0

    _client: httpx.Client | None = PrivateAttr(default=None)
    _caller_owned: bool = PrivateAttr(default=False)

    def __init__(
        self,
        api_key: str | SecretStr | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
        **kwargs: Any,
    ):
        resolved_key = api_key if api_key is not None else settings.OPENAI_API_KEY
        secret_key: SecretStr | None = None
        if isinstance(resolved_key, SecretStr):
            secret_key = resolved_key
        elif isinstance(resolved_key, str) and resolved_key.strip():
            secret_key = SecretStr(resolved_key.strip())

        model_data: dict[str, Any] = {
            "model": model or settings.LLM_MODEL,
            "temperature": temperature if temperature is not None else settings.LLM_TEMPERATURE,
            "max_tokens": max_tokens or settings.LLM_MAX_TOKENS,
            "api_key": secret_key,
            "timeout": timeout,
        }
        super().__init__(**model_data, **kwargs)

        if client is not None:
            self._client = client
            self._caller_owned = True
        elif transport is not None:
            self._client = httpx.Client(transport=transport, timeout=timeout)
            self._caller_owned = True
        else:
            self._client = None
            self._caller_owned = False

    @property
    def _llm_type(self) -> str:
        return "openai-chat"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }

    def _get_client(self) -> httpx.Client:
        if self._client is not None:
            if self._client.is_closed:
                if self._caller_owned:
                    raise RuntimeError("Injected HTTP client is closed.")
                self._client = httpx.Client(timeout=self.timeout)
                register_persistent_client(self._client)
            return self._client

        self._client = httpx.Client(timeout=self.timeout)
        self._caller_owned = False
        register_persistent_client(self._client)
        return self._client

    def close(self) -> None:
        if self._client is not None and not self._caller_owned:
            if not self._client.is_closed:
                self._client.close()
            unregister_persistent_client(self._client)
            self._client = None

    def _ensure_api_key(self) -> str:
        if not self.api_key or not self.api_key.get_secret_value().strip():
            raise RecoverySimException(
                "OPENAI_API_KEY is not configured.",
                code="LLM_CREDENTIALS_MISSING",
                status_code=503,
            )
        return self.api_key.get_secret_value()

    def _call(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> str:
        api_key = self._ensure_api_key()

        payload_messages = []
        for msg in messages:
            if msg.type == "system":
                payload_messages.append({"role": "system", "content": str(msg.content)})
            elif msg.type in ("human", "user"):
                payload_messages.append({"role": "user", "content": str(msg.content)})
            elif msg.type in ("ai", "assistant"):
                payload_messages.append({"role": "assistant", "content": str(msg.content)})
            else:
                role = getattr(msg, "role", "user")
                payload_messages.append({"role": role, "content": str(msg.content)})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": payload_messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if stop:
            payload["stop"] = stop

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        client = self._get_client()
        try:
            response = client.post(
                "https://api.openai.com/v1/chat/completions",
                headers=headers,
                json=payload,
            )
        except httpx.TimeoutException:
            raise RecoverySimException(
                "LLM provider request timed out.",
                code="LLM_TIMEOUT",
                status_code=504,
            )
        except httpx.RequestError:
            raise RecoverySimException(
                "Unable to connect to OpenAI service.",
                code="LLM_NETWORK_ERROR",
                status_code=502,
            )

        if response.status_code == 429:
            raise RecoverySimException(
                "LLM provider rate limit exceeded.",
                code="LLM_RATE_LIMIT",
                status_code=429,
            )
        elif response.status_code in (401, 403):
            raise RecoverySimException(
                "OpenAI authentication failed.",
                code="LLM_AUTH_FAILED",
                status_code=503,
            )
        elif response.status_code >= 400:
            raise RecoverySimException(
                f"OpenAI service error: HTTP {response.status_code}.",
                code="LLM_PROVIDER_ERROR",
                status_code=502,
            )

        try:
            data = response.json()
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError):
            raise RecoverySimException(
                "Malformed response from OpenAI provider.",
                code="LLM_RESPONSE_INVALID",
                status_code=502,
            )


class GeminiChatModelAdapter(SimpleChatModel):
    """
    Native LangChain ChatModel adapter for Google Gemini models via Gemini REST API.
    Uses header-based authentication (x-goog-api-key) and avoids leaking credentials in URLs.
    """

    model: str = Field(default_factory=lambda: DEFAULT_GEMINI_CHAT_MODEL)
    temperature: float = Field(default_factory=lambda: settings.LLM_TEMPERATURE)
    max_tokens: int = Field(default_factory=lambda: settings.LLM_MAX_TOKENS)
    api_key: SecretStr | None = None
    timeout: float = 30.0

    _client: httpx.Client | None = PrivateAttr(default=None)
    _caller_owned: bool = PrivateAttr(default=False)

    def __init__(
        self,
        api_key: str | SecretStr | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
        **kwargs: Any,
    ):
        resolved_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        secret_key: SecretStr | None = None
        if isinstance(resolved_key, SecretStr):
            secret_key = resolved_key
        elif isinstance(resolved_key, str) and resolved_key.strip():
            secret_key = SecretStr(resolved_key.strip())

        model_data: dict[str, Any] = {
            "model": resolve_gemini_chat_model(model),
            "temperature": temperature if temperature is not None else settings.LLM_TEMPERATURE,
            "max_tokens": max_tokens or settings.LLM_MAX_TOKENS,
            "api_key": secret_key,
            "timeout": timeout,
        }
        super().__init__(**model_data, **kwargs)

        if client is not None:
            self._client = client
            self._caller_owned = True
        elif transport is not None:
            self._client = httpx.Client(transport=transport, timeout=timeout)
            self._caller_owned = True
        else:
            self._client = None
            self._caller_owned = False

    @property
    def _llm_type(self) -> str:
        return "gemini-chat"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "temperature": self.temperature,
            "max_output_tokens": self.max_tokens,
        }

    def _get_client(self) -> httpx.Client:
        if self._client is not None:
            if self._client.is_closed:
                if self._caller_owned:
                    raise RuntimeError("Injected HTTP client is closed.")
                self._client = httpx.Client(timeout=self.timeout)
                register_persistent_client(self._client)
            return self._client

        self._client = httpx.Client(timeout=self.timeout)
        self._caller_owned = False
        register_persistent_client(self._client)
        return self._client

    def close(self) -> None:
        if self._client is not None and not self._caller_owned:
            if not self._client.is_closed:
                self._client.close()
            unregister_persistent_client(self._client)
            self._client = None

    def _ensure_api_key(self) -> str:
        if not self.api_key or not self.api_key.get_secret_value().strip():
            raise RecoverySimException(
                "GEMINI_API_KEY is not configured.",
                code="LLM_CREDENTIALS_MISSING",
                status_code=503,
            )
        return self.api_key.get_secret_value()

    def _call(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> str:
        api_key = self._ensure_api_key()

        contents = []
        for msg in messages:
            if msg.type == "system":
                contents.append(
                    {"role": "user", "parts": [{"text": f"Instructions: {msg.content}"}]}
                )
            elif msg.type in ("ai", "assistant"):
                contents.append({"role": "model", "parts": [{"text": str(msg.content)}]})
            else:
                contents.append({"role": "user", "parts": [{"text": str(msg.content)}]})

        generation_config: dict[str, Any] = {
            "temperature": self.temperature,
            "maxOutputTokens": self.max_tokens,
        }
        if stop:
            generation_config["stopSequences"] = stop

        payload = {
            "contents": contents,
            "generationConfig": generation_config,
        }

        # Header-based authentication: NEVER put credentials in URL
        headers = {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        }
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        )

        client = self._get_client()
        try:
            response = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException:
            raise RecoverySimException(
                "LLM provider request timed out.",
                code="LLM_TIMEOUT",
                status_code=504,
            )
        except httpx.RequestError:
            raise RecoverySimException(
                "Unable to connect to Gemini service.",
                code="LLM_NETWORK_ERROR",
                status_code=502,
            )

        if response.status_code >= 400:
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
                    "LLM provider rate limit exceeded.",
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
                    "Gemini authentication failed. Please verify your GEMINI_API_KEY.",
                    code="LLM_AUTH_FAILED",
                    status_code=503,
                    details={"provider": "gemini", "reason": "API_KEY_INVALID"},
                )

            if (
                response.status_code == 404
                or "not found for api version" in err_msg_lower
                or "no longer available" in err_msg_lower
                or "is not supported for" in err_msg_lower
            ):
                raise RecoverySimException(
                    f"Configured Gemini model '{self.model}' is unsupported or unavailable for generateContent.",
                    code="LLM_MODEL_UNSUPPORTED",
                    status_code=502,
                    details={"provider": "gemini", "model": self.model},
                )

            if response.status_code == 503:
                raise RecoverySimException(
                    f"Gemini model '{self.model}' is temporarily unavailable due to high demand (503). Please retry shortly.",
                    code="LLM_SERVICE_UNAVAILABLE",
                    status_code=503,
                    details={"provider": "gemini", "model": self.model},
                )

            raise RecoverySimException(
                f"Gemini service error: HTTP {response.status_code}.",
                code="LLM_PROVIDER_ERROR",
                status_code=502,
            )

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
                raise KeyError("No text parts in Gemini candidate")
            return "\n".join(text_parts)
        except (KeyError, IndexError, TypeError, ValueError):
            raise RecoverySimException(
                "Malformed response from Gemini provider.",
                code="LLM_RESPONSE_INVALID",
                status_code=502,
            )
