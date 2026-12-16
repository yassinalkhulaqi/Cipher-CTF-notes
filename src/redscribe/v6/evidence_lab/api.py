"""Typed request/reply facade over the evidence lab service and store.

The adapter is framework-agnostic: routes are dotted identifiers and replies
are plain mappings, so the same facade can back a loopback JSON server, a CLI
or an in-process test. Every reply carries a monotonic request id and every
successful payload is wrapped in a typed envelope.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.evidence_lab.service import (
    EvidenceError,
    EvidenceService,
    InspectionOptions,
    create_service,
    decode_source,
)
from redscribe.v6.evidence_lab.storage import (
    CustodyIntegrityError,
    CustodyLog,
    EvidenceStore,
)
from redscribe.v6.evidence_lab.types import (
    API_VERSION,
    EvidenceBundle,
    ValidationIssue,
    canonical_json,
    sha256_hex,
)
from redscribe.v6.evidence_lab.validation import (
    ValidationReport,
    validate_bundle_pair,
    validate_custody_log,
    validate_inspect_request,
    validate_strings_options,
)

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_INTERNAL = 500

ROUTE_HEALTH = "evidence.health"
ROUTE_INSPECT = "evidence.inspect"
ROUTE_HEXDUMP = "evidence.hexdump"
ROUTE_STRINGS = "evidence.strings"
ROUTE_ENTROPY = "evidence.entropy"
ROUTE_DIGEST = "evidence.digest"
ROUTE_SNIFF = "evidence.sniff"
ROUTE_PREVIEW = "evidence.preview"
ROUTE_CUSTODY_APPEND = "custody.append"
ROUTE_CUSTODY_LOG = "custody.log"
ROUTE_CUSTODY_VERIFY = "custody.verify"
ROUTE_BUNDLE_BUILD = "bundle.build"
ROUTE_BUNDLE_GET = "bundle.get"
ROUTE_BUNDLE_LIST = "bundle.list"
ROUTE_BUNDLE_DIFF = "bundle.diff"
ROUTE_VALIDATE = "evidence.validate"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Subsystem counts and custody head",
    ROUTE_INSPECT: "Run the full inspection pipeline",
    ROUTE_HEXDUMP: "Render a hex page with offsets",
    ROUTE_STRINGS: "Extract printable runs",
    ROUTE_ENTROPY: "Measure overall and windowed entropy",
    ROUTE_DIGEST: "Compute MD5/SHA-1/SHA-256",
    ROUTE_SNIFF: "Match the signature table",
    ROUTE_PREVIEW: "Render a redacted text preview",
    ROUTE_CUSTODY_APPEND: "Append a custody event",
    ROUTE_CUSTODY_LOG: "Read the custody chain",
    ROUTE_CUSTODY_VERIFY: "Verify a custody chain",
    ROUTE_BUNDLE_BUILD: "Build and register a bundle",
    ROUTE_BUNDLE_GET: "Read a registered bundle",
    ROUTE_BUNDLE_LIST: "List registered bundles",
    ROUTE_BUNDLE_DIFF: "Diff two bundles",
    ROUTE_VALIDATE: "Validate a domain payload",
}

VALIDATION_TARGETS = {"inspect", "strings", "bundle_pair", "custody"}

Handler = Callable[[Mapping[str, Any]], object]


@dataclass(frozen=True, slots=True)
class ApiMeta:
    """Metadata attached to every evidence lab reply."""

    request_id: str
    route: str
    version: str = API_VERSION
    etag: str = ""

    def __post_init__(self) -> None:
        if not self.request_id:
            raise ValueError("Request id cannot be blank")
        if not self.route:
            raise ValueError("Route cannot be blank")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "request_id": self.request_id,
            "route": self.route,
            "version": self.version,
            "etag": self.etag,
        }


@dataclass(frozen=True, slots=True)
class ApiEnvelope:
    """A single success envelope."""

    data: object
    meta: ApiMeta

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"data": self.data, "meta": self.meta.as_dict()}


@dataclass(frozen=True, slots=True)
class ApiError:
    """A structured error body."""

    code: str
    message: str
    details: tuple[ValidationIssue, ...] = ()

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Error code and message cannot be blank")

    def with_issue(self, issue: ValidationIssue) -> ApiError:
        """Return a copy with one more detail issue."""
        return ApiError(code=self.code, message=self.message, details=(*self.details, issue))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": self.message,
            "details": [issue.as_dict() for issue in self.details],
        }


@dataclass(frozen=True, slots=True)
class ApiReply:
    """A status code paired with an error or success envelope body."""

    status: int
    body: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not 100 <= self.status <= 599:
            raise ValueError(f"Invalid status: {self.status}")
        if not isinstance(self.body, Mapping):
            raise ValueError("Reply body must be a mapping")
        object.__setattr__(self, "body", dict(self.body))

    @property
    def ok(self) -> bool:
        """Return whether the reply indicates success."""
        return 200 <= self.status < 300

    @property
    def meta(self) -> ApiMeta | None:
        """Return the envelope metadata when present."""
        raw = self.body.get("meta")
        if not isinstance(raw, Mapping):
            return None
        return ApiMeta(
            request_id=str(raw.get("request_id", "")),
            route=str(raw.get("route", "")),
            version=str(raw.get("version", API_VERSION)),
            etag=str(raw.get("etag", "")),
        )

    @property
    def request_id(self) -> str:
        """Return the request id of the reply."""
        meta = self.meta
        return meta.request_id if meta is not None else ""

    @property
    def etag(self) -> str:
        """Return the entity tag of the reply."""
        meta = self.meta
        return meta.etag if meta is not None else ""

    def data(self) -> object:
        """Return the success payload, or ``None`` for an error reply."""
        return self.body.get("data") if self.ok else None

    def error(self) -> ApiError | None:
        """Return the error body, or ``None`` for a success reply."""
        if self.ok:
            return None
        raw = self.body.get("error")
        if not isinstance(raw, Mapping):
            return None
        details = raw.get("details", [])
        issues: list[ValidationIssue] = []
        if isinstance(details, list):
            for entry in details:
                if isinstance(entry, Mapping):
                    issues.append(
                        ValidationIssue(
                            code=str(entry.get("code", "invalid")),
                            message=str(entry.get("message", "Invalid value")),
                            path=str(entry.get("path", "")),
                            severity=str(entry.get("severity", "error")),
                        )
                    )
        return ApiError(
            code=str(raw.get("code", "error")),
            message=str(raw.get("message", "Request failed")),
            details=tuple(issues),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"status": self.status, "body": dict(self.body)}


def etag_for(value: object) -> str:
    """Return a stable entity tag for a reply payload."""
    return sha256_hex(canonical_json(value).encode("utf-8"))[:32]


def api_error_from_report(
    report: ValidationReport,
    code: str = "validation_failed",
) -> ApiError:
    """Convert a validation report into an API error body."""
    first = report.first_error()
    return ApiError(
        code=code,
        message=first.message if first is not None else "Validation failed",
        details=report.issues,
    )


class EvidenceApi:
    """Dotted-route request/reply facade over the evidence lab."""

    def __init__(
        self,
        service: EvidenceService | None = None,
        store: EvidenceStore | None = None,
    ) -> None:
        self.service = service or create_service()
        self.store = store or EvidenceStore()
        self._sequence = 0

    @property
    def routes(self) -> tuple[str, ...]:
        """Return the supported route identifiers."""
        return tuple(sorted(ROUTE_SUMMARIES))

    def next_request_id(self) -> str:
        """Return the next monotonic request id."""
        self._sequence += 1
        return f"req-{self._sequence:06d}"

    def _meta(self, route: str, data: object = None) -> ApiMeta:
        return ApiMeta(
            request_id=self.next_request_id(),
            route=route,
            etag=etag_for(data) if data is not None else "",
        )

    def _success(self, route: str, data: object, status: int = STATUS_OK) -> ApiReply:
        envelope = ApiEnvelope(data=data, meta=self._meta(route, data))
        return ApiReply(status=status, body=envelope.as_dict())

    def _failure(self, route: str, status: int, error: ApiError) -> ApiReply:
        meta = self._meta(route)
        return ApiReply(status=status, body={"error": error.as_dict(), "meta": meta.as_dict()})

    def handle(self, route: str, payload: Mapping[str, Any] | None = None) -> ApiReply:
        """Dispatch a dotted route and normalize every failure into a reply."""
        normalized = route.strip()
        raw_body: object = payload if payload is not None else {}
        if normalized not in ROUTE_SUMMARIES:
            return self._failure(
                normalized or "unknown",
                STATUS_NOT_FOUND,
                ApiError(code="unknown_route", message=f"Unknown route: {route}"),
            )
        if not isinstance(raw_body, Mapping):
            return self._failure(
                normalized,
                STATUS_BAD_REQUEST,
                ApiError(code="invalid_payload", message="Payload must be a mapping"),
            )
        body: Mapping[str, Any] = raw_body
        handler = self._handlers().get(normalized)
        if handler is None:  # pragma: no cover - ROUTE_SUMMARIES is the source of truth
            return self._failure(
                normalized,
                STATUS_NOT_FOUND,
                ApiError(code="unknown_route", message=f"Unknown route: {route}"),
            )
        try:
            result = handler(body)
        except EvidenceError as error:
            status = (
                STATUS_UNPROCESSABLE if error.code.startswith("invalid") else STATUS_BAD_REQUEST
            )
            return self._failure(
                normalized,
                status,
                ApiError(code=error.code, message=error.message, details=error.issues),
            )
        except CustodyIntegrityError as error:
            return self._failure(
                normalized,
                STATUS_CONFLICT,
                ApiError(code="custody_broken", message=str(error)),
            )
        except KeyError as error:
            return self._failure(
                normalized,
                STATUS_NOT_FOUND,
                ApiError(code="not_found", message=f"Not found: {error.args[0]}"),
            )
        except ValueError as error:
            return self._failure(
                normalized,
                STATUS_BAD_REQUEST,
                ApiError(code="invalid_value", message=str(error)),
            )
        except Exception as error:
            return self._failure(
                normalized,
                STATUS_INTERNAL,
                ApiError(
                    code="internal_error",
                    message=f"Unexpected error: {error.__class__.__name__}",
                ),
            )
        if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], int):
            return self._success(normalized, result[0], status=int(result[1]))
        return self._success(normalized, result)

    def _handlers(self) -> dict[str, Handler]:
        return {
            ROUTE_HEALTH: self.health,
            ROUTE_INSPECT: self.inspect,
            ROUTE_HEXDUMP: self.hexdump,
            ROUTE_STRINGS: self.strings,
            ROUTE_ENTROPY: self.entropy,
            ROUTE_DIGEST: self.digest,
            ROUTE_SNIFF: self.sniff,
            ROUTE_PREVIEW: self.preview,
            ROUTE_CUSTODY_APPEND: self.custody_append,
            ROUTE_CUSTODY_LOG: self.custody_log,
            ROUTE_CUSTODY_VERIFY: self.custody_verify,
            ROUTE_BUNDLE_BUILD: self.bundle_build,
            ROUTE_BUNDLE_GET: self.bundle_get,
            ROUTE_BUNDLE_LIST: self.bundle_list,
            ROUTE_BUNDLE_DIFF: self.bundle_diff,
            ROUTE_VALIDATE: self.validate,
        }

    # -- evidence routes ------------------------------------------------------

    def health(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Return subsystem counts and the custody head."""
        return {
            "service": "evidence-lab",
            "routes": len(ROUTE_SUMMARIES),
            "bundles": len(self.store),
            "custody_events": self.store.custody.size,
            "custody_head": self.store.custody.head,
            "custody_ok": self.store.verify().ok,
            "redaction_rules": len(self.service.rules),
        }

    def inspect(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Run the full inspection pipeline."""
        data = decode_source(payload)
        report = validate_inspect_request(payload)
        if not report.ok:
            raise EvidenceError("invalid_request", _first(report), report.errors)
        try:
            options = InspectionOptions(
                name=str(payload.get("name", "evidence")),
                offset=int(payload.get("offset", 0)),
                length=_optional_int(payload.get("length")),
                width=int(payload.get("width", 16)),
                string_min=int(payload.get("string_min", 4)),
                max_strings=int(payload.get("max_strings", 4096)),
                encoding=str(payload.get("encoding", "ascii")),
                entropy_window=int(payload.get("entropy_window", 256)),
                preview_limit=int(payload.get("preview_limit", 256)),
            )
        except ValueError as error:
            raise EvidenceError("invalid_request", str(error)) from error
        inspection = self.service.inspect(data, options)
        return inspection.as_dict()

    def hexdump(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Render a hex page."""
        data = decode_source(payload)
        dump = self.service.hex_dump(
            data,
            offset=int(payload.get("offset", 0)),
            length=_optional_int(payload.get("length")),
            width=int(payload.get("width", 16)),
        )
        return {**dump.as_dict(), "rendered": dump.render()}

    def strings(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Extract printable runs."""
        data = decode_source(payload)
        report = validate_strings_options(
            payload.get("min_length", 4),
            payload.get("max_strings", 4096),
            payload.get("encoding", "ascii"),
        )
        if not report.ok:
            raise EvidenceError("invalid_strings", _first(report), report.errors)
        hits = self.service.strings(
            data,
            min_length=int(payload.get("min_length", 4)),
            max_strings=int(payload.get("max_strings", 4096)),
            encoding=str(payload.get("encoding", "ascii")),
        )
        return {
            "count": len(hits),
            "strings": [hit.as_dict() for hit in hits],
        }

    def entropy(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Measure entropy."""
        data = decode_source(payload)
        report = self.service.entropy(data, int(payload.get("window", 256)))
        return report.as_dict()

    def digest(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Compute digests."""
        return self.service.digest(decode_source(payload)).as_dict()

    def sniff(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Match the signature table."""
        data = decode_source(payload)
        return self.service.sniff(data, str(payload.get("name", ""))).as_dict()

    def preview(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Render a redacted preview."""
        data = decode_source(payload)
        text, hits = self.service.preview(
            data,
            limit=int(payload.get("limit", 256)),
            redact=bool(payload.get("redact", True)),
        )
        return {
            "text": text,
            "redacted": bool(payload.get("redact", True)),
            "hits": [hit.as_dict() for hit in hits],
        }

    # -- custody routes -------------------------------------------------------

    def custody_append(self, payload: Mapping[str, Any]) -> tuple[dict[str, object], int]:
        """Append one custody event."""
        event = self.store.record(
            actor=str(payload.get("actor", "")),
            action=str(payload.get("action", "")),
            digest=str(payload.get("digest", "")),
            note=str(payload.get("note", "")),
        )
        return event.as_dict(), STATUS_CREATED

    def custody_log(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Return the custody chain and its verification."""
        log = self.store.custody
        return {
            "events": [event.as_dict() for event in log.events],
            "size": log.size,
            "head": log.head,
            "digest": log.digest(),
            "verification": log.verify().as_dict(),
        }

    def custody_verify(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Verify the store chain or one supplied in the payload."""
        raw = payload.get("log")
        if raw is None:
            return self.store.verify().as_dict()
        if not isinstance(raw, Mapping):
            raise EvidenceError("invalid_request", "log must be a mapping")
        report = validate_custody_log(raw)
        if not report.ok:
            raise EvidenceError("invalid_custody", _first(report), report.errors)
        return CustodyLog.from_dict(raw).verify().as_dict()

    # -- bundle routes --------------------------------------------------------

    def bundle_build(self, payload: Mapping[str, Any]) -> tuple[dict[str, object], int]:
        """Build and register a bundle from named buffers."""
        name = str(payload.get("name", ""))
        raw_items = payload.get("items")
        if isinstance(raw_items, Mapping):
            sources: dict[str, bytes] = {}
            for item_name, entry in raw_items.items():
                if isinstance(entry, Mapping):
                    sources[str(item_name)] = decode_source(entry)
                else:
                    sources[str(item_name)] = decode_source({"data": entry})
            bundle = self.service.build_bundle(name, sources)
        elif isinstance(raw_items, list):
            bundle = self.service.build_bundle(
                name, tuple(EvidenceBundle.from_dict({"name": name, "items": raw_items}).items)
            )
        else:
            raise EvidenceError("invalid_bundle", "items must be a mapping or sequence")
        self.store.register(bundle)
        self.store.record(
            actor=str(payload.get("actor", "operator")),
            action="bundled",
            digest=bundle.manifest_digest,
            note=f"bundle {bundle.name} with {bundle.count} items",
        )
        return bundle.as_dict(), STATUS_CREATED

    def bundle_get(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Read a registered bundle."""
        name = str(payload.get("name", ""))
        return self.store.require(name).as_dict()

    def bundle_list(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """List registered bundles."""
        return {
            "count": len(self.store),
            "bundles": [
                {
                    "name": bundle.name,
                    "items": bundle.count,
                    "manifest_digest": bundle.manifest_digest,
                }
                for bundle in self.store.bundles()
            ],
        }

    def bundle_diff(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Diff two bundles supplied inline or by registered name."""
        before = self._resolve_bundle(payload.get("before"))
        after = self._resolve_bundle(payload.get("after"))
        diff = self.service.diff_bundles(before, after)
        return {
            "before": {"name": before.name, "manifest_digest": before.manifest_digest},
            "after": {"name": after.name, "manifest_digest": after.manifest_digest},
            **diff.as_dict(),
        }

    def _resolve_bundle(self, raw: object) -> EvidenceBundle:
        if isinstance(raw, str):
            return self.store.require(raw)
        if isinstance(raw, Mapping):
            report = validate_bundle_pair({"before": raw, "after": raw})
            if not report.ok:
                raise EvidenceError("invalid_bundle", _first(report), report.errors)
            return EvidenceBundle.from_dict(raw)
        raise EvidenceError("invalid_bundle", "Bundle reference must be a name or mapping")

    # -- validation route -----------------------------------------------------

    def validate(self, payload: Mapping[str, Any]) -> dict[str, object]:
        """Validate a domain payload by target name."""
        target = str(payload.get("target", "")).strip()
        if target not in VALIDATION_TARGETS:
            raise EvidenceError(
                "invalid_target",
                f"Unknown validation target: {target or '(blank)'}",
            )
        value = payload.get("value")
        if target == "inspect":
            report = validate_inspect_request(value)
        elif target == "strings":
            report = validate_strings_options()
        elif target == "bundle_pair":
            report = validate_bundle_pair(value)
        else:
            report = validate_custody_log(value)
        return report.as_dict()


def _first(report: ValidationReport) -> str:
    first = report.first_error()
    return first.message if first is not None else "Validation failed"


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"Expected an integer, got {type(value).__name__}")
    return value


def create_api(
    service: EvidenceService | None = None,
    store: EvidenceStore | None = None,
) -> EvidenceApi:
    """Build an API facade with defaults."""
    return EvidenceApi(service=service, store=store)
