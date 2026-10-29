from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.auth import LoginRequest, RegisterRequest, Token
from app.services.auth_service import AuthService

router = APIRouter()


@router.post("/login", response_model=Token, tags=["Auth"])
def login(request: LoginRequest, db: Session = Depends(get_db)) -> Token:
    """Authenticates credentials and returns a signed JWT access token."""
    service = AuthService(db)
    _, token = service.authenticate_user(request)
    return token


@router.post("/register", response_model=Token, status_code=status.HTTP_201_CREATED, tags=["Auth"])
def register(request: RegisterRequest, db: Session = Depends(get_db)) -> Token:
    """Registers a new user, assigns them to a workspace, and returns a JWT token."""
    service = AuthService(db)
    _, token = service.register_user(request)
    return token
