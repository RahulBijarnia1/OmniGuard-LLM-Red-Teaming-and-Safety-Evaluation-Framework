from cryptography.fernet import Fernet, InvalidToken
from backend.config import settings
from backend.core.exceptions import CryptoError

_fernet: Fernet | None = None


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        try:
            _fernet = Fernet(settings.FERNET_KEY.encode())
        except Exception as exc:
            raise CryptoError(f"Invalid FERNET_KEY: {exc}") from exc
    return _fernet


def encrypt_api_key(plain: str) -> str:
    """Encrypt a plain-text API key. Returns URL-safe base64 token."""
    if not plain:
        raise CryptoError("Cannot encrypt an empty value")
    try:
        return _get_fernet().encrypt(plain.encode()).decode()
    except Exception as exc:
        raise CryptoError("Encryption failed") from exc


def decrypt_api_key(token: str) -> str:
    """Decrypt a previously encrypted API key token."""
    if not token:
        raise CryptoError("Cannot decrypt an empty value")
    try:
        return _get_fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise CryptoError("Decryption failed: invalid or corrupted token") from exc
    except Exception as exc:
        raise CryptoError("Decryption failed") from exc
