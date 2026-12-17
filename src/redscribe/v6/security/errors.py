"""Error hierarchy for the v6 security and privacy layer.

Every error is deterministic and carries no secret material: messages only
mention identifiers, counts and rule names so they are safe to log verbatim.
"""

from __future__ import annotations

from collections.abc import Mapping


class SecurityError(RuntimeError):
    """Base class for all security-layer failures."""

    code = "security_error"

    def __init__(self, message: str, *, details: Mapping[str, object] | None = None) -> None:
        super().__init__(message)
        self.details: dict[str, object] = {} if details is None else dict(details)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe error description without secret material."""
        return {"code": self.code, "message": str(self), "details": dict(self.details)}


class PassphraseError(SecurityError):
    """Raised when a passphrase is rejected before any crypto runs."""

    code = "passphrase_error"


class WeakPassphraseError(PassphraseError):
    """Raised when a passphrase fails the minimum strength policy."""

    code = "weak_passphrase"


class EnvelopeIntegrityError(SecurityError):
    """Raised when a sealed envelope fails authentication or decoding."""

    code = "envelope_integrity"


class UnsupportedEnvelopeError(EnvelopeIntegrityError):
    """Raised when an envelope uses an unknown version or algorithm."""

    code = "unsupported_envelope"


class PrivacyLockedError(SecurityError):
    """Raised when the current privacy mode forbids an operation."""

    code = "privacy_locked"


class CapabilityDeniedError(SecurityError):
    """Raised when the privacy policy does not grant a capability."""

    code = "capability_denied"


class RecoveryCodeError(SecurityError):
    """Raised when a recovery code is malformed or already consumed."""

    code = "recovery_code"


class KeyringError(SecurityError):
    """Raised for keyring lifecycle mistakes such as missing slots."""

    code = "keyring_error"


class RecordNotFoundError(SecurityError):
    """Raised when a sealed record identifier is unknown."""

    code = "not_found"


class ConflictError(SecurityError):
    """Raised when a write collides with an existing name or revision."""

    code = "conflict"


class StorageIntegrityError(SecurityError):
    """Raised when a snapshot or audit chain fails verification."""

    code = "storage_integrity"


def error_payload(error: SecurityError) -> dict[str, object]:
    """Render any security error into a stable API error body."""
    return error.as_dict()
