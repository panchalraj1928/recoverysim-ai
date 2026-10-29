import pytest

from app.core.exceptions import AuthenticationError
from app.core.security import (
    EXTERNAL_AUTH_DISABLED_PASSWORD,
    create_access_token,
    decode_access_token,
    hash_password,
    is_password_usable,
    verify_password,
)


def test_password_hashing_and_verification():
    plain = "SuperSecretPass123!"
    hashed = hash_password(plain)

    assert hashed != plain
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password(plain, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False


def test_jwt_token_roundtrip():
    token = create_access_token(
        subject="usr_12345",
        workspace_id="ws_abcde",
        role="engineer",
    )
    payload = decode_access_token(token)

    assert payload["sub"] == "usr_12345"
    assert payload["workspace_id"] == "ws_abcde"
    assert payload["role"] == "engineer"


def test_invalid_jwt_raises_error():
    with pytest.raises(AuthenticationError):
        decode_access_token("not-a-valid-jwt-token")


def test_external_auth_disabled_password_cannot_match():
    """Unusable password hashes used for external auth cannot be matched by any credential."""
    assert verify_password("SuperSecretPass123!", EXTERNAL_AUTH_DISABLED_PASSWORD) is False
    assert (
        verify_password(EXTERNAL_AUTH_DISABLED_PASSWORD, EXTERNAL_AUTH_DISABLED_PASSWORD)
        is False
    )
    assert verify_password("", EXTERNAL_AUTH_DISABLED_PASSWORD) is False
    assert verify_password(None, EXTERNAL_AUTH_DISABLED_PASSWORD) is False  # type: ignore[arg-type]
    assert verify_password("SuperSecretPass123!", "!locked_account") is False
    assert verify_password("SuperSecretPass123!", None) is False


def test_is_password_usable():
    """Confirms usable vs unusable password hash states."""
    assert is_password_usable(EXTERNAL_AUTH_DISABLED_PASSWORD) is False
    assert is_password_usable("!locked") is False
    assert is_password_usable(None) is False
    assert is_password_usable("") is False
    assert is_password_usable("random-plain-string") is False

    valid_hash = hash_password("ValidPassword123!")
    assert is_password_usable(valid_hash) is True
