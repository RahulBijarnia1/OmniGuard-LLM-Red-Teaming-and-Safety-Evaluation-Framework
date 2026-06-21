"""Unit tests for auth_service — no DB, no HTTP."""
import pytest
import time
from jose import jwt
from backend.services.auth_service import (
    hash_password,
    verify_password,
    generate_api_key,
    create_access_token,
    create_refresh_token,
    decode_token,
    ALGORITHM,
)
from backend.core.exceptions import AuthenticationError
from backend.config import settings


class TestPasswordHashing:
    def test_hash_produces_different_output_each_call(self):
        h1 = hash_password("mypassword123")
        h2 = hash_password("mypassword123")
        assert h1 != h2  # bcrypt salt ensures uniqueness

    def test_hash_is_not_plaintext(self):
        plain = "mypassword123"
        assert hash_password(plain) != plain

    def test_verify_correct_password(self):
        plain = "correctpassword"
        hashed = hash_password(plain)
        assert verify_password(plain, hashed) is True

    def test_verify_wrong_password(self):
        hashed = hash_password("correct")
        assert verify_password("wrong", hashed) is False

    def test_verify_empty_password_fails(self):
        hashed = hash_password("somepassword")
        assert verify_password("", hashed) is False


class TestApiKeyGeneration:
    def test_generates_64_char_hex(self):
        key = generate_api_key()
        assert len(key) == 64
        assert all(c in "0123456789abcdef" for c in key)

    def test_generates_unique_keys(self):
        assert generate_api_key() != generate_api_key()


class TestJWT:
    def test_access_token_has_correct_claims(self):
        token = create_access_token({"sub": "user-123", "role": "analyst"})
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        assert payload["sub"] == "user-123"
        assert payload["role"] == "analyst"
        assert payload["type"] == "access"
        assert "exp" in payload

    def test_refresh_token_has_type_refresh(self):
        token = create_refresh_token({"sub": "user-123"})
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        assert payload["type"] == "refresh"

    def test_decode_valid_token(self):
        token = create_access_token({"sub": "abc"})
        payload = decode_token(token)
        assert payload["sub"] == "abc"

    def test_decode_expired_token_raises(self):
        from datetime import datetime, timedelta, timezone
        from jose import jwt as jose_jwt
        expired_payload = {
            "sub": "user-123",
            "exp": datetime.now(timezone.utc) - timedelta(seconds=10),
        }
        token = jose_jwt.encode(expired_payload, settings.SECRET_KEY, algorithm=ALGORITHM)
        with pytest.raises(AuthenticationError, match="expired"):
            decode_token(token)

    def test_decode_tampered_token_raises(self):
        token = create_access_token({"sub": "user-123"})
        tampered = token[:-5] + "XXXXX"
        with pytest.raises(AuthenticationError):
            decode_token(tampered)

    def test_access_and_refresh_are_different_tokens(self):
        data = {"sub": "user-123"}
        assert create_access_token(data) != create_refresh_token(data)
