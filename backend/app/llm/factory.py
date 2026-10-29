from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import settings
from app.core.exceptions import RecoverySimException
from app.llm.adapters import (
    GeminiChatModelAdapter,
    LocalChatModelAdapter,
    OpenAIChatModelAdapter,
)
from app.llm.base import BaseLLMProvider
from app.llm.gemini_provider import GeminiProvider
from app.llm.local_provider import LocalLLMProvider
from app.llm.openai_provider import OpenAIProvider


class LLMFactory:
    """Factory creating LLM & Embedding provider instances based on configuration."""

    @staticmethod
    def get_provider(provider_name: str | None = None) -> BaseLLMProvider:
        name = (provider_name or settings.LLM_PROVIDER).lower()

        if name == "openai":
            # If no API key is configured and we are in testing or development, fall back to LocalLLMProvider
            if not settings.OPENAI_API_KEY and settings.ENVIRONMENT in ("testing", "development"):
                return LocalLLMProvider(dimension=settings.EMBEDDING_DIMENSIONS)
            return OpenAIProvider()
        elif name == "gemini":
            if not settings.GEMINI_API_KEY and settings.ENVIRONMENT in ("testing", "development"):
                return LocalLLMProvider(dimension=settings.EMBEDDING_DIMENSIONS)
            return GeminiProvider()
        elif name in ("local", "mock", "test"):
            return LocalLLMProvider(dimension=settings.EMBEDDING_DIMENSIONS)
        else:
            return LocalLLMProvider(dimension=settings.EMBEDDING_DIMENSIONS)

    @staticmethod
    def get_embedding_provider(provider_name: str | None = None) -> BaseLLMProvider:
        """
        Creates an embedding provider instance based on EMBEDDING_PROVIDER configuration.
        Ensures embedding provider selection operates independently from LLM_PROVIDER.
        """
        name = (provider_name or settings.EMBEDDING_PROVIDER).lower()

        if name == "openai":
            if not settings.OPENAI_API_KEY:
                if settings.ENVIRONMENT in ("testing", "development"):
                    return LocalLLMProvider(dimension=settings.EMBEDDING_DIMENSIONS)
                raise RecoverySimException(
                    "OPENAI_API_KEY is not configured.",
                    code="LLM_CREDENTIALS_MISSING",
                    status_code=503,
                )
            return OpenAIProvider()
        elif name == "gemini":
            if not settings.GEMINI_API_KEY:
                if settings.ENVIRONMENT in ("testing", "development"):
                    return LocalLLMProvider(dimension=settings.EMBEDDING_DIMENSIONS)
                raise RecoverySimException(
                    "GEMINI_API_KEY is not configured.",
                    code="LLM_CREDENTIALS_MISSING",
                    status_code=503,
                )
            return GeminiProvider()
        elif name in ("local", "mock", "test"):
            return LocalLLMProvider(dimension=settings.EMBEDDING_DIMENSIONS)
        else:
            raise RecoverySimException(
                f"Unsupported embedding provider '{provider_name or settings.EMBEDDING_PROVIDER}'.",
                code="LLM_PROVIDER_INVALID",
                status_code=400,
            )

    @staticmethod
    def get_chat_model(provider_name: str | None = None, **kwargs: Any) -> BaseChatModel:
        """
        Creates a native LangChain BaseChatModel adapter instance based on configuration.
        Preserves dev/testing offline fallback while failing explicitly in production
        for missing credentials or unknown provider names.
        """
        name = (provider_name or settings.LLM_PROVIDER).lower()

        if name == "openai":
            api_key = kwargs.get("api_key") or settings.OPENAI_API_KEY
            if not api_key:
                if settings.ENVIRONMENT in ("testing", "development"):
                    return LocalChatModelAdapter(**kwargs)
                raise RecoverySimException(
                    "OPENAI_API_KEY is not configured.",
                    code="LLM_CREDENTIALS_MISSING",
                    status_code=503,
                )
            return OpenAIChatModelAdapter(**kwargs)

        elif name == "gemini":
            api_key = kwargs.get("api_key") or settings.GEMINI_API_KEY
            if not api_key:
                if settings.ENVIRONMENT in ("testing", "development"):
                    return LocalChatModelAdapter(**kwargs)
                raise RecoverySimException(
                    "GEMINI_API_KEY is not configured.",
                    code="LLM_CREDENTIALS_MISSING",
                    status_code=503,
                )
            return GeminiChatModelAdapter(**kwargs)

        elif name in ("local", "mock", "test"):
            return LocalChatModelAdapter(**kwargs)

        else:
            raise RecoverySimException(
                f"Unsupported LLM provider '{provider_name or settings.LLM_PROVIDER}'.",
                code="LLM_PROVIDER_INVALID",
                status_code=400,
            )
