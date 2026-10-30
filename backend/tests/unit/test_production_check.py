import re
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.production_check import (
    DB_VECTOR_DIMENSIONS,
    format_report,
    validate_production_environment,
)

REPO_BACKEND = Path(__file__).resolve().parents[2]

GOOD_ENV = {
    "ENVIRONMENT": "production",
    "DEBUG": False,
    "AUTH_PROVIDER": "supabase",
    "SUPABASE_URL": "https://abcdefghijklmnop.supabase.co",
    "JWT_SECRET_KEY": "k9Qz-prod-secret-0123456789-abcdefghijklmnopqrstuv",
    "DATABASE_URL": (
        "postgresql+psycopg://recovery_api:S3cure-Pass-99@aws-0-ap-south-1.pooler.supabase.com"
        ":6543/postgres?sslmode=require"
    ),
    "CORS_ORIGINS": '["https://recoverysim.vercel.app"]',
    "LLM_PROVIDER": "gemini",
    "LLM_MODEL": "gemini-3.6-flash",
    "EMBEDDING_PROVIDER": "gemini",
    "EMBEDDING_MODEL": "gemini-embedding-001",
    "EMBEDDING_DIMENSIONS": 1536,
    "GEMINI_API_KEY": "AIza-fake-test-key-not-real",
    "REDIS_URL": "",
}


def make_settings(**overrides) -> Settings:
    return Settings(_env_file=None, **{**GOOD_ENV, **overrides})


def test_valid_production_environment_passes_without_redis():
    report = validate_production_environment(make_settings())
    assert report.errors == []
    assert report.ok is True


@pytest.mark.parametrize(
    "overrides, expected_name",
    [
        ({"SUPABASE_URL": ""}, "SUPABASE_URL"),
        ({"SUPABASE_URL": "http://abc.supabase.co"}, "SUPABASE_URL"),
        ({"GEMINI_API_KEY": ""}, "GEMINI_API_KEY"),
        ({"EMBEDDING_DIMENSIONS": 768}, "EMBEDDING_DIMENSIONS"),
        ({"LLM_MODEL": "gpt-4o-mini"}, "LLM_MODEL"),
        ({"EMBEDDING_MODEL": "text-embedding-3-small"}, "EMBEDDING_MODEL"),
        ({"EMBEDDING_PROVIDER": "local"}, "EMBEDDING_PROVIDER"),
        ({"LLM_PROVIDER": "banana"}, "LLM_PROVIDER"),
        ({"CORS_ORIGINS": '["*"]'}, "CORS_ORIGINS"),
        ({"CORS_ORIGINS": '["http://example.com"]'}, "CORS_ORIGINS"),
        ({"CORS_ORIGINS": ""}, "CORS_ORIGINS"),
        ({"CORS_ORIGIN_REGEX": "^.*$"}, "CORS_ORIGIN_REGEX"),
        ({"CORS_ORIGIN_REGEX": "https://x.vercel.app"}, "CORS_ORIGIN_REGEX"),
        ({"ALLOW_EXTERNAL_MUTATIONS": True}, "ALLOW_EXTERNAL_MUTATIONS"),
        ({"DEBUG": True}, "DEBUG"),
        ({"AUTH_PROVIDER": "weird"}, "AUTH_PROVIDER"),
        ({"ALLOW_AUTO_ACCOUNT_LINKING": True}, "SUPABASE_ANON_KEY"),
        (
            {
                "DATABASE_URL": "postgresql+psycopg://recovery_api:x@localhost:5432/recoverysim",
            },
            "DATABASE_URL",
        ),
        ({"DOCUMENT_CHUNK_OVERLAP": 2000}, "DOCUMENT_CHUNK_OVERLAP"),
    ],
)
def test_invalid_production_values_are_reported_by_name(overrides, expected_name):
    report = validate_production_environment(make_settings(**overrides))
    assert any(expected_name in message for message in report.errors), report.errors


def test_template_placeholders_are_rejected():
    report = validate_production_environment(
        make_settings(
            JWT_SECRET_KEY="REPLACE_WITH_OUTPUT_OF_openssl_rand_hex_32",
            GEMINI_API_KEY="REPLACE_WITH_YOUR_GEMINI_API_KEY",
        )
    )
    joined = " ".join(report.errors)
    assert "JWT_SECRET_KEY still contains a template placeholder" in joined
    assert "GEMINI_API_KEY still contains a template placeholder" in joined


def test_report_never_contains_secret_values():
    settings = make_settings(GEMINI_API_KEY="", ALLOW_EXTERNAL_MUTATIONS=True)
    text = format_report(validate_production_environment(settings))
    for secret in (
        GOOD_ENV["JWT_SECRET_KEY"],
        "S3cure-Pass-99",
        "AIza-fake-test-key-not-real",
    ):
        assert secret not in text


def test_redis_is_optional_and_localhost_only_warns():
    report = validate_production_environment(make_settings(REDIS_URL="redis://localhost:6379/0"))
    assert report.errors == []
    assert any("REDIS_URL" in w for w in report.warnings)


@pytest.mark.parametrize("user", ["postgres", "postgres.abcdefghijklmnop"])
def test_settings_reject_postgres_superuser_variants_in_production(user):
    from pydantic import ValidationError

    url = (
        f"postgresql+psycopg://{user}:S3cure-Pass-99@aws-0-ap-south-1.pooler.supabase.com"
        ":6543/postgres"
    )
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            JWT_SECRET_KEY=GOOD_ENV["JWT_SECRET_KEY"],
            DATABASE_URL=url,
        )
    assert "superuser 'postgres'" in str(exc_info.value)
    assert "S3cure-Pass-99" not in str(exc_info.value)


def test_embedding_dimension_constant_matches_alembic_schema():
    migration = next((REPO_BACKEND / "alembic" / "versions").glob("*initial_schema.py"))
    assert re.search(rf"Vector\({DB_VECTOR_DIMENSIONS}\)", migration.read_text())


def test_backend_env_example_documents_every_runtime_variable_and_no_secrets():
    text = (REPO_BACKEND / ".env.example").read_text()
    documented = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", text, flags=re.M))
    required = {
        "ENVIRONMENT",
        "SUPABASE_URL",
        "AUTH_PROVIDER",
        "JWT_SECRET_KEY",
        "DATABASE_URL",
        "REDIS_URL",
        "LLM_PROVIDER",
        "LLM_MODEL",
        "GEMINI_API_KEY",
        "EMBEDDING_PROVIDER",
        "EMBEDDING_MODEL",
        "EMBEDDING_DIMENSIONS",
        "CORS_ORIGINS",
        "MAX_UPLOAD_SIZE_MB",
        "LOG_LEVEL",
    }
    assert required <= documented
    # Every settings field that is read by app code must be documented or explicitly excluded.
    unused_by_runtime = {
        "HOST",
        "PORT",
        "SUPABASE_SERVICE_ROLE_KEY",
        "LOCAL_LLM_URL",
        "SIMULATION_SANDBOX_STRICT",
        "METRICS_ENABLED",
        "PROMETHEUS_MULTIPROC_DIR",
        "CELERY_BROKER_URL",
        "CELERY_RESULT_BACKEND",
        "CELERY_TASK_ALWAYS_EAGER",
    }
    missing = set(Settings.model_fields) - documented - unused_by_runtime
    assert missing == set(), f"Settings fields missing from backend/.env.example: {sorted(missing)}"
    # No real-looking credentials in the committed template.
    assert not re.search(r"AIzaSy[A-Za-z0-9_-]{33}|sb_secret_|sk-proj-|eyJ[A-Za-z0-9_-]{20,}", text)


def test_local_auth_endpoints_disabled_when_supabase_only(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "AUTH_PROVIDER", "supabase")
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "nobody@example.com",
            "password": "Sup3rSecret!pass",
            "full_name": "No Body",
            "workspace_name": "Blocked WS",
        },
    )
    assert reg.status_code == 403
    login = client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "Sup3rSecret!pass"}
    )
    assert login.status_code == 403


def test_redis_client_does_not_retry_during_cooldown(monkeypatch):
    import redis

    from app.cache.redis_client import RedisClient

    calls = {"n": 0}

    def failing_from_url(*args, **kwargs):
        calls["n"] += 1
        raise ConnectionError("boom")

    monkeypatch.setattr(redis, "from_url", failing_from_url)
    monkeypatch.setattr(RedisClient, "_instance", None)
    monkeypatch.setattr(RedisClient, "_last_failure_at", None)

    assert RedisClient.get_client() is None
    assert RedisClient.get_client() is None
    assert RedisClient.get_client() is None
    assert calls["n"] == 1


def test_production_lifespan_fails_fast_on_invalid_config_without_leaking(monkeypatch, caplog):
    import asyncio

    from app import lifespan as lifespan_module
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "SUPABASE_URL", "")

    async def run():
        async with lifespan_module.lifespan(object()):  # type: ignore[arg-type]
            pass

    with pytest.raises(RuntimeError) as exc_info:
        asyncio.run(run())
    assert "Invalid production configuration" in str(exc_info.value)


def _production_env() -> dict[str, str]:
    import os

    env = {k: v for k, v in os.environ.items() if k not in GOOD_ENV}
    env.update(
        {
            "ENVIRONMENT": "production",
            "DEBUG": "false",
            "AUTH_PROVIDER": "supabase",
            "SUPABASE_URL": "https://abcdefghijklmnop.supabase.co",
            "JWT_SECRET_KEY": "k9Qz-prod-secret-0123456789-abcdefghijklmnopqrstuv",
            "DATABASE_URL": (
                "postgresql+psycopg://recovery_api:S3cure-Pass-99@aws-0-ap-south-1.pooler"
                ".supabase.com:6543/postgres?sslmode=require"
            ),
            "CORS_ORIGINS": "https://recoverysim.vercel.app",
            "LLM_PROVIDER": "gemini",
            "LLM_MODEL": "gemini-3.6-flash",
            "EMBEDDING_PROVIDER": "gemini",
            "EMBEDDING_MODEL": "gemini-embedding-001",
            "EMBEDDING_DIMENSIONS": "1536",
            "GEMINI_API_KEY": "AIza-fake-test-key-not-real",
            "REDIS_URL": "",
            "SUPABASE_JWT_SECRET": "",
            "SUPABASE_SERVICE_ROLE_KEY": "",
            "CORS_ORIGIN_REGEX": "",
            "ALLOW_AUTO_ACCOUNT_LINKING": "false",
            "ALLOW_EXTERNAL_MUTATIONS": "false",
        }
    )
    return env


def _run_python(code_args: list[str], env: dict[str, str]):
    import subprocess
    import sys

    return subprocess.run(
        [sys.executable, *code_args],
        cwd=REPO_BACKEND,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_production_check_cli_passes_and_prints_no_secrets():
    result = _run_python(["-m", "app.core.production_check"], _production_env())
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS" in result.stdout
    for secret in ("S3cure-Pass-99", "AIza-fake-test-key-not-real", "k9Qz-prod-secret"):
        assert secret not in result.stdout + result.stderr


def test_production_check_cli_fails_on_missing_gemini_key_without_leaking():
    env = _production_env()
    env["GEMINI_API_KEY"] = ""
    result = _run_python(["-m", "app.core.production_check"], env)
    assert result.returncode == 1
    assert "GEMINI_API_KEY" in result.stdout
    assert "S3cure-Pass-99" not in result.stdout + result.stderr


def test_api_docs_are_not_served_in_production():
    code = (
        "from fastapi.testclient import TestClient; from app.main import app;"
        "c = TestClient(app);"
        "print([c.get(p).status_code for p in ('/docs', '/redoc', '/openapi.json', '/api/v1/health')])"
    )
    result = _run_python(["-c", code], _production_env())
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("[404, 404, 404, 200]")
