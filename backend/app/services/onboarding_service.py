import re
import secrets
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import AuthenticationError, AuthorizationError, ValidationFailedError
from app.core.logging import logger
from app.core.security import EXTERNAL_AUTH_DISABLED_PASSWORD
from app.db.repositories.users import UserRepository
from app.db.repositories.workspaces import WorkspaceRepository
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.onboarding import OnboardingResponse, OnboardingWorkspaceRequest


def slugify(text: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", text).strip().lower()
    slug = re.sub(r"[-\s]+", "-", slug)
    return slug or "workspace"


class OnboardingService:
    def __init__(self, db: Session):
        self.db = db
        self.user_repo = UserRepository(db)
        self.workspace_repo = WorkspaceRepository(db)

    def onboard_initial_workspace(
        self,
        claims: dict[str, Any],
        request: OnboardingWorkspaceRequest,
    ) -> OnboardingResponse:
        """
        Atomically provisions an initial workspace and admin user for a verified Supabase identity.
        Derives identity exclusively from cryptographically verified token claims.
        Guarantees idempotency and prevents duplicate tenants or role escalation.
        """
        sub = claims.get("sub")
        email = claims.get("email")

        if not sub or not isinstance(sub, str) or not sub.strip():
            raise AuthenticationError("Verified token missing subject identifier.")
        if not email or not isinstance(email, str) or not email.strip():
            raise AuthenticationError("Verified token missing email claim.")

        # PostgreSQL execution branch: Delegate to SECURITY DEFINER stored function
        if self.db.bind and self.db.bind.dialect.name == "postgresql":
            candidate_slug = request.workspace_slug or slugify(request.workspace_name)
            try:
                row = (
                    self.db.execute(
                        text(
                            """
                        SELECT workspace_id, user_id, workspace_name, workspace_slug, role, email, already_onboarded
                        FROM public.bootstrap_initial_workspace(
                            p_supabase_auth_user_id => :sub,
                            p_email => :email,
                            p_workspace_name => :name,
                            p_workspace_slug => :slug,
                            p_full_name => :full_name
                        );
                        """
                        ),
                        {
                            "sub": sub,
                            "email": email.strip().lower(),
                            "name": request.workspace_name.strip(),
                            "slug": candidate_slug,
                            "full_name": request.full_name
                            or claims.get("user_metadata", {}).get("full_name"),
                        },
                    )
                    .mappings()
                    .first()
                )
                self.db.commit()
                if not row:
                    raise ValidationFailedError("Failed to retrieve onboarding record.")
                return OnboardingResponse(**dict(row))
            except Exception as e:
                self.db.rollback()
                err_str = str(e)
                if "ERR_IDENTITY_CONFLICT" in err_str:
                    raise AuthorizationError(
                        "Account conflict: This email address is already bound to another identity."
                    )
                if "ERR_LEGACY_ACCOUNT_EXISTS" in err_str:
                    raise AuthorizationError(
                        "An account with this email already exists. Please log in directly to link your account or contact your administrator."
                    )
                logger.error("PostgreSQL bootstrap failed for sub %s: %s", sub, e, exc_info=True)
                raise ValidationFailedError(
                    "Workspace onboarding could not be completed. Please try again."
                )

        # SQLite fallback for local test environment
        # 1. Idempotency Check: User already onboarded with this Supabase identity
        existing_user_by_supa = (
            self.db.query(User).filter(User.supabase_auth_user_id == sub).first()
        )
        if existing_user_by_supa:
            ws = self.workspace_repo.get_by_id(existing_user_by_supa.workspace_id)
            if not ws:
                raise ValidationFailedError("User workspace record could not be resolved.")
            return OnboardingResponse(
                user_id=existing_user_by_supa.id,
                workspace_id=ws.id,
                workspace_name=ws.name,
                workspace_slug=ws.slug,
                role=existing_user_by_supa.role,
                email=existing_user_by_supa.email,
                already_onboarded=True,
            )

        # 2. Collision Check: User with same email already exists
        existing_user_by_email = self.user_repo.get_by_email(email)
        if existing_user_by_email:
            # Identity collision: account is already bound to a different Supabase UUID
            if (
                existing_user_by_email.supabase_auth_user_id
                and existing_user_by_email.supabase_auth_user_id != sub
            ):
                raise AuthorizationError(
                    "Account conflict: This email address is already bound to another identity."
                )

            # Existing legacy user found with matching email (supabase_auth_user_id is None):
            # Onboarding is strictly for new workspace creation.
            # Do NOT silently attach or create a duplicate workspace here.
            # Reject with an explicit message directing the user to the secure log in / linking path.
            if not settings.ALLOW_AUTO_ACCOUNT_LINKING:
                raise AuthorizationError(
                    "Account conflict: An account with this email already exists and automatic linking is disabled. Please contact your administrator."
                )
            raise AuthorizationError(
                "An account with this email already exists. Please log in directly to link your account or contact your administrator."
            )

        # 3. Resolve Unique Workspace Slug
        candidate_slug = request.workspace_slug or slugify(request.workspace_name)
        existing_ws_slug = self.workspace_repo.get_by_slug(candidate_slug)
        if existing_ws_slug:
            candidate_slug = f"{candidate_slug}-{secrets.token_hex(2)}"

        # 4. Atomic Transaction: Create Workspace + Initial Admin User
        try:
            workspace = Workspace(
                name=request.workspace_name.strip(),
                slug=candidate_slug,
                is_active=True,
            )
            self.db.add(workspace)
            self.db.flush()  # Generates workspace.id

            user = User(
                workspace_id=workspace.id,
                email=email.strip().lower(),
                full_name=request.full_name or claims.get("user_metadata", {}).get("full_name"),
                role="admin",  # First tenant user is granted workspace admin
                is_active=True,
                is_superuser=False,
                supabase_auth_user_id=sub,
                auth_provider="supabase",
                hashed_password=EXTERNAL_AUTH_DISABLED_PASSWORD,
            )
            self.db.add(user)
            self.db.commit()
            self.db.refresh(workspace)
            self.db.refresh(user)

            return OnboardingResponse(
                user_id=user.id,
                workspace_id=workspace.id,
                workspace_name=workspace.name,
                workspace_slug=workspace.slug,
                role=user.role,
                email=user.email,
                already_onboarded=False,
            )
        except Exception as e:
            self.db.rollback()
            logger.error("Onboarding transaction failed for sub %s: %s", sub, e, exc_info=True)
            raise ValidationFailedError(
                "Workspace onboarding could not be completed. Please try again."
            )
