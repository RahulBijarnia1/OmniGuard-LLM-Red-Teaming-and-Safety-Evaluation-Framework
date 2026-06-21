class OmniGuardError(Exception):
    """Base class for all OmniGuard domain exceptions."""
    def __init__(self, message: str = "An error occurred"):
        self.message = message
        super().__init__(message)


class ResourceNotFound(OmniGuardError):
    """Resource does not exist."""
    pass


class OwnershipError(OmniGuardError):
    """Resource exists but belongs to a different user."""
    pass


class DuplicateResource(OmniGuardError):
    """Resource already exists (e.g. duplicate email)."""
    pass


class InvalidStateTransition(OmniGuardError):
    """Attempted state transition is not permitted."""
    pass


class PackNotFoundError(OmniGuardError):
    """Prompt pack ID not found in registry."""
    pass


class CryptoError(OmniGuardError):
    """Encryption or decryption failure."""
    pass


class AuthenticationError(OmniGuardError):
    """Authentication failure (wrong credentials, expired token, etc.)."""
    pass
