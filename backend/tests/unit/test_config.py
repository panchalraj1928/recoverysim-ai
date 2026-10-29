import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_default_values(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    settings = Settings(_env_file=None)
    assert settings.PROJECT_NAME == "RecoverySim AI Backend"
    assert settings.API_V1_STR == "/api/v1"
    assert settings.MAX_UPLOAD_SIZE_MB == 25
    assert ".md" in settings.ALLOWED_FILE_EXTENSIONS
    assert settings.ALLOW_EXTERNAL_MUTATIONS is False
    assert "recovery_api" in settings.DATABASE_URL
    assert settings.JWT_SECRET_KEY == "default-insecure-secret-key-change-in-production-32bytes!"


def test_cors_origins_parsing():
    settings = Settings(_env_file=None, CORS_ORIGINS="http://localhost:3000,http://foo.bar")
    assert "http://localhost:3000" in settings.CORS_ORIGINS
    assert "http://foo.bar" in settings.CORS_ORIGINS


def test_development_and_testing_allow_defaults(monkeypatch):
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    dev_settings = Settings(_env_file=None, ENVIRONMENT="development")
    assert dev_settings.ENVIRONMENT == "development"
    assert (
        dev_settings.JWT_SECRET_KEY == "default-insecure-secret-key-change-in-production-32bytes!"
    )
    assert "recovery_api" in dev_settings.DATABASE_URL

    test_settings = Settings(_env_file=None, ENVIRONMENT="testing")
    assert test_settings.ENVIRONMENT == "testing"


def test_production_rejects_default_jwt_secret(monkeypatch):
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            DATABASE_URL="postgresql+psycopg://recovery_api:prod_strong_pass_999@db:5432/recoverysim",
        )
    assert "Insecure or default JWT_SECRET_KEY is forbidden in production" in str(exc_info.value)


@pytest.mark.parametrize(
    "insecure_secret",
    [
        "default-insecure-secret-key-change-in-production-32bytes!",
        "change-this-to-a-secure-32-byte-hex-secret-in-production!",
        "secret",
        "supersecret",
        "changeme",
        "too-short-secret-key",
    ],
)
def test_production_rejects_known_insecure_or_short_jwt_secrets(insecure_secret):
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            JWT_SECRET_KEY=insecure_secret,
            DATABASE_URL="postgresql+psycopg://recovery_api:prod_strong_pass_999@db:5432/recoverysim",
        )
    assert "Insecure or default JWT_SECRET_KEY is forbidden in production" in str(exc_info.value)


def test_production_rejects_postgres_superuser_db_url():
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            JWT_SECRET_KEY="a" * 32,
            DATABASE_URL="postgresql+psycopg://postgres:postgres@db:5432/recoverysim",
        )
    assert "Connecting as superuser 'postgres' in production is forbidden" in str(exc_info.value)


def test_production_rejects_default_recovery_api_password():
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            JWT_SECRET_KEY="a" * 32,
            DATABASE_URL="postgresql+psycopg://recovery_api:recovery_api_password@db:5432/recoverysim",
        )
    assert (
        "Default insecure database password 'recovery_api_password' is forbidden in production"
        in str(exc_info.value)
    )


def test_production_accepts_valid_secure_config():
    valid_settings = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        JWT_SECRET_KEY="super_secure_random_production_jwt_key_32_chars!",
        DATABASE_URL="postgresql+psycopg://recovery_api:production_isolated_db_password_123@db:5432/recoverysim",
    )
    assert valid_settings.ENVIRONMENT == "production"
    assert valid_settings.JWT_SECRET_KEY == "super_secure_random_production_jwt_key_32_chars!"
    assert "recovery_api" in valid_settings.DATABASE_URL


def test_independent_llm_and_embedding_provider_settings():
    """
    Verifies that Settings allows independent configuration of LLM_PROVIDER and EMBEDDING_PROVIDER.
    """
    custom_settings = Settings(
        _env_file=None,
        LLM_PROVIDER="gemini",
        EMBEDDING_PROVIDER="openai",
    )
    assert custom_settings.LLM_PROVIDER == "gemini"
    assert custom_settings.EMBEDDING_PROVIDER == "openai"


def test_llm_factory_independent_provider_resolution(monkeypatch):
    """
    Verifies that LLMFactory.get_chat_model uses LLM_PROVIDER while
    LLMFactory.get_embedding_provider uses EMBEDDING_PROVIDER independently.
    """
    from app.core.config import settings
    from app.llm.adapters import (
        GeminiChatModelAdapter,
        LocalChatModelAdapter,
        OpenAIChatModelAdapter,
    )
    from app.llm.factory import LLMFactory
    from app.llm.gemini_provider import GeminiProvider
    from app.llm.local_provider import LocalLLMProvider
    from app.llm.openai_provider import OpenAIProvider

    # Case 1: Gemini chat + OpenAI embeddings
    monkeypatch.setattr(settings, "ENVIRONMENT", "testing")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-openai")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaSy-test-gemini")

    chat_model_gemini = LLMFactory.get_chat_model()
    embed_provider_openai = LLMFactory.get_embedding_provider()
    assert isinstance(chat_model_gemini, GeminiChatModelAdapter)
    assert isinstance(embed_provider_openai, OpenAIProvider)

    # Case 2: OpenAI chat + Local embeddings
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "local")

    chat_model_openai = LLMFactory.get_chat_model()
    embed_provider_local = LLMFactory.get_embedding_provider()
    assert isinstance(chat_model_openai, OpenAIChatModelAdapter)
    assert isinstance(embed_provider_local, LocalLLMProvider)

    # Case 3: Local chat + OpenAI embeddings
    monkeypatch.setattr(settings, "LLM_PROVIDER", "local")
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "openai")

    chat_model_local = LLMFactory.get_chat_model()
    embed_provider_openai2 = LLMFactory.get_embedding_provider()
    assert isinstance(chat_model_local, LocalChatModelAdapter)
    assert isinstance(embed_provider_openai2, OpenAIProvider)

    # Case 4: OpenAI chat + Gemini embeddings
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "gemini")

    chat_model_openai2 = LLMFactory.get_chat_model()
    embed_provider_gemini = LLMFactory.get_embedding_provider()
    assert isinstance(chat_model_openai2, OpenAIChatModelAdapter)
    assert isinstance(embed_provider_gemini, GeminiProvider)


def test_llm_factory_invalid_provider_names():
    """
    Verifies that invalid provider names raise RecoverySimException with code LLM_PROVIDER_INVALID (400)
    for both get_chat_model and get_embedding_provider.
    """
    from app.core.exceptions import RecoverySimException
    from app.llm.factory import LLMFactory

    with pytest.raises(RecoverySimException) as exc_chat:
        LLMFactory.get_chat_model("unsupported_claude_or_cohere")
    assert exc_chat.value.code == "LLM_PROVIDER_INVALID"
    assert exc_chat.value.status_code == 400

    with pytest.raises(RecoverySimException) as exc_embed:
        LLMFactory.get_embedding_provider("unsupported_embed_provider")
    assert exc_embed.value.code == "LLM_PROVIDER_INVALID"
    assert exc_embed.value.status_code == 400


def test_llm_factory_production_missing_credentials(monkeypatch):
    """
    Verifies that in production, missing credentials raise LLM_CREDENTIALS_MISSING (503)
    instead of falling back to offline LocalLLMProvider.
    """
    from app.core.config import settings
    from app.core.exceptions import RecoverySimException
    from app.llm.factory import LLMFactory

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")

    # OpenAI missing key in production
    with pytest.raises(RecoverySimException) as exc_openai_chat:
        LLMFactory.get_chat_model("openai")
    assert exc_openai_chat.value.code == "LLM_CREDENTIALS_MISSING"
    assert exc_openai_chat.value.status_code == 503

    with pytest.raises(RecoverySimException) as exc_openai_embed:
        LLMFactory.get_embedding_provider("openai")
    assert exc_openai_embed.value.code == "LLM_CREDENTIALS_MISSING"
    assert exc_openai_embed.value.status_code == 503

    # Gemini missing key in production
    with pytest.raises(RecoverySimException) as exc_gemini_chat:
        LLMFactory.get_chat_model("gemini")
    assert exc_gemini_chat.value.code == "LLM_CREDENTIALS_MISSING"
    assert exc_gemini_chat.value.status_code == 503

    with pytest.raises(RecoverySimException) as exc_gemini_embed:
        LLMFactory.get_embedding_provider("gemini")
    assert exc_gemini_embed.value.code == "LLM_CREDENTIALS_MISSING"
    assert exc_gemini_embed.value.status_code == 503


def test_provider_initialization_makes_zero_network_requests(monkeypatch):
    """
    Verifies that initializing LLM and embedding providers executes purely locally
    and makes ZERO external network/HTTP calls.
    """
    import httpx

    from app.core.config import settings
    from app.llm.factory import LLMFactory

    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-mock-offline-key")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaSy-mock-offline-key")

    network_calls: list[str] = []

    def mock_request(self, *args, **kwargs):
        network_calls.append(str(args))
        raise RuntimeError("External network call attempted during provider initialization!")

    monkeypatch.setattr(httpx.Client, "request", mock_request)
    monkeypatch.setattr(httpx.Client, "send", mock_request)

    # Initialize all provider variants
    chat_openai = LLMFactory.get_chat_model("openai")
    chat_gemini = LLMFactory.get_chat_model("gemini")
    chat_local = LLMFactory.get_chat_model("local")

    embed_openai = LLMFactory.get_embedding_provider("openai")
    embed_gemini = LLMFactory.get_embedding_provider("gemini")
    embed_local = LLMFactory.get_embedding_provider("local")

    assert chat_openai is not None
    assert chat_gemini is not None
    assert chat_local is not None
    assert embed_openai is not None
    assert embed_gemini is not None
    assert embed_local is not None
    assert len(network_calls) == 0


def test_database_url_driver_normalization():
    """
    Verifies that postgres:// and postgresql:// URLs are normalized to postgresql+psycopg://
    so SQLAlchemy uses psycopg v3 instead of legacy psycopg2.
    """
    from app.core.config import normalize_database_url

    s1 = Settings(
        _env_file=None,
        DATABASE_URL="postgres://recovery_api:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres",
    )
    assert s1.DATABASE_URL == (
        "postgresql+psycopg://recovery_api:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"
    )

    s2 = Settings(
        _env_file=None,
        DATABASE_URL="postgresql://recovery_api:pass@db.wopmempdlkevhvlyjrsx.supabase.co:5432/postgres",
    )
    assert s2.DATABASE_URL == (
        "postgresql+psycopg://recovery_api:pass@db.wopmempdlkevhvlyjrsx.supabase.co:5432/postgres"
    )

    assert normalize_database_url("sqlite:///./recoverysim_dev.db") == "sqlite:///./recoverysim_dev.db"
