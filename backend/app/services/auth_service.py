from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import UserRole
from app.core.exceptions import AuthenticationError, ValidationFailedError
from app.core.security import create_access_token, hash_password, verify_password
from app.db.repositories.users import UserRepository
from app.db.repositories.workspaces import WorkspaceRepository
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.auth import LoginRequest, RegisterRequest, Token
from app.services.audit_service import AuditService


class AuthService:
    def __init__(self, db: Session):
        self.db = db
        self.user_repo = UserRepository(db)
        self.workspace_repo = WorkspaceRepository(db)

    def authenticate_user(self, data: LoginRequest) -> tuple[User, Token]:
        user = self.user_repo.get_by_email(data.email)
        if not user:
            raise AuthenticationError("Invalid email or password.")
        if not user.hashed_password or user.auth_provider != "local":
            raise AuthenticationError("This account authenticates with Supabase Auth.")
        if not verify_password(data.password, user.hashed_password):
            raise AuthenticationError("Invalid email or password.")
        if not user.is_active:
            raise AuthenticationError("Account is inactive.")

        access_token = create_access_token(
            subject=user.id,
            workspace_id=user.workspace_id,
            role=user.role,
        )

        token = Token(
            access_token=access_token,
            token_type="bearer",
            expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
            user_id=user.id,
            workspace_id=user.workspace_id,
            role=user.role,
        )
        return user, token

    def register_user(self, data: RegisterRequest) -> tuple[User, Token]:
        existing = self.user_repo.get_by_email(data.email)
        if existing:
            raise ValidationFailedError(f"Email '{data.email}' is already registered.")

        # Determine workspace: create dedicated workspace when workspace_name is specified
        created_dedicated_workspace = bool(
            data.workspace_name
            and data.workspace_name.strip()
            and data.workspace_name.strip().lower() != "default"
        )
        if created_dedicated_workspace and data.workspace_name:
            import re
            import secrets

            base_slug = re.sub(r"[^\w\s-]", "", data.workspace_name).strip().lower()
            base_slug = re.sub(r"[-\s]+", "-", base_slug) or "workspace"
            candidate_slug = base_slug
            if self.workspace_repo.get_by_slug(candidate_slug):
                candidate_slug = f"{base_slug}-{secrets.token_hex(2)}"
            ws = Workspace(
                name=data.workspace_name.strip(),
                slug=candidate_slug,
                description=f"Workspace for {data.workspace_name.strip()}",
            )
            ws = self.workspace_repo.create(ws)
        else:
            workspace_slug = "default"
            existing_ws = self.workspace_repo.get_by_slug(workspace_slug)
            if existing_ws is not None:
                ws = existing_ws
            else:
                ws = self.workspace_repo.create(
                    Workspace(
                        name="Default Workspace",
                        slug=workspace_slug,
                        description="Auto-created primary workspace",
                    )
                )

        # Users who provision their own dedicated workspace receive the workspace 'admin' role,
        # matching Supabase onboarding semantics. Users joining the shared default workspace
        # receive the standard 'engineer' role.
        assigned_role = (
            UserRole.ADMIN.value if created_dedicated_workspace else UserRole.ENGINEER.value
        )

        user = User(
            workspace_id=ws.id,
            email=data.email,
            hashed_password=hash_password(data.password),
            full_name=data.full_name,
            role=assigned_role,
            is_active=True,
            is_superuser=False,
        )
        user = self.user_repo.create(user)

        self.db.info["current_user_id"] = user.id
        if self.db.bind and self.db.bind.dialect.name == "postgresql":
            from sqlalchemy import text

            self.db.execute(
                text("SELECT set_config('app.current_user_id', :uid, true)"),
                {"uid": user.id},
            )

        AuditService(self.db).log_action(
            workspace_id=ws.id,
            action="user.registered",
            resource_type="user",
            resource_id=user.id,
            user_id=user.id,
            details={
                "email": user.email,
                "role": user.role,
                "workspace_slug": ws.slug,
                "auth_provider": "local",
            },
        )

        access_token = create_access_token(
            subject=user.id,
            workspace_id=user.workspace_id,
            role=user.role,
        )

        token = Token(
            access_token=access_token,
            token_type="bearer",
            expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
            user_id=user.id,
            workspace_id=user.workspace_id,
            role=user.role,
        )
        return user, token
