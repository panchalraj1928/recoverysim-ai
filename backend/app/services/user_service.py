from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError, ValidationFailedError
from app.core.security import hash_password
from app.db.repositories.users import UserRepository
from app.models.user import User
from app.schemas.user import UserCreate, UserUpdate


class UserService:
    def __init__(self, db: Session):
        self.repo = UserRepository(db)

    def get_user(self, user_id: str, workspace_id: str | None = None) -> User:
        user = self.repo.get_by_id(user_id, workspace_id=workspace_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        return user

    def list_users(self, workspace_id: str, skip: int = 0, limit: int = 100) -> list[User]:
        return self.repo.list_by_workspace(workspace_id, skip=skip, limit=limit)

    def create_user(self, data: UserCreate) -> User:
        existing = self.repo.get_by_email(data.email)
        if existing:
            raise ValidationFailedError(f"User with email '{data.email}' already exists.")

        user = User(
            workspace_id=data.workspace_id,
            email=data.email,
            hashed_password=hash_password(data.password),
            full_name=data.full_name,
            role=data.role,
            is_active=data.is_active,
        )
        return self.repo.create(user)

    def update_user(self, user_id: str, workspace_id: str, data: UserUpdate) -> User:
        user = self.get_user(user_id, workspace_id=workspace_id)
        if data.full_name is not None:
            user.full_name = data.full_name
        if data.role is not None:
            from app.core.constants import UserRole

            if data.role not in [r.value for r in UserRole]:
                raise ValidationFailedError(f"Invalid user role: '{data.role}'.")
            user.role = data.role
        if data.is_active is not None:
            user.is_active = data.is_active
        if data.password:
            user.hashed_password = hash_password(data.password)
        return self.repo.update(user)
