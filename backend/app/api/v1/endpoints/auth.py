from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import AuthorizationError
from app.db.session import get_db
from app.schemas.auth import LoginRequest, RegisterRequest, Token
from app.services.auth_service import AuthService

router = APIRouter()

# Mirrors app.core.security.decode_access_token: legacy (non-Supabase) tokens are only honored
# for these providers, so credential login/registration must be closed for 'supabase' mode.
LOCAL_AUTH_ENABLED_PROVIDERS = ("auto", "migration", "legacy", "local")


def require_local_auth_enabled() -> None:
    """Rejects local credential endpoints when AUTH_PROVIDER enforces Supabase Auth only."""
    if settings.AUTH_PROVIDER not in LOCAL_AUTH_ENABLED_PROVIDERS:
        raise AuthorizationError(
            "Local credential authentication is disabled. Please use Supabase Auth."
        )


@router.post(
    "/login",
    response_model=Token,
    tags=["Auth"],
    dependencies=[Depends(require_local_auth_enabled)],
)
def login(request: LoginRequest, db: Session = Depends(get_db)) -> Token:
    """Authenticates credentials and returns a signed JWT access token."""
    service = AuthService(db)
    _, token = service.authenticate_user(request)
    return token


@router.post(
    "/register",
    response_model=Token,
    status_code=status.HTTP_201_CREATED,
    tags=["Auth"],
    dependencies=[Depends(require_local_auth_enabled)],
)
def register(request: RegisterRequest, db: Session = Depends(get_db)) -> Token:
    """Registers a new user, assigns them to a workspace, and returns a JWT token."""
    service = AuthService(db)
    _, token = service.register_user(request)
    return token
