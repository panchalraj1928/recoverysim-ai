import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from fastapi import FastAPI, Response  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from app.api.router import api_router  # noqa: E402
from app.api.v1.endpoints.health import get_health  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.exception_handlers import (  # noqa: E402
    recoverysim_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.core.exceptions import RecoverySimException  # noqa: E402
from app.core.middleware import RequestCorrelationMiddleware  # noqa: E402
from app.lifespan import lifespan  # noqa: E402
from app.monitoring.metrics import get_latest_metrics  # noqa: E402
from app.schemas.common import HealthResponse  # noqa: E402

_IS_PRODUCTION = settings.ENVIRONMENT == "production"

app = FastAPI(
    title=settings.PROJECT_NAME,
    version="0.1.0",
    description="AI-assisted disaster recovery, reliability testing, incident analysis, and recovery verification platform backend.",
    lifespan=lifespan,
    # Interactive docs and the OpenAPI schema are not served publicly in production.
    docs_url=None if _IS_PRODUCTION else "/docs",
    redoc_url=None if _IS_PRODUCTION else "/redoc",
    openapi_url=None if _IS_PRODUCTION else "/openapi.json",
)

# 1. Custom Exceptions & Standardization Handlers
app.add_exception_handler(RecoverySimException, recoverysim_exception_handler)  # type: ignore[arg-type]
app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
app.add_exception_handler(Exception, unhandled_exception_handler)  # type: ignore[arg-type]

# 2. Middlewares
app.add_middleware(RequestCorrelationMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=settings.CORS_ORIGIN_REGEX or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# 3. Root Health Probe & Prometheus Metrics Endpoint
@app.get("/health", response_model=HealthResponse, tags=["Health"], include_in_schema=False)
def root_health_endpoint() -> HealthResponse:
    return get_health()


@app.get("/metrics", tags=["Monitoring"], include_in_schema=False)
@app.get("/api/metrics", tags=["Monitoring"], include_in_schema=False)
def metrics_endpoint() -> Response:
    metrics_data, content_type = get_latest_metrics()
    return Response(content=metrics_data, media_type=content_type)


# 4. Root Endpoint
@app.get("/", tags=["Root"])
@app.get("/api", tags=["Root"], include_in_schema=False)
def root():
    return {
        "name": settings.PROJECT_NAME,
        "version": "0.1.0",
        "environment": settings.ENVIRONMENT,
        "docs_url": None if _IS_PRODUCTION else "/docs",
        "health_check": f"{settings.API_V1_STR}/health",
    }


# 5. Include Versioned API Routes
app.include_router(api_router)
