"""Structured error taxonomy for the v6 release polish layer.

Every error the product can surface is catalogued once as an :class:`AppError`:
a namespaced code, a domain, a severity, a user-facing message, a remediation
hint and a retry policy. Exceptions are mapped onto the same catalog by class,
so the API can translate a raised error into a consistent envelope without
leaking stack traces.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.release.types import (
    MAX_CODE_LENGTH,
    MAX_MESSAGE_LENGTH,
    MAX_REMEDIATION_LENGTH,
    ErrorDomain,
    ErrorSeverity,
    RetryPolicy,
    is_error_code,
    require_text,
)

FALLBACK_ERROR_CODE = "release.unknown"


class TaxonomyError(RuntimeError):
    """Raised for invalid taxonomy operations such as duplicate codes."""


def domain_of_code(code: str) -> ErrorDomain:
    """Return the domain encoded in an error code's first segment."""
    prefix = code.split(".", 1)[0]
    for member in ErrorDomain:
        if member.value == prefix:
            return member
    return ErrorDomain.RELEASE


@dataclass(frozen=True, slots=True)
class AppError:
    """One catalogued application error with user-facing guidance."""

    code: str
    domain: ErrorDomain
    severity: ErrorSeverity
    message: str
    remediation: str = ""
    retry: RetryPolicy = RetryPolicy.NONE
    cause: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "domain", ErrorDomain.parse(self.domain))
        object.__setattr__(self, "severity", ErrorSeverity.parse(self.severity))
        object.__setattr__(self, "retry", RetryPolicy.parse(self.retry))
        code = require_text(self.code, "error code", MAX_CODE_LENGTH).casefold()
        if not is_error_code(code):
            raise ValueError(f"Invalid error code: {self.code}")
        if not code.startswith(f"{self.domain.value}."):
            raise ValueError(
                f"Error code {code} must be namespaced under domain {self.domain.value}"
            )
        object.__setattr__(self, "code", code)
        object.__setattr__(
            self,
            "message",
            require_text(self.message, "error message", MAX_MESSAGE_LENGTH),
        )
        if self.remediation:
            object.__setattr__(
                self,
                "remediation",
                require_text(self.remediation, "remediation", MAX_REMEDIATION_LENGTH),
            )
        if self.cause:
            object.__setattr__(
                self,
                "cause",
                require_text(self.cause, "error cause", MAX_MESSAGE_LENGTH),
            )

    @property
    def retryable(self) -> bool:
        """Return whether the error may be retried."""
        return self.retry.retryable

    def with_cause(self, cause: str) -> AppError:
        """Return a copy carrying the originating exception text."""
        return AppError(
            code=self.code,
            domain=self.domain,
            severity=self.severity,
            message=self.message,
            remediation=self.remediation,
            retry=self.retry,
            cause=cause,
        )

    def with_retry(self, retry: RetryPolicy | str) -> AppError:
        """Return a copy with a different retry policy."""
        return AppError(
            code=self.code,
            domain=self.domain,
            severity=self.severity,
            message=self.message,
            remediation=self.remediation,
            retry=RetryPolicy.parse(retry),
            cause=self.cause,
        )

    def summary(self) -> str:
        """Return a one-line human-readable summary."""
        return f"{self.code}: {self.message}"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "domain": self.domain.value,
            "severity": self.severity.value,
            "message": self.message,
            "remediation": self.remediation,
            "retry": self.retry.value,
            "retryable": self.retryable,
            "cause": self.cause,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> AppError:
        """Build an error from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Error payload must be a mapping")

        def text(key: str, default: str = "") -> str:
            value = raw.get(key, default)
            return "" if value is None else str(value)

        return cls(
            code=text("code"),
            domain=ErrorDomain.parse(text("domain", ErrorDomain.RELEASE.value)),
            severity=ErrorSeverity.parse(text("severity", ErrorSeverity.ERROR.value)),
            message=text("message"),
            remediation=text("remediation"),
            retry=RetryPolicy.parse(text("retry", RetryPolicy.NONE.value)),
            cause=text("cause"),
        )


class ErrorCatalog:
    """A validated, ordered registry of :class:`AppError` definitions."""

    def __init__(self, entries: Iterable[AppError] = ()) -> None:
        self._entries: dict[str, AppError] = {}
        for entry in entries:
            self.register(entry)

    def __len__(self) -> int:
        """Return the number of catalogued errors."""
        return len(self._entries)

    def __contains__(self, code: object) -> bool:
        """Return whether a code is catalogued."""
        return isinstance(code, str) and code in self._entries

    def __iter__(self) -> Iterator[AppError]:
        """Iterate entries in code order."""
        return iter(tuple(self._entries[code] for code in self.codes()))

    def register(self, entry: AppError, *, replace: bool = False) -> AppError:
        """Add one error, refusing duplicates unless a replacement is explicit."""
        if not isinstance(entry, AppError):
            raise TaxonomyError("Catalog entries must be AppError values")
        if entry.code in self._entries and not replace:
            raise TaxonomyError(f"Duplicate error code: {entry.code}")
        self._entries[entry.code] = entry
        return entry

    def unregister(self, code: str) -> bool:
        """Remove an error by code and report whether it existed."""
        return self._entries.pop(code, None) is not None

    def get(self, code: str) -> AppError | None:
        """Return an error by code, if catalogued."""
        return self._entries.get(code)

    def require(self, code: str) -> AppError:
        """Return an error by code or raise ``KeyError``."""
        entry = self.get(code)
        if entry is None:
            raise KeyError(f"Unknown error code: {code}")
        return entry

    def codes(self) -> tuple[str, ...]:
        """Return every code in stable order."""
        return tuple(sorted(self._entries))

    def ordered(self) -> tuple[AppError, ...]:
        """Return entries sorted by domain, then descending severity, then code."""
        return tuple(
            sorted(
                self._entries.values(),
                key=lambda entry: (
                    entry.domain.value,
                    -entry.severity.rank,
                    entry.code,
                ),
            )
        )

    def by_domain(self, domain: ErrorDomain | str) -> tuple[AppError, ...]:
        """Return entries of one domain in stable order."""
        resolved = ErrorDomain.parse(domain)
        return tuple(entry for entry in self.ordered() if entry.domain is resolved)

    def by_severity(self, severity: ErrorSeverity | str) -> tuple[AppError, ...]:
        """Return entries at or above a severity."""
        resolved = ErrorSeverity.parse(severity)
        return tuple(entry for entry in self.ordered() if entry.severity.dominates(resolved))

    def domains(self) -> tuple[ErrorDomain, ...]:
        """Return the domains that have at least one entry."""
        present = {entry.domain for entry in self._entries.values()}
        return tuple(member for member in ErrorDomain if member in present)

    def grouped(self) -> dict[str, tuple[AppError, ...]]:
        """Return entries grouped by domain value."""
        return {domain.value: self.by_domain(domain) for domain in self.domains()}

    def counts(self) -> dict[str, int]:
        """Return per-domain and per-severity counts."""
        totals: dict[str, int] = {}
        for entry in self._entries.values():
            totals[entry.domain.value] = totals.get(entry.domain.value, 0) + 1
            key = f"severity.{entry.severity.value}"
            totals[key] = totals.get(key, 0) + 1
        return dict(sorted(totals.items()))

    def search(self, query: str) -> tuple[AppError, ...]:
        """Return entries whose code, message or remediation contains text."""
        needle = query.strip().casefold()
        if not needle:
            return self.ordered()
        return tuple(
            entry
            for entry in self.ordered()
            if needle in entry.code
            or needle in entry.message.casefold()
            or needle in entry.remediation.casefold()
        )

    def explain(
        self,
        exception: BaseException,
        *,
        fallback: AppError | None = None,
    ) -> AppError:
        """Map an exception onto a catalogued error, preserving its message."""
        code = error_code_for_exception(exception)
        entry = self.get(code) or self.get(FALLBACK_ERROR_CODE) or fallback
        if entry is None:
            entry = AppError(
                code=FALLBACK_ERROR_CODE,
                domain=ErrorDomain.RELEASE,
                severity=ErrorSeverity.ERROR,
                message="An unexpected error occurred",
                remediation="Retry the action; if it persists, restart RedScribe.",
            )
        return entry.with_cause(f"{type(exception).__name__}: {exception}")

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Check catalog invariants and return structured issues."""
        issues: list[ValidationIssue] = []
        seen: dict[str, int] = {}
        for entry in self._entries.values():
            seen[entry.code] = seen.get(entry.code, 0) + 1
            if not entry.code.startswith(f"{entry.domain.value}."):
                issues.append(
                    ValidationIssue(
                        code="release.error.domain_mismatch",
                        message=f"Code {entry.code} is not namespaced under {entry.domain.value}",
                        path=entry.code,
                    )
                )
            if not entry.remediation:
                issues.append(
                    ValidationIssue(
                        code="release.error.missing_remediation",
                        message=f"Error {entry.code} has no remediation hint",
                        path=entry.code,
                    )
                )
        for code, count in sorted(seen.items()):
            if count > 1:
                issues.append(
                    ValidationIssue(
                        code="release.error.duplicate_code",
                        message=f"Error code {code} is defined {count} times",
                        path=code,
                    )
                )
        if not self._entries:
            issues.append(
                ValidationIssue(
                    code="release.error.empty_catalog",
                    message="The error catalog is empty",
                    path="catalog",
                )
            )
        return tuple(issues)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "entries": [entry.as_dict() for entry in self.ordered()],
            "domains": [domain.value for domain in self.domains()],
            "counts": self.counts(),
        }

    @classmethod
    def from_entries(cls, raw: Iterable[Mapping[str, Any]]) -> ErrorCatalog:
        """Build a catalog from decoded error mappings."""
        return cls(AppError.from_dict(entry) for entry in raw)


EXCEPTION_ERROR_CODES: tuple[tuple[type[BaseException], str], ...] = (
    (FileNotFoundError, "storage.missing"),
    (ConnectionError, "network.unreachable"),
    (TimeoutError, "network.timeout"),
    (PermissionError, "auth.denied"),
    (OSError, "storage.io_failure"),
    (KeyError, "validation.missing_field"),
    (TypeError, "validation.invalid_type"),
    (ValueError, "validation.invalid_value"),
    (RuntimeError, "release.internal"),
)


def error_code_for_exception(exception: BaseException) -> str:
    """Return the catalog code mapped to an exception's class hierarchy."""
    for exception_type, code in EXCEPTION_ERROR_CODES:
        if isinstance(exception, exception_type):
            return code
    return FALLBACK_ERROR_CODE


DEFAULT_ERRORS: tuple[AppError, ...] = (
    AppError(
        code="validation.invalid_value",
        domain=ErrorDomain.VALIDATION,
        severity=ErrorSeverity.WARNING,
        message="The value is not valid",
        remediation="Check the highlighted field and try again.",
    ),
    AppError(
        code="validation.invalid_type",
        domain=ErrorDomain.VALIDATION,
        severity=ErrorSeverity.WARNING,
        message="The value has the wrong type",
        remediation="Send text, numbers or booleans in the expected shape.",
    ),
    AppError(
        code="validation.missing_field",
        domain=ErrorDomain.VALIDATION,
        severity=ErrorSeverity.WARNING,
        message="A required field is missing",
        remediation="Fill in every required field before submitting.",
    ),
    AppError(
        code="validation.duplicate_code",
        domain=ErrorDomain.VALIDATION,
        severity=ErrorSeverity.ERROR,
        message="The code is already registered",
        remediation="Pick a unique code or replace the existing entry explicitly.",
    ),
    AppError(
        code="storage.missing",
        domain=ErrorDomain.STORAGE,
        severity=ErrorSeverity.WARNING,
        message="The requested record does not exist",
        remediation="Refresh the list and choose an existing record.",
    ),
    AppError(
        code="storage.io_failure",
        domain=ErrorDomain.STORAGE,
        severity=ErrorSeverity.ERROR,
        message="The vault could not be read or written",
        remediation="Check disk space and permissions, then retry.",
        retry=RetryPolicy.BACKOFF,
    ),
    AppError(
        code="storage.checksum_mismatch",
        domain=ErrorDomain.STORAGE,
        severity=ErrorSeverity.CRITICAL,
        message="Stored data failed its integrity check",
        remediation="Restore the record from a backup or re-import it.",
    ),
    AppError(
        code="network.timeout",
        domain=ErrorDomain.NETWORK,
        severity=ErrorSeverity.WARNING,
        message="The request timed out",
        remediation="Check the connection and retry with a smaller request.",
        retry=RetryPolicy.BACKOFF,
    ),
    AppError(
        code="network.unreachable",
        domain=ErrorDomain.NETWORK,
        severity=ErrorSeverity.ERROR,
        message="The endpoint could not be reached",
        remediation="Verify the address and that the service is running.",
        retry=RetryPolicy.BACKOFF,
    ),
    AppError(
        code="auth.denied",
        domain=ErrorDomain.AUTH,
        severity=ErrorSeverity.WARNING,
        message="You are not allowed to perform this action",
        remediation="Ask an administrator for the required capability.",
        retry=RetryPolicy.USER_ACTION,
    ),
    AppError(
        code="release.internal",
        domain=ErrorDomain.RELEASE,
        severity=ErrorSeverity.CRITICAL,
        message="An internal release error occurred",
        remediation="Retry once, then restart RedScribe and report the issue.",
    ),
    AppError(
        code="release.unknown",
        domain=ErrorDomain.RELEASE,
        severity=ErrorSeverity.ERROR,
        message="An unexpected error occurred",
        remediation="Retry the action; if it persists, restart RedScribe.",
    ),
    AppError(
        code="performance.budget_exceeded",
        domain=ErrorDomain.PERFORMANCE,
        severity=ErrorSeverity.WARNING,
        message="The operation exceeded its performance budget",
        remediation="Profile the operation and reduce ticks or allocations.",
    ),
    AppError(
        code="onboarding.invalid_tour",
        domain=ErrorDomain.ONBOARDING,
        severity=ErrorSeverity.WARNING,
        message="The onboarding tour is malformed",
        remediation="Ensure every step has a unique id, anchor, title and body.",
    ),
    AppError(
        code="onboarding.step_missing",
        domain=ErrorDomain.ONBOARDING,
        severity=ErrorSeverity.WARNING,
        message="The requested tour step does not exist",
        remediation="Restart the tour and follow its steps in order.",
        retry=RetryPolicy.USER_ACTION,
    ),
    AppError(
        code="surfaces.duplicate_surface",
        domain=ErrorDomain.SURFACES,
        severity=ErrorSeverity.WARNING,
        message="The surface already has an empty state",
        remediation="Replace the existing entry instead of adding another.",
    ),
    AppError(
        code="notes.invalid_version",
        domain=ErrorDomain.NOTES,
        severity=ErrorSeverity.ERROR,
        message="The release version is not a semantic version",
        remediation="Use a version such as 6.0.0 or 6.1.0-rc.1.",
    ),
    AppError(
        code="notes.insecure_link",
        domain=ErrorDomain.NOTES,
        severity=ErrorSeverity.ERROR,
        message="Release notes may only link to secure URLs",
        remediation="Use an https:// link with a visible label.",
        retry=RetryPolicy.USER_ACTION,
    ),
    AppError(
        code="flags.invalid_definition",
        domain=ErrorDomain.FLAGS,
        severity=ErrorSeverity.ERROR,
        message="The feature flag definition is invalid",
        remediation="Check the key, rollout percentage and subject lists.",
    ),
    AppError(
        code="flags.unknown_flag",
        domain=ErrorDomain.FLAGS,
        severity=ErrorSeverity.WARNING,
        message="The requested feature flag is not defined",
        remediation="Choose a flag from the list or define it first.",
    ),
    AppError(
        code="plugin.load_failed",
        domain=ErrorDomain.PLUGIN,
        severity=ErrorSeverity.ERROR,
        message="A plugin could not be loaded",
        remediation="Reinstall the plugin and verify its manifest.",
        retry=RetryPolicy.IMMEDIATE,
    ),
    AppError(
        code="render.failed",
        domain=ErrorDomain.RENDER,
        severity=ErrorSeverity.ERROR,
        message="The view could not be rendered",
        remediation="Reload the view; reduce the dataset if it persists.",
    ),
)


def default_error_catalog() -> ErrorCatalog:
    """Build the catalog shipped with RedScribe."""
    return ErrorCatalog(DEFAULT_ERRORS)


def error_from_dict(raw: Mapping[str, Any]) -> AppError:
    """Build a catalogued error from a decoded mapping."""
    return AppError.from_dict(raw)


def severity_counts(entries: Iterable[AppError]) -> dict[str, int]:
    """Count entries per severity in stable order."""
    counts: dict[str, int] = {}
    for entry in entries:
        counts[entry.severity.value] = counts.get(entry.severity.value, 0) + 1
    return dict(sorted(counts.items()))


def retry_entries(entries: Iterable[AppError]) -> tuple[AppError, ...]:
    """Return the entries that may be retried, in stable order."""
    return tuple(entry for entry in entries if entry.retryable)
