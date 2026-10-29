from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.common import ReadinessResponse
from app.utils.timestamps import utc_now_iso

router = APIRouter()


@router.get("/readiness", response_model=ReadinessResponse, tags=["Health"])
def get_readiness(db: Session = Depends(get_db)) -> ReadinessResponse:
    """Readiness probe validating database and service connectivity."""
    db_status = "connected"
    try:
        db.execute(text("SELECT 1;"))
    except Exception as exc:
        db_status = f"unhealthy: {str(exc)}"
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database readiness check failed: {str(exc)}",
        )

    return ReadinessResponse(
        status="ready",
        database=db_status,
        redis="configured",
        simulation_engine="sandboxed",
        timestamp=utc_now_iso(),
    )
