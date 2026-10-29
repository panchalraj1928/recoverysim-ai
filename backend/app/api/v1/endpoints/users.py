from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.db.session import get_db
from app.dependencies import get_current_active_user, get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.user import UserResponse, UserUpdate
from app.services.user_service import UserService

router = APIRouter()


@router.get("/me", response_model=UserResponse, tags=["Users"])
def get_current_user_profile(
    current_user: User = Depends(get_current_active_user),
) -> UserResponse:
    """Returns the authenticated user's profile information."""
    return UserResponse.model_validate(current_user)


@router.get("/", response_model=list[UserResponse], tags=["Users"])
def list_workspace_users(
    skip: int = 0,
    limit: int = 100,
    workspace_id: str = Depends(get_current_workspace_id),
    _: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> list[UserResponse]:
    """Lists all users belonging to the caller's workspace."""
    service = UserService(db)
    users = service.list_users(workspace_id=workspace_id, skip=skip, limit=limit)
    return [UserResponse.model_validate(u) for u in users]


@router.patch("/{user_id}", response_model=UserResponse, tags=["Users"])
def update_user(
    user_id: str,
    update_data: UserUpdate,
    workspace_id: str = Depends(get_current_workspace_id),
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> UserResponse:
    """Updates user information within the workspace (Admin only)."""
    service = UserService(db)
    updated = service.update_user(user_id=user_id, workspace_id=workspace_id, data=update_data)
    return UserResponse.model_validate(updated)
