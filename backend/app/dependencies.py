from collections.abc import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import UserRole
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.security import decode_access_token, is_supabase_email_verified
from app.db.session import get_db
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)

ROLE_HIERARCHY = {
    UserRole.ADMIN: 4,
    UserRole.ENGINEER: 3,
    UserRole.OPERATOR: 2,
    UserRole.VIEWER: 1,
}


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """
    Extracts Bearer token from Authorization header, decodes claims,
    and returns the verified database User object.
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    payload = decode_access_token(token)
    user_id: str | None = payload.get("sub")
    if not user_id:
        raise AuthenticationError("Token payload missing user identifier.")

    # Pre-populate PostgreSQL transaction-local identity before querying public.users
    # so that RLS users_select_policy permits reading the caller's own row under recovery_api.
    if db.bind and db.bind.dialect.name == "postgresql":
        from sqlalchemy import text

        db.info["current_user_id"] = user_id
        db.execute(
            text("SELECT set_config('app.current_user_id', :uid, true)"),
            {"uid": user_id},
        )

    # 1. Primary lookup: Match by explicit supabase_auth_user_id mapping OR internal primary key
    user = (
        db.query(User)
        .filter((User.supabase_auth_user_id == user_id) | (User.id == user_id))
        .first()
    )

    # 2. Controlled, secure account linking during migration:
    # Requires explicit setting ALLOW_AUTO_ACCOUNT_LINKING=True AND verified email identity
    if not user and settings.ALLOW_AUTO_ACCOUNT_LINKING:
        email = payload.get("email")
        if email and is_supabase_email_verified(payload, token=token):
            if db.bind and db.bind.dialect.name == "postgresql":
                from sqlalchemy import text

                sp = db.begin_nested()
                try:
                    candidate_uid = db.execute(
                        text("SELECT public.resolve_user_id_by_verified_email(:email)"),
                        {"email": email},
                    ).scalar()
                    sp.commit()
                    if candidate_uid:
                        db.info["current_user_id"] = candidate_uid
                        db.execute(
                            text("SELECT set_config('app.current_user_id', :uid, true)"),
                            {"uid": candidate_uid},
                        )
                except Exception:
                    sp.rollback()

            existing_user = db.query(User).filter(User.email == email).first()
            if existing_user:
                # Disallow linking if existing account is already bound to another Supabase identity
                if (
                    existing_user.supabase_auth_user_id
                    and existing_user.supabase_auth_user_id != user_id
                ):
                    if db.bind and db.bind.dialect.name == "postgresql":
                        from sqlalchemy import text

                        db.info.pop("current_user_id", None)
                        db.execute(text("SELECT set_config('app.current_user_id', '', true)"))
                    raise AuthorizationError(
                        "Account conflict: user is already linked to a different Supabase identity."
                    )
                # Establish transaction-local application identity before committing the update
                # so that the PostgreSQL BEFORE UPDATE trigger validates caller authority
                # (is_local=true guarantees context reset on commit/rollback, preventing pool leakage).
                db.info["current_user_id"] = existing_user.id
                if db.bind and db.bind.dialect.name == "postgresql":
                    from sqlalchemy import text

                    db.execute(
                        text("SELECT set_config('app.current_user_id', :uid, true)"),
                        {"uid": existing_user.id},
                    )

                # Securely bind the unique Supabase Auth UUID to this existing user record
                existing_user.supabase_auth_user_id = user_id
                existing_user.auth_provider = "supabase"
                db.commit()
                db.refresh(existing_user)
                user = existing_user

    if not user:
        if db.bind and db.bind.dialect.name == "postgresql":
            from sqlalchemy import text

            db.info.pop("current_user_id", None)
            db.execute(text("SELECT set_config('app.current_user_id', '', true)"))
        raise AuthenticationError("User associated with this token does not exist.")

    # Store user_id on session info so after_begin hook can re-apply RLS context across commit/rollback boundaries
    db.info["current_user_id"] = user.id

    # Populate PostgreSQL session setting for RLS defense-in-depth (scoped strictly to current transaction)
    if db.bind and db.bind.dialect.name == "postgresql":
        from sqlalchemy import text

        db.execute(text("SELECT set_config('app.current_user_id', :uid, true)"), {"uid": user.id})

    return user


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    """Ensures the authenticated user is marked active."""
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User account is deactivated.",
        )
    return current_user


def get_current_workspace_id(current_user: User = Depends(get_current_active_user)) -> str:
    """Returns the workspace ID associated with the current authenticated user."""
    return current_user.workspace_id


def require_role(min_role: UserRole) -> Callable[[User], User]:
    """Factory dependency enforcing a minimum role level in the role hierarchy."""

    def role_checker(current_user: User = Depends(get_current_active_user)) -> User:
        if current_user.is_superuser:
            return current_user

        user_level = ROLE_HIERARCHY.get(UserRole(current_user.role), 0)
        required_level = ROLE_HIERARCHY.get(min_role, 99)

        if user_level < required_level:
            raise AuthorizationError(
                f"Requires at least '{min_role.value}' role. Current role: '{current_user.role}'."
            )
        return current_user

    return role_checker


def get_current_admin_user(
    current_user: User = Depends(require_role(UserRole.ADMIN)),
) -> User:
    """Convenience dependency restricting route access to Admins."""
    return current_user
