from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError
from app.core.security import decode_supabase_token, is_supabase_email_verified
from app.db.session import get_db
from app.schemas.onboarding import OnboardingResponse, OnboardingWorkspaceRequest
from app.services.audit_service import AuditService
from app.services.onboarding_service import OnboardingService

router = APIRouter()
bearer_scheme = HTTPBearer(auto_error=False)


def get_authenticated_supabase_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any]:
    """
    Validates the caller's Supabase JWT access token and verifies email confirmation.
    Used exclusively for pre-onboarding endpoints before a public.users row exists.
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    claims = decode_supabase_token(token)

    # Strictly verify that email has been confirmed in Supabase Auth (server-attested claims)
    if not is_supabase_email_verified(claims, token=token):
        raise AuthenticationError("Email address must be confirmed before onboarding.")

    return claims


@router.post(
    "/workspace",
    response_model=OnboardingResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Onboarding"],
)
def onboard_workspace(
    request: OnboardingWorkspaceRequest,
    response: Response,
    claims: dict[str, Any] = Depends(get_authenticated_supabase_claims),
    db: Session = Depends(get_db),
) -> OnboardingResponse:
    """
    Onboards an authenticated, email-confirmed Supabase user into RecoverySim AI.
    Atomically creates their initial workspace and provisions their admin profile.
    If the user has already onboarded, idempotently returns their existing workspace with HTTP 200.
    """
    service = OnboardingService(db)
    result = service.onboard_initial_workspace(claims=claims, request=request)
    if result.already_onboarded:
        response.status_code = status.HTTP_200_OK
    else:
        db.info["current_user_id"] = result.user_id
        if db.bind and db.bind.dialect.name == "postgresql":
            from sqlalchemy import text

            db.execute(
                text("SELECT set_config('app.current_user_id', :uid, true)"),
                {"uid": result.user_id},
            )
        AuditService(db).log_action(
            workspace_id=result.workspace_id,
            action="workspace.onboarded",
            resource_type="workspace",
            resource_id=result.workspace_id,
            user_id=result.user_id,
            details={
                "workspace_name": result.workspace_name,
                "workspace_slug": result.workspace_slug,
                "email": result.email,
            },
        )
    return result
