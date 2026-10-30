from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(url: str) -> str:
    """
    Normalizes postgres:// or postgresql:// connection strings to postgresql+psycopg://
    so SQLAlchemy uses psycopg v3 instead of searching for legacy psycopg2.
    """
    if not isinstance(url, str):
        return url
    trimmed = url.strip()
    if trimmed.startswith("postgres://"):
        return "postgresql+psycopg://" + trimmed[len("postgres://") :]
    if trimmed.startswith("postgresql://"):
        return "postgresql+psycopg://" + trimmed[len("postgresql://") :]
    return trimmed


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Application & Runtime
    PROJECT_NAME: str = "RecoverySim AI Backend"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    API_V1_STR: str = "/api/v1"
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Security & Authentication
    JWT_SECRET_KEY: str = "default-insecure-secret-key-change-in-production-32bytes!"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    # Supabase Integration & Authentication
    AUTH_PROVIDER: str = "auto"  # "supabase" (strict), "migration", "auto", "local"
    SUPABASE_URL: str = ""
    SUPABASE_ANON_KEY: str = ""
    SUPABASE_JWT_SECRET: str = ""
    SUPABASE_JWT_AUDIENCE: str = "authenticated"
    SUPABASE_JWKS_URL: str = ""
    SUPABASE_ALLOWED_ALGORITHMS: list[str] = ["HS256", "RS256", "ES256"]
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    ALLOW_AUTO_ACCOUNT_LINKING: bool = False

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: str | list[str]) -> list[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, list):
            return v
        return ["http://localhost:3000", "http://127.0.0.1:3000"]

    # Database Configuration (Supabase PostgreSQL / SQLite fallback for tests)
    DATABASE_URL: str = (
        "postgresql+psycopg://recovery_api:recovery_api_password@localhost:5432/recoverysim"
    )
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 5
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800
    DB_ECHO: bool = False

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def validate_and_normalize_database_url(cls, v: str) -> str:
        return normalize_database_url(v)

    # Vector & Embeddings
    EMBEDDING_PROVIDER: str = "openai"  # openai, gemini, local
    EMBEDDING_MODEL: str = "text-embedding-3-small"
    EMBEDDING_DIMENSIONS: int = 1536
    VECTOR_SIMILARITY_THRESHOLD: float = 0.65
    VECTOR_TOP_K: int = 5

    # LLM Providers
    LLM_PROVIDER: str = "openai"
    OPENAI_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    LOCAL_LLM_URL: str = "http://localhost:11434/v1"
    LLM_MODEL: str = "gpt-4o-mini"
    LLM_TEMPERATURE: float = 0.2
    LLM_MAX_TOKENS: int = 2048

    # Redis & Background Tasks
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    CELERY_TASK_ALWAYS_EAGER: bool = False

    # Simulation Safety & Policies (CRITICAL: Disabled by default!)
    SIMULATION_ENABLED: bool = False
    SIMULATION_TIMEOUT_SECONDS: int = 60
    ALLOW_EXTERNAL_MUTATIONS: bool = False
    SIMULATION_SANDBOX_STRICT: bool = True

    # Document Ingestion & Storage Limits
    MAX_UPLOAD_SIZE_MB: int = 25
    ALLOWED_FILE_EXTENSIONS: list[str] = [".md", ".txt", ".pdf", ".json", ".yaml", ".yml"]
    DOCUMENT_CHUNK_SIZE: int = 1000
    DOCUMENT_CHUNK_OVERLAP: int = 150
    UPLOAD_RATE_LIMIT_PER_MINUTE: int = 10

    # Observability & Monitoring
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"
    METRICS_ENABLED: bool = True
    PROMETHEUS_MULTIPROC_DIR: str = "/tmp/prometheus_multiproc"
    TRACING_ENABLED: bool = False

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.ENVIRONMENT == "production":
            insecure_jwt_secrets = {
                "default-insecure-secret-key-change-in-production-32bytes!",
                "change-this-to-a-secure-32-byte-hex-secret-in-production!",
                "secret",
                "supersecret",
                "changeme",
                "",
            }
            if self.JWT_SECRET_KEY in insecure_jwt_secrets or len(self.JWT_SECRET_KEY) < 32:
                raise ValueError(
                    "Insecure or default JWT_SECRET_KEY is forbidden in production. "
                    "Provide a secure key with at least 32 characters via JWT_SECRET_KEY."
                )

            if self.DATABASE_URL.startswith("sqlite"):
                raise ValueError(
                    "SQLite DATABASE_URL is forbidden in production. "
                    "Configure a PostgreSQL connection string using the 'recovery_api' role."
                )

            db_url_lower = self.DATABASE_URL.lower()
            if "postgres:postgres@" in db_url_lower or "://postgres@" in db_url_lower:
                raise ValueError(
                    "Connecting as superuser 'postgres' in production is forbidden. "
                    "Use the restricted 'recovery_api' application role."
                )
            if "recovery_api_password" in db_url_lower:
                raise ValueError(
                    "Default insecure database password 'recovery_api_password' is forbidden in production. "
                    "Configure a secure password in DATABASE_URL."
                )
        return self


settings = Settings()
