"""Unit tests for Fernet encryption helpers."""
import pytest
from backend.core.crypto import encrypt_api_key, decrypt_api_key
from backend.core.exceptions import CryptoError


class TestEncryption:
    def test_encrypt_produces_different_output_than_input(self):
        plain = "sk-my-secret-api-key"
        assert encrypt_api_key(plain) != plain

    def test_round_trip(self):
        plain = "sk-my-secret-api-key-12345"
        token = encrypt_api_key(plain)
        assert decrypt_api_key(token) == plain

    def test_same_input_different_ciphertext(self):
        plain = "same-key"
        t1 = encrypt_api_key(plain)
        t2 = encrypt_api_key(plain)
        assert t1 != t2  # Fernet uses a random IV

    def test_encrypt_empty_raises(self):
        with pytest.raises(CryptoError):
            encrypt_api_key("")

    def test_decrypt_empty_raises(self):
        with pytest.raises(CryptoError):
            decrypt_api_key("")

    def test_decrypt_garbage_raises(self):
        with pytest.raises(CryptoError):
            decrypt_api_key("not-a-valid-fernet-token")

    def test_decrypt_truncated_token_raises(self):
        token = encrypt_api_key("secret")
        with pytest.raises(CryptoError):
            decrypt_api_key(token[:10])
