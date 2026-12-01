"""Local API envelope for the v5 interface kernel.

There is no network here. ``KernelApi`` is the in-process boundary the UI uses
so that every read and write has the same shape: a typed request in, a typed
reply out, plus an envelope carrying a request id, pagination, a version tag,
and a content ETag. Keeping this boundary explicit means the same handlers work
for a TUI, a desktop shell, and a browser bridge.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Final

from .registry import ScoredCommand
from .service import DispatchOutcome, InterfaceKernel, KernelSnapshot
from .types import (
    CommandId,
    CommandStatus,
    FocusRegion,
    InterfaceEvent,
    SurfaceId,
    ThemePreference,
)

__all__ = [
    "API_VERSION",
    "ApiError",
    "ApiErrorCode",
    "ApiMeta",
    "ApiReply",
    "KernelApi",
    "Request",
    "error_envelope",
    "success_envelope",
]

API_VERSION: Final[str] = "v5"


class ApiErrorCode(Enum):
    """Machine-readable error categories."""

    INVALID_REQUEST = "invalid_request"
    UNKNOWN_COMMAND = "unknown_command"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    INTERNAL = "internal"


@dataclass(frozen=True, slots=True)
class ApiError:
    """A structured, local-first API error."""

    code: ApiErrorCode
    message: str
    details: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        """Serialize the error body."""
        return {
            "code": self.code.value,
            "message": self.message,
            "details": list(self.details),
        }

    def __str__(self) -> str:
        return f"{self.code.value}: {self.message}"


@dataclass(frozen=True, slots=True)
class ApiMeta:
    """Envelope metadata shared by success and error replies."""

    request_id: str
    page: int = 1
    per_page: int = 50
    total: int = 0
    etag: str = ""
    version: str = API_VERSION

    def to_dict(self) -> dict[str, object]:
        """Serialize the metadata block."""
        return {
            "request_id": self.request_id,
            "page": self.page,
            "per_page": self.per_page,
            "total": self.total,
            "etag": self.etag,
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class ApiReply:
    """A status code plus an envelope body."""

    status: int
    body: Mapping[str, object]

    @property
    def ok(self) -> bool:
        """True for 2xx replies."""
        return 200 <= self.status < 300

    def error(self) -> ApiError | None:
        """Decode an error body, or ``None`` on success."""
        if self.ok:
            return None
        raw = self.body.get("error")
        if not isinstance(raw, Mapping):
            return None
        try:
            code = ApiErrorCode(str(raw.get("code", "internal")))
        except ValueError:
            code = ApiErrorCode.INTERNAL
        details = raw.get("details", [])
        if not isinstance(details, (list, tuple)):
            details = []
        return ApiError(
            code=code,
            message=str(raw.get("message", "request failed")),
            details=tuple(str(item) for item in details),
        )


@dataclass(frozen=True, slots=True)
class Request:
    """Parsed, validated command request."""

    command: str
    query: str = ""
    surface: str = "workbench.main"
    focus: FocusRegion = FocusRegion.NONE
    selection: tuple[str, ...] = ()
    payload: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def parse(cls, raw: Mapping[str, object]) -> Request:
        """Parse a loose mapping into a validated request."""
        command = str(raw.get("command", "")).strip().lower()
        if not command:
            raise ValueError("command is required")
        try:
            command_id = CommandId(command)
        except ValueError as error:
            raise ValueError(f"invalid command id: {error}") from error
        surface = str(raw.get("surface", "workbench.main"))
        try:
            surface_id = SurfaceId(surface)
        except ValueError as error:
            raise ValueError(f"invalid surface id: {error}") from error
        focus_value = str(raw.get("focus", "none"))
        try:
            focus = FocusRegion(focus_value)
        except ValueError as error:
            raise ValueError(f"invalid focus region: {error}") from error
        raw_selection = raw.get("selection", ())
        if not isinstance(raw_selection, (list, tuple)):
            raise ValueError("selection must be a list of ids")
        raw_payload = raw.get("payload", {})
        if not isinstance(raw_payload, Mapping):
            raise ValueError("payload must be a mapping")
        return cls(
            command=str(command_id),
            query=str(raw.get("query", "")),
            surface=str(surface_id),
            focus=focus,
            selection=tuple(str(item) for item in raw_selection),
            payload={str(key): str(value) for key, value in raw_payload.items()},
        )


def _fingerprint(data: object) -> str:
    """Stable content hash used as an ETag."""
    encoded = json.dumps(data, sort_keys=True, default=str, ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def success_envelope(data: object, meta: ApiMeta) -> dict[str, object]:
    """Build the canonical success envelope."""
    return {
        "data": data,
        "meta": meta.to_dict(),
    }


def error_envelope(error: ApiError, meta: ApiMeta) -> dict[str, object]:
    """Build the canonical error envelope."""
    return {
        "error": error.to_dict(),
        "meta": meta.to_dict(),
    }


def _paginate(
    items: Sequence[object], page: int, per_page: int
) -> tuple[list[object], int, int, int]:
    """Slice a sequence, clamping page and page size to safe values."""
    total = len(items)
    size = max(1, min(100, per_page))
    pages = max(1, (total + size - 1) // size)
    current = max(1, min(page, pages))
    start = (current - 1) * size
    return list(items[start : start + size]), current, size, total


def _row(command: ScoredCommand) -> dict[str, object]:
    """Serialize one palette row."""
    spec = command.spec
    return {
        "id": str(spec.id),
        "title": spec.title,
        "category": spec.category,
        "summary": spec.summary,
        "icon": spec.icon,
        "score": command.score,
        "matched": list(command.matched),
        "binding": str(spec.binding) if spec.binding else None,
        "priority": spec.priority,
        "danger": spec.danger,
    }


def _event_row(event: InterfaceEvent) -> dict[str, object]:
    """Serialize one event."""
    return {
        "sequence": event.sequence,
        "kind": event.kind.value,
        "topic": event.topic,
        "fields": dict(event.fields),
    }


def _snapshot_row(snapshot: KernelSnapshot) -> dict[str, object]:
    """Serialize a kernel snapshot."""
    return {
        "revision": snapshot.revision,
        "surface": str(snapshot.surface),
        "focus": snapshot.focus.value,
        "capabilities": list(snapshot.capabilities),
        "recent_commands": list(snapshot.recent_commands),
        "event_sequence": snapshot.event_sequence,
        "preferences": {
            "theme": snapshot.preferences.theme.value,
            "density": snapshot.preferences.density.value,
            "motion": snapshot.preferences.motion.value,
            "direction": snapshot.preferences.direction.value,
            "scale": snapshot.preferences.scale,
            "high_contrast": snapshot.preferences.high_contrast,
        },
    }


def _outcome_row(outcome: DispatchOutcome) -> dict[str, object]:
    """Serialize a command dispatch outcome."""
    result = outcome.result
    return {
        "id": str(result.id),
        "status": result.status.value,
        "ok": result.ok,
        "message": result.message,
        "surface": str(result.surface) if result.surface else None,
        "focus": result.focus.value if result.focus else None,
        "effects": list(result.effects),
        "event_count": outcome.event_count,
        "preference_changed": outcome.preference_changed,
    }


class KernelApi:
    """In-process request/response facade over :class:`InterfaceKernel`."""

    def __init__(self, kernel: InterfaceKernel) -> None:
        self.kernel = kernel
        self._counter = 0

    def _meta(self, page: int = 1, per_page: int = 50, total: int = 0, etag: str = "") -> ApiMeta:
        """Create metadata with a fresh, deterministic request id."""
        self._counter += 1
        return ApiMeta(
            request_id=f"v5-{self._counter:06d}",
            page=page,
            per_page=per_page,
            total=total,
            etag=etag,
        )

    def handle(self, raw: Mapping[str, object]) -> ApiReply:
        """Parse and dispatch one arbitrary request mapping."""
        try:
            request = Request.parse(raw)
        except ValueError as error:
            return ApiReply(
                400,
                error_envelope(
                    ApiError(ApiErrorCode.INVALID_REQUEST, str(error)),
                    self._meta(),
                ),
            )
        return self.dispatch(request)

    def dispatch(self, request: Request) -> ApiReply:
        """Invoke a command and return its outcome."""
        context = self.kernel.context(
            surface=SurfaceId(request.surface),
            focus=request.focus,
            query=request.query,
            selection=request.selection,
            payload=request.payload,
        )
        outcome = self.kernel.dispatch(request.command, context)
        if outcome.result.status is CommandStatus.UNKNOWN:
            return ApiReply(
                404,
                error_envelope(
                    ApiError(ApiErrorCode.UNKNOWN_COMMAND, outcome.result.message),
                    self._meta(),
                ),
            )
        if outcome.result.status is CommandStatus.FORBIDDEN:
            return ApiReply(
                403,
                error_envelope(
                    ApiError(ApiErrorCode.FORBIDDEN, outcome.result.message),
                    self._meta(),
                ),
            )
        data = _outcome_row(outcome)
        return ApiReply(
            200,
            success_envelope(data, self._meta(etag=_fingerprint(data))),
        )

    def palette(self, query: str = "", page: int = 1, per_page: int = 50) -> ApiReply:
        """Return a paginated, ranked palette result."""
        context = self.kernel.context(query=query)
        rows = [_row(item) for item in self.kernel.command_registry.search(query, context, 100)]
        slice_rows, current, size, total = _paginate(rows, page, per_page)
        meta = self._meta(current, size, total, _fingerprint(slice_rows))
        return ApiReply(200, success_envelope(slice_rows, meta))

    def snapshot(self) -> ApiReply:
        """Return the current kernel snapshot."""
        data = _snapshot_row(self.kernel.snapshot())
        return ApiReply(200, success_envelope(data, self._meta(etag=_fingerprint(data))))

    def preferences(self) -> ApiReply:
        """Return the current theme preference object."""
        preferences: ThemePreference = self.kernel.preferences
        data = {
            "theme": preferences.theme.value,
            "density": preferences.density.value,
            "motion": preferences.motion.value,
            "direction": preferences.direction.value,
            "scale": preferences.scale,
            "high_contrast": preferences.high_contrast,
            "css_attributes": dict(preferences.css_attributes()),
        }
        return ApiReply(200, success_envelope(data, self._meta(etag=_fingerprint(data))))

    def events(self, since: int = 0, limit: int = 50) -> ApiReply:
        """Return a bounded slice of the event stream."""
        rows = [_event_row(event) for event in self.kernel.events(since=since, limit=limit)]
        meta = self._meta(etag=_fingerprint(rows), total=len(rows))
        return ApiReply(200, success_envelope(rows, meta))

    def validate(self) -> ApiReply:
        """Return any configuration problems as data, never as an error."""
        problems = list(self.kernel.validate())
        meta = self._meta(total=len(problems), etag=_fingerprint(problems))
        return ApiReply(200, success_envelope(problems, meta))
