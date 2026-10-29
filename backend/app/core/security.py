import base64
import hashlib
import hmac
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt

from app.core.config import settings
from app.core.exceptions import AuthenticationError
from app.core.logging import logger

# Marker for external-auth accounts (e.g. Supabase, OAuth) that do not have a local password.
# Follows Unix /etc/shadow and Django convention where '!' prefix denotes an unusable/locked password.
EXTERNAL_AUTH_DISABLED_PASSWORD: str = "!external_auth_disabled"


def hash_password(password: str) -> str:
    """Hashes a password using PBKDF2-HMAC-SHA256 with a unique random salt."""
    salt = os.urandom(16)
    iterations = 100_000
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    hash_b64 = base64.b64encode(dk).decode("ascii")
    return f"pbkdf2_sha256${iterations}${salt_b64}${hash_b64}"


def is_password_usable(hashed_password: str | None) -> bool:
    """Returns True if the password hash is usable for local credential verification."""
    if not hashed_password or hashed_password.startswith("!"):
        return False
    parts = hashed_password.split("$")
    return len(parts) == 4 and parts[0] == "pbkdf2_sha256"


def verify_password(plain_password: str, hashed_password: str | None) -> bool:
    """Verifies a plain password against a stored PBKDF2-HMAC-SHA256 hash."""
    if not hashed_password or not plain_password:
        return False
    if not is_password_usable(hashed_password):
        return False
    try:
        parts = hashed_password.split("$")
        iterations = int(parts[1])
        salt = base64.b64decode(parts[2].encode("ascii"))
        stored_hash = base64.b64decode(parts[3].encode("ascii"))
        computed_hash = hashlib.pbkdf2_hmac(
            "sha256", plain_password.encode("utf-8"), salt, iterations
        )
        return hmac.compare_digest(stored_hash, computed_hash)
    except Exception:
        return False


def create_access_token(
    subject: str,
    workspace_id: str,
    role: str = "engineer",
    expires_delta: timedelta | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    """Generates a signed JWT access token with user, workspace, and role claims."""
    now = datetime.now(UTC)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    payload: dict[str, Any] = {
        "sub": subject,
        "workspace_id": workspace_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)

    encoded_jwt = jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    return encoded_jwt


_jwks_client: jwt.PyJWKClient | None = None
_jwks_url_cached: str | None = None


def get_jwks_client(jwks_url: str) -> jwt.PyJWKClient:
    """Returns a cached PyJWKClient instance for the specified JWKS endpoint."""
    global _jwks_client, _jwks_url_cached
    if _jwks_client is None or _jwks_url_cached != jwks_url:
        _jwks_client = jwt.PyJWKClient(jwks_url)
        _jwks_url_cached = jwks_url
    return _jwks_client


def is_supabase_token(token: str) -> bool:
    """
    Unambiguously determines whether a JWT was issued for Supabase Auth
    based on unverified token header and claims metadata.
    """
    try:
        header = jwt.get_unverified_header(token)
        claims = jwt.decode(token, options={"verify_signature": False})
    except Exception:
        raise AuthenticationError("Malformed or unparseable authentication token.")

    # Distinctive Supabase markers:
    # 1. Asymmetric key identifier (kid)
    if header.get("kid") is not None:
        return True
    # 2. Issuer pointing to Supabase Auth endpoint
    iss = claims.get("iss", "")
    if isinstance(iss, str) and (
        iss.endswith("/auth/v1")
        or (settings.SUPABASE_URL and iss.startswith(settings.SUPABASE_URL.rstrip("/")))
    ):
        return True
    # 3. Audience explicitly matching Supabase 'authenticated' role
    aud = claims.get("aud")
    if aud == "authenticated" or (isinstance(aud, list) and "authenticated" in aud):
        return True
    # 4. Supabase application metadata claim
    if "app_metadata" in claims:
        return True

    return False


def is_supabase_email_verified(
    claims: dict[str, Any],
    token: str | None = None,
    http_client: httpx.Client | None = None,
) -> bool:
    """
    Strictly verifies email confirmation using trusted server-managed claims or
    authoritative GoTrue verification.

    NEVER trusts client-writable 'user_metadata' as proof of email verification.
    1. Tier 1 (Fast path): Inspects trusted server-managed in-token claims (app_metadata,
       server timestamps, or boolean top-level claim).
    2. Tier 2 (Authoritative fallback): Queries Supabase GoTrue /auth/v1/user using the
       caller's bearer token and publishable anon key.
    3. Fails closed on any missing confirmation, timeout, provider error, malformed response,
       or subject mismatch.
    """
    if not isinstance(claims, dict):
        return False

    # Explicit rejection if claims explicitly state unverified
    if claims.get("email_verified") is False:
        return False

    app_metadata = claims.get("app_metadata")
    if isinstance(app_metadata, dict):
        if app_metadata.get("email_verified") is False:
            return False
        # Server-attested claim in app_metadata (cannot be written by client)
        if app_metadata.get("email_verified") is True:
            return True

    # Server-attested timestamps (emitted by GoTrue / database triggers)
    val = claims.get("email_confirmed_at") or claims.get("confirmed_at")
    if val and isinstance(val, (str, int, float)) and str(val).strip():
        return True

    # Top-level boolean email_verified claim if explicitly True (e.g. from server token hook)
    if claims.get("email_verified") is True and type(claims.get("email_verified")) is bool:
        return True

    # Tier 2: Authoritative identity provider verification through Supabase GoTrue /auth/v1/user
    sub = claims.get("sub")
    if not sub or not isinstance(sub, str) or not sub.strip():
        return False

    if not token or not settings.SUPABASE_URL:
        return False

    gotrue_user_url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/user"
    headers = {
        "Authorization": f"Bearer {token}",
        "apikey": settings.SUPABASE_ANON_KEY or "",
    }

    try:
        if http_client:
            resp = http_client.get(gotrue_user_url, headers=headers, timeout=5.0)
        else:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(gotrue_user_url, headers=headers)

        if resp.status_code != 200:
            logger.warning(
                "GoTrue email confirmation check failed with HTTP status %s",
                resp.status_code,
            )
            return False

        try:
            user_data = resp.json()
        except Exception:
            logger.warning("GoTrue returned malformed non-JSON response.")
            return False

        if not isinstance(user_data, dict):
            logger.warning("GoTrue response payload is not a valid JSON object.")
            return False

        # Verify returned user ID matches the validated JWT subject
        gotrue_id = user_data.get("id")
        if not gotrue_id or str(gotrue_id).strip() != str(sub).strip():
            logger.warning(
                "GoTrue user ID '%s' does not match token subject '%s'.",
                gotrue_id,
                sub,
            )
            return False

        # Strictly verify email confirmation on GoTrue user record (server-attested)
        email_confirmed_at = user_data.get("email_confirmed_at")
        if (
            email_confirmed_at
            and isinstance(email_confirmed_at, str)
            and email_confirmed_at.strip()
        ):
            return True

        confirmed_at = user_data.get("confirmed_at")
        if confirmed_at and isinstance(confirmed_at, str) and confirmed_at.strip():
            return True

        if (
            user_data.get("email_verified") is True
            and type(user_data.get("email_verified")) is bool
        ):
            return True

        # Email is unconfirmed on the GoTrue user record
        return False

    except httpx.TimeoutException:
        logger.warning(
            "Timeout while contacting Supabase GoTrue endpoint for email verification."
        )
        return False
    except httpx.RequestError as exc:
        logger.warning("Network request error while contacting Supabase GoTrue: %s", exc)
        return False
    except Exception as exc:
        logger.warning(
            "Unexpected error during GoTrue email confirmation verification: %s", exc
        )
        return False


def decode_supabase_token(
    token: str,
    secret: str | None = None,
    public_key: Any = None,
    jwks_client: jwt.PyJWKClient | None = None,
) -> dict[str, Any]:
    """
    Decodes and strictly validates a Supabase Auth JWT access token.
    Validates algorithm, signature (via JWKS or symmetric secret),
    expiration, issuer, audience, and required claims.
    NEVER silently falls back to legacy verification on failure.
    """
    try:
        header = jwt.get_unverified_header(token)
    except Exception:
        raise AuthenticationError("Invalid token header format.")

    # 1. Validate Token Type
    typ = header.get("typ")
    if typ is not None and typ != "JWT":
        raise AuthenticationError(f"Invalid token type: expected 'JWT', got '{typ}'.")

    # 2. Validate Allowed Signing Algorithm
    alg = header.get("alg")
    if not alg or alg not in settings.SUPABASE_ALLOWED_ALGORITHMS:
        raise AuthenticationError(f"Unsupported or disallowed signing algorithm: '{alg}'.")
    if alg == "none":
        raise AuthenticationError("Unsecured tokens ('none' algorithm) are forbidden.")

    # 3. Resolve Verification Key (Asymmetric JWKS vs Symmetric Secret)
    verification_key: Any = None
    if alg in ("RS256", "RS384", "RS512", "ES256", "ES384", "ES512"):
        if public_key:
            verification_key = public_key
        else:
            client = jwks_client
            if not client:
                jwks_url = settings.SUPABASE_JWKS_URL or (
                    f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
                    if settings.SUPABASE_URL
                    else ""
                )
                if not jwks_url:
                    raise AuthenticationError(
                        "Asymmetric Supabase token received, but neither SUPABASE_URL nor SUPABASE_JWKS_URL is configured."
                    )
                client = get_jwks_client(jwks_url)
            try:
                signing_key = client.get_signing_key_from_jwt(token)
                verification_key = signing_key.key
            except Exception as e:
                raise AuthenticationError(f"Failed to retrieve JWKS signing key for token: {e}")
    elif alg == "HS256":
        verification_key = secret or settings.SUPABASE_JWT_SECRET
        if not verification_key:
            raise AuthenticationError(
                "Supabase symmetric token (HS256) received but SUPABASE_JWT_SECRET is not configured."
            )
    else:
        raise AuthenticationError(f"Unhandled signing algorithm: {alg}")

    # 4. Audience and Issuer configuration
    expected_aud = settings.SUPABASE_JWT_AUDIENCE
    expected_iss = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1" if settings.SUPABASE_URL else None

    decode_kwargs: dict[str, Any] = {
        "algorithms": [alg],
        "options": {
            "verify_signature": True,
            "verify_exp": True,
            "require": ["exp", "sub"],
        },
    }
    if expected_aud:
        decode_kwargs["audience"] = expected_aud
        decode_kwargs["options"]["verify_aud"] = True

    if expected_iss:
        decode_kwargs["issuer"] = expected_iss
        decode_kwargs["options"]["verify_iss"] = True

    try:
        payload = jwt.decode(token, verification_key, **decode_kwargs)
    except jwt.ExpiredSignatureError:
        raise AuthenticationError("Supabase authentication token has expired.")
    except jwt.InvalidAudienceError:
        raise AuthenticationError(f"Invalid token audience: expected '{expected_aud}'.")
    except jwt.InvalidIssuerError:
        raise AuthenticationError(f"Invalid token issuer: expected '{expected_iss}'.")
    except jwt.InvalidAlgorithmError:
        raise AuthenticationError("Token algorithm does not match expected algorithm.")
    except jwt.InvalidSignatureError:
        raise AuthenticationError("Token signature verification failed.")
    except jwt.MissingRequiredClaimError as e:
        raise AuthenticationError(f"Token missing required claim: {e.claim}")
    except jwt.InvalidTokenError:
        raise AuthenticationError("Could not validate credentials with Supabase.")

    # 5. Validate Required Claims
    sub = payload.get("sub")
    if not sub or not isinstance(sub, str) or not sub.strip():
        raise AuthenticationError("Token contains empty or invalid 'sub' claim.")

    return payload


def decode_legacy_token(token: str) -> dict[str, Any]:
    """Decodes and validates a legacy RecoverySim AI custom access token."""
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != settings.JWT_ALGORITHM:
            raise AuthenticationError("Invalid algorithm for legacy token.")

        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["exp", "sub", "workspace_id"]},
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise AuthenticationError("Legacy authentication token has expired.")
    except jwt.InvalidTokenError:
        raise AuthenticationError("Could not validate legacy authentication credentials.")


def decode_access_token(token: str) -> dict[str, Any]:
    """
    Decodes and validates an incoming access token.
    Enforces unambiguous discrimination between Supabase and Legacy tokens:
    - If a token is identified as a Supabase token, it is validated strictly against Supabase rules
      and NEVER falls back to legacy validation.
    - Legacy tokens are only validated if AUTH_PROVIDER allows legacy/migration mode.
    """
    if is_supabase_token(token):
        # Must strictly validate as Supabase token — never falls back to legacy!
        return decode_supabase_token(token)

    # Token is not a Supabase token: check if legacy auth is permitted
    if settings.AUTH_PROVIDER not in ("auto", "migration", "legacy"):
        raise AuthenticationError(
            "Legacy authentication is disabled. Please authenticate using Supabase Auth."
        )

    return decode_legacy_token(token)


def generate_secure_token(nbytes: int = 32) -> str:
    """Generates a URL-safe cryptographically secure random token."""
    return secrets.token_urlsafe(nbytes)
