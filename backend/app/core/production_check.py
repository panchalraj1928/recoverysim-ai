"""
Production environment validation for the RecoverySim AI backend (Render).

Reports misconfiguration by variable NAME and reason only. It never prints or logs variable
values, so it is safe to run in CI and in Render build/startup logs.

Usage (from the ``backend`` directory, with the production environment variables exported):

    python -m app.core.production_check

Exit code is 0 when there are no errors (warnings are allowed) and 1 otherwise.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from app.core.config import Settings

# Dimension of ``document_chunks.embedding`` created by Alembic revision 07442ea18c41.
DB_VECTOR_DIMENSIONS = 1536

SUPPORTED_AI_PROVIDERS = {"openai", "gemini", "local"}
SUPPORTED_AUTH_PROVIDERS = {"auto", "supabase", "migration", "legacy", "local"}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "db", "redis"}
DEFAULT_DEV_CORS_ORIGINS = {"http://localhost:3000", "http://127.0.0.1:3000"}
PLACEHOLDER_PATTERN = re.compile(r"REPLACE_ME|REPLACE_WITH|YOUR_", re.IGNORECASE)


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _is_https_url(value: str) -> bool:
    parts = urlsplit(value)
    return parts.scheme == "https" and bool(parts.hostname)


def validate_production_environment(s: Settings) -> ValidationReport:
    """Validates a Settings instance against production requirements without exposing values."""
    report = ValidationReport()
    err = report.errors.append
    warn = report.warnings.append

    # 0. Unreplaced template placeholders (names only; values are never printed)
    for name in type(s).model_fields:
        value = getattr(s, name, None)
        values = value if isinstance(value, list) else [value]
        if any(isinstance(v, str) and PLACEHOLDER_PATTERN.search(v) for v in values):
            err(
                f"{name} still contains a template placeholder (REPLACE_ME / REPLACE_WITH / YOUR_)."
            )

    # 1. Application environment
    if s.ENVIRONMENT != "production":
        err("ENVIRONMENT must be 'production' on Render.")
    if s.DEBUG:
        err("DEBUG must be false in production.")

    # 2. Database
    db_url = s.DATABASE_URL
    if db_url.startswith("sqlite"):
        err("DATABASE_URL must be a PostgreSQL URL; SQLite is forbidden in production.")
    else:
        try:
            parsed = make_url(db_url)
        except Exception:
            err("DATABASE_URL is not a parseable PostgreSQL connection URL.")
        else:
            if not parsed.drivername.startswith("postgresql"):
                err("DATABASE_URL must use the postgresql+psycopg driver.")
            host = (parsed.host or "").lower()
            if not host or host in LOCAL_HOSTS:
                err("DATABASE_URL must point to the Supabase host, not localhost/docker.")
            username = (parsed.username or "").lower()
            if username == "postgres" or username.startswith("postgres."):
                err("DATABASE_URL must use the restricted 'recovery_api' role, not 'postgres'.")
            elif not username.startswith("recovery_api"):
                warn("DATABASE_URL user is not 'recovery_api'; confirm it is a non-BYPASSRLS role.")
            if not parsed.password:
                err("DATABASE_URL must include the database role password.")
            elif "recovery_api_password" in db_url.lower():
                err("DATABASE_URL uses the default development password.")
            if host and host.startswith("db.") and host.endswith(".supabase.co"):
                warn(
                    "DATABASE_URL uses the direct Supabase host (IPv6-only on most plans). "
                    "Use the Supavisor pooler host (*.pooler.supabase.com) unless IPv4 add-on is on."
                )

    # 3. Authentication / Supabase
    if s.AUTH_PROVIDER not in SUPPORTED_AUTH_PROVIDERS:
        err(f"AUTH_PROVIDER must be one of {sorted(SUPPORTED_AUTH_PROVIDERS)}.")
    elif s.AUTH_PROVIDER != "supabase":
        warn("AUTH_PROVIDER is not 'supabase'; legacy local JWT login stays enabled.")

    if not s.SUPABASE_URL:
        err("SUPABASE_URL is required.")
    elif not _is_https_url(s.SUPABASE_URL) or not (
        urlsplit(s.SUPABASE_URL).hostname or ""
    ).endswith(".supabase.co"):
        err("SUPABASE_URL must look like https://<project-ref>.supabase.co.")

    if s.ALLOW_AUTO_ACCOUNT_LINKING and not s.SUPABASE_ANON_KEY:
        err("SUPABASE_ANON_KEY is required when ALLOW_AUTO_ACCOUNT_LINKING is true.")
    if s.ALLOW_AUTO_ACCOUNT_LINKING:
        warn("ALLOW_AUTO_ACCOUNT_LINKING is true; keep it false unless migrating legacy accounts.")
    if not s.SUPABASE_JWT_SECRET and "HS256" in s.SUPABASE_ALLOWED_ALGORITHMS:
        warn(
            "SUPABASE_JWT_SECRET is empty: HS256 Supabase tokens will be rejected. "
            "This is fine only if the project signs tokens with ES256/RS256 (JWKS)."
        )
    if s.SUPABASE_SERVICE_ROLE_KEY:
        warn("SUPABASE_SERVICE_ROLE_KEY is set but unused by the backend; remove it from Render.")

    # 4. JWT secret (also enforced by Settings, repeated here for a single clear report)
    if len(s.JWT_SECRET_KEY) < 32 or s.JWT_SECRET_KEY.startswith(
        ("default-insecure", "change-this")
    ):
        err("JWT_SECRET_KEY must be a unique random value of at least 32 characters.")

    # 5. CORS
    origins = set(s.CORS_ORIGINS)
    if "*" in origins:
        err("CORS_ORIGINS must not contain '*' because credentials are allowed.")
    non_local = {o for o in origins if o not in DEFAULT_DEV_CORS_ORIGINS and "localhost" not in o}
    if not non_local and not s.CORS_ORIGIN_REGEX:
        err("CORS_ORIGINS must list the production Vercel origin (https://<app>.vercel.app).")
    for origin in origins - {"*"}:
        if origin.startswith("http://") and "localhost" not in origin and "127.0.0.1" not in origin:
            err("CORS_ORIGINS contains a non-HTTPS origin.")
            break
    if s.CORS_ORIGIN_REGEX:
        try:
            re.compile(s.CORS_ORIGIN_REGEX)
        except re.error:
            err("CORS_ORIGIN_REGEX is not a valid regular expression.")
        else:
            if not (s.CORS_ORIGIN_REGEX.startswith("^") and s.CORS_ORIGIN_REGEX.endswith("$")):
                err("CORS_ORIGIN_REGEX must be anchored with ^ and $.")
            if s.CORS_ORIGIN_REGEX in {"^.*$", ".*", "^https://.*$"}:
                err("CORS_ORIGIN_REGEX is too permissive.")

    # 6. AI providers and embeddings
    for name, value in (
        ("LLM_PROVIDER", s.LLM_PROVIDER),
        ("EMBEDDING_PROVIDER", s.EMBEDDING_PROVIDER),
    ):
        if value not in SUPPORTED_AI_PROVIDERS:
            err(f"{name} must be one of {sorted(SUPPORTED_AI_PROVIDERS)}.")
        elif value == "local":
            err(f"{name}=local is a deterministic offline stub and is forbidden in production.")

    providers = {s.LLM_PROVIDER, s.EMBEDDING_PROVIDER}
    if "gemini" in providers and not s.GEMINI_API_KEY:
        err("GEMINI_API_KEY is required when LLM_PROVIDER or EMBEDDING_PROVIDER is 'gemini'.")
    if "openai" in providers and not s.OPENAI_API_KEY:
        err("OPENAI_API_KEY is required when LLM_PROVIDER or EMBEDDING_PROVIDER is 'openai'.")

    if s.LLM_PROVIDER == "gemini" and s.LLM_MODEL.lower().startswith(("gpt-", "o1", "o3")):
        err("LLM_MODEL is an OpenAI model name but LLM_PROVIDER is 'gemini'.")
    if s.EMBEDDING_PROVIDER == "gemini" and s.EMBEDDING_MODEL.lower().startswith(
        "text-embedding-3"
    ):
        err("EMBEDDING_MODEL is an OpenAI model name but EMBEDDING_PROVIDER is 'gemini'.")
    if s.EMBEDDING_DIMENSIONS != DB_VECTOR_DIMENSIONS:
        err(
            f"EMBEDDING_DIMENSIONS must be {DB_VECTOR_DIMENSIONS} to match the database "
            "document_chunks.embedding vector column."
        )

    # 7. Upload limits
    if s.MAX_UPLOAD_SIZE_MB <= 0:
        err("MAX_UPLOAD_SIZE_MB must be greater than 0.")
    if s.DOCUMENT_CHUNK_OVERLAP >= s.DOCUMENT_CHUNK_SIZE:
        err("DOCUMENT_CHUNK_OVERLAP must be smaller than DOCUMENT_CHUNK_SIZE.")

    # 8. Safety flags
    if s.ALLOW_EXTERNAL_MUTATIONS:
        err("ALLOW_EXTERNAL_MUTATIONS must be false.")
    if not s.SIMULATION_SANDBOX_STRICT:
        err("SIMULATION_SANDBOX_STRICT must be true.")

    # 9. Optional Redis (never an error: the app falls back to in-memory rate limiting)
    if s.REDIS_URL:
        redis_parts = urlsplit(s.REDIS_URL)
        if redis_parts.scheme not in {"redis", "rediss"}:
            warn("REDIS_URL should start with redis:// or rediss://.")
        elif (redis_parts.hostname or "").lower() in LOCAL_HOSTS:
            warn(
                "REDIS_URL points to localhost; Redis is unavailable on Render, so upload rate "
                "limiting runs in-memory per instance. Set an Upstash rediss:// URL or ignore."
            )

    return report


def format_report(report: ValidationReport) -> str:
    lines = [f"[ERROR] {m}" for m in report.errors] + [f"[WARN]  {m}" for m in report.warnings]
    status = "PASS" if report.ok else "FAIL"
    lines.append(
        f"Production environment check: {status} ({len(report.errors)} error(s), "
        f"{len(report.warnings)} warning(s))"
    )
    return "\n".join(lines)


def main() -> int:
    from app.core.config import settings

    report = validate_production_environment(settings)
    print(format_report(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
