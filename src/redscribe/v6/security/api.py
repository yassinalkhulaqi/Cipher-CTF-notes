"""Typed request/reply facade over the security service.

The router mirrors the v6 foundation API: every route returns an envelope with
``data`` and ``meta`` on success, or a structured ``error`` body on failure.
Route names are stable strings shared with the TypeScript client, and request
identifiers come from a monotonic counter so replies are reproducible.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from redscribe.v6.foundation.api import (
    STATUS_BAD_REQUEST,
    STATUS_CONFLICT,
    STATUS_CREATED,
    STATUS_FORBIDDEN,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNPROCESSABLE,
    ApiReply,
)
from redscribe.v6.foundation.types import (
    API_VERSION as FOUNDATION_API_VERSION,
)
from redscribe.v6.foundation.types import (
    ApiEnvelope,
    ApiError,
    ApiMeta,
    ValidationIssue,
    canonical_json,
)
from redscribe.v6.security.errors import (
    CapabilityDeniedError,
    ConflictError,
    EnvelopeIntegrityError,
    KeyringError,
    PrivacyLockedError,
    RecordNotFoundError,
    RecoveryCodeError,
    SecurityError,
    StorageIntegrityError,
    WeakPassphraseError,
)
from redscribe.v6.security.service import SecurityService
from redscribe.v6.security.types import AuditKind, PrivacyMode

RouteHandler = Callable[[Mapping[str, Any]], object]

ROUTE_DESCRIBE = "security.describe"
ROUTE_POSTURE = "security.posture"
ROUTE_MODE_GET = "security.mode"
ROUTE_MODE_SET = "security.mode.set"
ROUTE_KEYRING_CREATE = "security.keyring.create"
ROUTE_KEYRING_ROTATE = "security.keyring.rotate"
ROUTE_SECRET_SEAL = "security.secret.seal"
ROUTE_SECRET_OPEN = "security.secret.open"
ROUTE_SECRET_LIST = "security.secret.list"
ROUTE_RECOVERY_ISSUE = "security.recovery.issue"
ROUTE_RECOVERY_CONSUME = "security.recovery.consume"
ROUTE_RECOVERY_LIST = "security.recovery.list"
ROUTE_SCAN = "security.scan"
ROUTE_REDACT = "security.redact"
ROUTE_AUDIT_QUERY = "security.audit.query"
ROUTE_INTEGRITY = "security.integrity"
ROUTE_SNAPSHOT = "security.snapshot"
ROUTE_RESTORE = "security.snapshot.restore"
ROUTE_VALIDATE = "security.validate"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_DESCRIBE: "Describe the security layer and its policy",
    ROUTE_POSTURE: "Summarize privacy posture and counts",
    ROUTE_MODE_GET: "Read the active privacy mode",
    ROUTE_MODE_SET: "Change the privacy mode with optional proof",
    ROUTE_KEYRING_CREATE: "Create a keyring from a passphrase",
    ROUTE_KEYRING_ROTATE: "Re-wrap data keys under a new passphrase",
    ROUTE_SECRET_SEAL: "Seal a plaintext secret",
    ROUTE_SECRET_OPEN: "Open a sealed secret under the privacy mode",
    ROUTE_SECRET_LIST: "List sealed record metadata",
    ROUTE_RECOVERY_ISSUE: "Issue single-use recovery codes",
    ROUTE_RECOVERY_CONSUME: "Consume one recovery code",
    ROUTE_RECOVERY_LIST: "List recovery code metadata",
    ROUTE_SCAN: "Scan text for secrets",
    ROUTE_REDACT: "Redact text and report spans",
    ROUTE_AUDIT_QUERY: "Query the audit chain",
    ROUTE_INTEGRITY: "Verify stores, envelopes and the audit chain",
    ROUTE_SNAPSHOT: "Export a full security snapshot",
    ROUTE_RESTORE: "Restore a security snapshot",
    ROUTE_VALIDATE: "Validate the security layer",
}

API_VERSION = "6.0"


class SecurityApi:
    """A stateless router that delegates all work to a service."""

    def __init__(self, service: SecurityService, *, version: str = API_VERSION) -> None:
        if version != FOUNDATION_API_VERSION:
            raise ValueError(f"Unsupported API version: {version}")
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_DESCRIBE: lambda values: self.service.describe(),
            ROUTE_POSTURE: lambda values: self.service.posture().as_dict(),
            ROUTE_MODE_GET: lambda values: self.service.state.as_dict(),
            ROUTE_MODE_SET: self._route_mode_set,
            ROUTE_KEYRING_CREATE: self._route_keyring_create,
            ROUTE_KEYRING_ROTATE: self._route_keyring_rotate,
            ROUTE_SECRET_SEAL: self._route_secret_seal,
            ROUTE_SECRET_OPEN: self._route_secret_open,
            ROUTE_SECRET_LIST: lambda values: [
                summary.as_dict() for summary in self.service.records()
            ],
            ROUTE_RECOVERY_ISSUE: self._route_recovery_issue,
            ROUTE_RECOVERY_CONSUME: self._route_recovery_consume,
            ROUTE_RECOVERY_LIST: lambda values: [
                summary.as_dict() for summary in self.service.recovery_records()
            ],
            ROUTE_SCAN: self._route_scan,
            ROUTE_REDACT: self._route_redact,
            ROUTE_AUDIT_QUERY: self._route_audit,
            ROUTE_INTEGRITY: lambda values: self.service.verify_integrity().as_dict(),
            ROUTE_SNAPSHOT: lambda values: self.service.snapshot(),
            ROUTE_RESTORE: self._route_restore,
            ROUTE_VALIDATE: self._route_validate,
        }

    def routes(self) -> tuple[str, ...]:
        """Return all route names in stable order."""
        return tuple(sorted(self._routes))

    def describe(self) -> dict[str, object]:
        """Return a route manifest for clients."""
        return {
            "version": self.version,
            "routes": [
                {"name": name, "summary": ROUTE_SUMMARIES.get(name, "")} for name in self.routes()
            ],
        }

    def next_request_id(self) -> str:
        """Return a monotonic request identifier."""
        self._counter += 1
        return f"sec-{self._counter:06d}"

    def handle(
        self,
        route: str,
        payload: object | None = None,
        *,
        request_id: str = "",
    ) -> ApiReply:
        """Dispatch one route and always return an envelope."""
        identifier = request_id or self.next_request_id()
        handler = self._routes.get(route)
        if handler is None:
            return self.error_reply(
                code="unknown_route",
                message=f"Unknown route: {route}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        values: object = {} if payload is None else payload
        if not isinstance(values, Mapping):
            return self.error_reply(
                code="invalid_request",
                message="Payload must be a mapping",
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        try:
            data = handler(values)
        except RecordNotFoundError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        except KeyError as error:
            missing = error.args[0] if error.args else "unknown"
            return self.error_reply(
                code="not_found",
                message=f"Missing resource: {missing}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        except (PrivacyLockedError, CapabilityDeniedError) as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_FORBIDDEN,
                request_id=identifier,
                details=error.details,
            )
        except WeakPassphraseError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        except (ConflictError, KeyringError, RecoveryCodeError, EnvelopeIntegrityError) as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
                details=error.details,
            )
        except StorageIntegrityError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_UNPROCESSABLE,
                request_id=identifier,
            )
        except SecurityError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
                details=error.details,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        status = STATUS_CREATED if route in _CREATING_ROUTES else STATUS_OK
        return self.success(data, request_id=identifier, status=status)

    def success(
        self,
        data: object,
        *,
        request_id: str = "",
        status: int = STATUS_OK,
        page: int = 1,
        per_page: int = 50,
        total: int = 0,
    ) -> ApiReply:
        """Build a success reply with an ETag over the canonical payload."""
        identifier = request_id or self.next_request_id()
        rendered = canonical_json(data)
        etag = _hash_tag(rendered)
        meta = ApiMeta.for_page(identifier, page, per_page, total).with_etag(etag)
        envelope: dict[str, object] = ApiEnvelope(data=data, meta=meta).as_dict()
        meta_payload = meta.as_dict()
        meta_payload["version"] = self.version
        envelope["meta"] = meta_payload
        return ApiReply(status=status, body=envelope)

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> ApiReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        error = ApiError(
            code=code,
            message=message,
            details={} if details is None else dict(details),
        )
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ApiReply(status=status, body={"error": error.as_dict(), "meta": meta.as_dict()})

    # ------------------------------------------------------------- routes

    def _route_mode_set(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Change the privacy mode."""
        proof = values.get("proof")
        return self.service.set_mode(
            str(values.get("mode", "")),
            reason=str(values.get("reason", "")),
            proof=None if proof is None else str(proof),
        ).as_dict()

    def _route_keyring_create(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Create the keyring."""
        return self.service.create_keyring(str(values.get("passphrase", ""))).as_dict()

    def _route_keyring_rotate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Rotate the keyring."""
        return self.service.rotate_keyring(
            str(values.get("old_passphrase", "")),
            str(values.get("new_passphrase", "")),
        ).as_dict()

    def _route_secret_seal(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Seal one secret."""
        return self.service.seal_secret(
            str(values.get("passphrase", "")),
            str(values.get("name", "")),
            str(values.get("value", "")),
        ).as_dict()

    def _route_secret_open(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Open one sealed secret."""
        return self.service.open_secret(
            str(values.get("passphrase", "")),
            str(values.get("id", "")),
        ).as_dict()

    def _route_recovery_issue(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Issue recovery codes."""
        count = values.get("count", 5)
        if not isinstance(count, int) or isinstance(count, bool):
            raise ValueError("count must be an integer")
        return self.service.issue_recovery_codes(count).as_dict()

    def _route_recovery_consume(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Consume one recovery code."""
        return self.service.consume_recovery_code(str(values.get("code", ""))).as_dict()

    def _route_scan(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Scan text for secrets."""
        text = values.get("text")
        if not isinstance(text, str):
            raise ValueError("text must be a string")
        include_entropy = values.get("include_entropy", True)
        if not isinstance(include_entropy, bool):
            raise ValueError("include_entropy must be a boolean")
        return self.service.scan_text(text, include_entropy=include_entropy).as_dict()

    def _route_redact(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Redact text with the configured policy."""
        text = values.get("text")
        if not isinstance(text, str):
            raise ValueError("text must be a string")
        return self.service.redact_text(text).as_dict()

    def _route_audit(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Query the audit chain."""
        kind = values.get("kind")
        limit = values.get("limit", 50)
        if not isinstance(limit, int) or isinstance(limit, bool):
            raise ValueError("limit must be an integer")
        entries = self.service.audit_entries(
            kind=None if kind is None else str(kind),
            limit=limit,
        )
        return {
            "entries": [entry.as_dict() for entry in entries],
            "digest": self.service.store.audit.digest().as_dict(),
        }

    def _route_restore(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Restore a snapshot from the ``snapshot`` key."""
        snapshot = values.get("snapshot")
        if not isinstance(snapshot, Mapping):
            raise ValueError("snapshot must be a mapping")
        self.service.restore(snapshot)
        return {"restored": True, "posture": self.service.posture().as_dict()}

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validate stores and return the structured report."""
        report = self.service.verify_integrity()
        return report.as_dict()

    # ------------------------------------------------------------- helpers

    def posture(self) -> ApiReply:
        """Return the privacy posture."""
        return self.handle(ROUTE_POSTURE)

    def describe_route(self) -> ApiReply:
        """Return the security description."""
        return self.handle(ROUTE_DESCRIBE)

    def mode(self) -> ApiReply:
        """Return the privacy state."""
        return self.handle(ROUTE_MODE_GET)

    def set_mode(self, mode: PrivacyMode | str, *, reason: str = "", proof: str = "") -> ApiReply:
        """Change the privacy mode."""
        payload: dict[str, object] = {"mode": PrivacyMode.parse(mode).value, "reason": reason}
        if proof:
            payload["proof"] = proof
        return self.handle(ROUTE_MODE_SET, payload)

    def create_keyring(self, passphrase: str) -> ApiReply:
        """Create the keyring."""
        return self.handle(ROUTE_KEYRING_CREATE, {"passphrase": passphrase})

    def rotate_keyring(self, old_passphrase: str, new_passphrase: str) -> ApiReply:
        """Rotate the keyring."""
        return self.handle(
            ROUTE_KEYRING_ROTATE,
            {"old_passphrase": old_passphrase, "new_passphrase": new_passphrase},
        )

    def seal_secret(self, passphrase: str, name: str, value: str) -> ApiReply:
        """Seal a secret."""
        return self.handle(
            ROUTE_SECRET_SEAL,
            {"passphrase": passphrase, "name": name, "value": value},
        )

    def open_secret(self, passphrase: str, record_id: str) -> ApiReply:
        """Open a sealed secret."""
        return self.handle(ROUTE_SECRET_OPEN, {"passphrase": passphrase, "id": record_id})

    def secrets(self) -> ApiReply:
        """List sealed record metadata."""
        return self.handle(ROUTE_SECRET_LIST)

    def issue_recovery(self, count: int = 5) -> ApiReply:
        """Issue recovery codes."""
        return self.handle(ROUTE_RECOVERY_ISSUE, {"count": count})

    def consume_recovery(self, code: str) -> ApiReply:
        """Consume a recovery code."""
        return self.handle(ROUTE_RECOVERY_CONSUME, {"code": code})

    def recovery(self) -> ApiReply:
        """List recovery metadata."""
        return self.handle(ROUTE_RECOVERY_LIST)

    def scan(self, text: str, *, include_entropy: bool = True) -> ApiReply:
        """Scan text."""
        return self.handle(
            ROUTE_SCAN,
            {"text": text, "include_entropy": include_entropy},
        )

    def redact(self, text: str) -> ApiReply:
        """Redact text."""
        return self.handle(ROUTE_REDACT, {"text": text})

    def audit(self, *, kind: str | None = None, limit: int = 50) -> ApiReply:
        """Query the audit chain."""
        payload: dict[str, object] = {"limit": limit}
        if kind is not None:
            payload["kind"] = kind
        return self.handle(ROUTE_AUDIT_QUERY, payload)

    def integrity(self) -> ApiReply:
        """Verify integrity."""
        return self.handle(ROUTE_INTEGRITY)

    def snapshot(self) -> ApiReply:
        """Export a snapshot."""
        return self.handle(ROUTE_SNAPSHOT)

    def restore(self, snapshot: Mapping[str, object]) -> ApiReply:
        """Restore a snapshot."""
        return self.handle(ROUTE_RESTORE, {"snapshot": snapshot})

    def validate(self) -> ApiReply:
        """Validate the security layer."""
        return self.handle(ROUTE_VALIDATE)

    def audit_kind_names(self) -> tuple[str, ...]:
        """Return the audit kinds the client may filter by."""
        return tuple(sorted(kind.value for kind in AuditKind))


_CREATING_ROUTES: frozenset[str] = frozenset(
    {
        ROUTE_KEYRING_CREATE,
        ROUTE_SECRET_SEAL,
        ROUTE_RECOVERY_ISSUE,
    }
)


def _hash_tag(text: str) -> str:
    """Build a short entity tag for a payload."""
    import hashlib

    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]
    return f'W/"{digest}"'


def reply_data(reply: ApiReply) -> Any:
    """Return the success payload of a reply or ``None``."""
    return reply.data() if reply.ok else None


def reply_issues(reply: ApiReply) -> tuple[ValidationIssue, ...]:
    """Extract validation issues from an error reply, when present."""
    details = reply.error().get("details", {})
    if not isinstance(details, Mapping):
        return ()
    raw = details.get("issues", ())
    if not isinstance(raw, (list, tuple)):
        return ()
    issues: list[ValidationIssue] = []
    for entry in raw:
        if not isinstance(entry, Mapping):
            continue
        issues.append(
            ValidationIssue(
                code=str(entry.get("code", "")),
                message=str(entry.get("message", "")),
                path=str(entry.get("path", "")),
            )
        )
    return tuple(issues)


def reply_error_code(reply: ApiReply) -> str:
    """Return the error code of a failure reply, or an empty string."""
    return str(reply.error().get("code", ""))
