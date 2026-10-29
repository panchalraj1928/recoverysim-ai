from fastapi import APIRouter

from app.core.config import settings
from app.schemas.common import HealthResponse
from app.utils.timestamps import utc_now_iso

router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["Health"])
def get_health() -> HealthResponse:
    """Liveness probe reporting backend application status."""
    return HealthResponse(
        status="healthy",
        version="0.1.0",
        environment=settings.ENVIRONMENT,
        timestamp=utc_now_iso(),
    )
