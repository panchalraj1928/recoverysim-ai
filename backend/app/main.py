from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings
from app.core.exception_handlers import (
    recoverysim_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.core.exceptions import RecoverySimException
from app.core.middleware import RequestCorrelationMiddleware
from app.lifespan import lifespan
from app.monitoring.metrics import get_latest_metrics

app = FastAPI(
    title=settings.PROJECT_NAME,
    version="0.1.0",
    description="AI-assisted disaster recovery, reliability testing, incident analysis, and recovery verification platform backend.",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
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
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# 3. Prometheus Metrics Endpoint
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
        "docs_url": "/docs",
        "health_check": f"{settings.API_V1_STR}/health",
    }


# 5. Include Versioned API Routes
app.include_router(api_router)
