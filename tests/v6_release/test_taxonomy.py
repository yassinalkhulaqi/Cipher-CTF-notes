"""Tests for the structured error taxonomy."""

from __future__ import annotations

import pytest

from redscribe.v6.release.taxonomy import (
    DEFAULT_ERRORS,
    FALLBACK_ERROR_CODE,
    AppError,
    ErrorCatalog,
    TaxonomyError,
    default_error_catalog,
    domain_of_code,
    error_code_for_exception,
    error_from_dict,
    retry_entries,
    severity_counts,
)
from redscribe.v6.release.types import ErrorDomain, ErrorSeverity, RetryPolicy


def make_error(
    code: str = "validation.invalid_value",
    *,
    domain: ErrorDomain = ErrorDomain.VALIDATION,
    severity: ErrorSeverity = ErrorSeverity.WARNING,
    remediation: str = "Try again.",
) -> AppError:
    return AppError(
        code=code,
        domain=domain,
        severity=severity,
        message="Something failed",
        remediation=remediation,
    )


class TestAppError:
    def test_construction(self) -> None:
        error = make_error()
        assert error.code == "validation.invalid_value"
        assert error.domain is ErrorDomain.VALIDATION
        assert error.severity is ErrorSeverity.WARNING
        assert error.retry is RetryPolicy.NONE
        assert not error.retryable
        assert error.summary() == "validation.invalid_value: Something failed"

    def test_code_is_normalized(self) -> None:
        error = make_error("Validation.Invalid_Value")
        assert error.code == "validation.invalid_value"

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"code": "bad"}, "Invalid error code"),
            ({"code": "flags.broken", "domain": ErrorDomain.VALIDATION}, "namespaced"),
            ({"code": "validation.x", "message": " "}, "cannot be blank"),
            ({"code": "validation.x", "remediation": "x" * 513}, "exceeds"),
            ({"code": "validation.x", "retry": "sometimes"}, "Unknown"),
        ],
    )
    def test_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {
            "code": "validation.invalid_value",
            "domain": ErrorDomain.VALIDATION,
            "severity": ErrorSeverity.ERROR,
            "message": "Broken",
        }
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            AppError(**values)  # type: ignore[arg-type]

    def test_with_cause_and_retry(self) -> None:
        error = make_error()
        caused = error.with_cause("ValueError: nope")
        assert caused.cause == "ValueError: nope"
        assert error.cause == ""
        retried = error.with_retry("backoff")
        assert retried.retry is RetryPolicy.BACKOFF
        assert retried.retryable

    def test_round_trip(self) -> None:
        error = make_error().with_retry("user_action").with_cause("KeyError: x")
        payload = error.as_dict()
        restored = AppError.from_dict(payload)
        assert restored == error
        assert payload["retryable"] is True

    def test_from_dict_defaults(self) -> None:
        restored = error_from_dict({"code": "release.internal", "message": "Boom"})
        assert restored.domain is ErrorDomain.RELEASE
        assert restored.severity is ErrorSeverity.ERROR
        assert restored.retry is RetryPolicy.NONE

    def test_from_dict_rejects_non_mapping(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            AppError.from_dict([])  # type: ignore[arg-type]


class TestErrorCatalog:
    def test_default_catalog(self) -> None:
        catalog = default_error_catalog()
        assert len(catalog) == len(DEFAULT_ERRORS)
        assert "release.unknown" in catalog
        assert catalog.get("release.unknown") is not None
        assert catalog.get("does.not.exist") is None
        with pytest.raises(KeyError):
            catalog.require("does.not.exist")

    def test_codes_and_ordering(self) -> None:
        catalog = default_error_catalog()
        codes = catalog.codes()
        assert codes == tuple(sorted(codes))
        entries = catalog.ordered()
        domains = [entry.domain.value for entry in entries]
        assert domains == sorted(domains)
        validation = catalog.by_domain("validation")
        assert all(entry.domain is ErrorDomain.VALIDATION for entry in validation)
        ranks = [entry.severity.rank for entry in validation]
        assert ranks == sorted(ranks, reverse=True)

    def test_domains_and_grouping(self) -> None:
        catalog = default_error_catalog()
        domains = catalog.domains()
        assert ErrorDomain.VALIDATION in domains
        assert domains == tuple(member for member in ErrorDomain if member in set(domains))
        grouped = catalog.grouped()
        assert set(grouped) == {domain.value for domain in domains}
        assert len(grouped["flags"]) >= 1

    def test_by_severity(self) -> None:
        catalog = default_error_catalog()
        critical = catalog.by_severity("critical")
        assert critical
        assert all(entry.severity is ErrorSeverity.CRITICAL for entry in critical)
        everything = catalog.by_severity("info")
        assert len(everything) == len(catalog)

    def test_counts(self) -> None:
        counts = default_error_catalog().counts()
        assert counts["validation"] >= 1
        assert counts["severity.error"] >= 1
        assert list(counts) == sorted(counts)

    def test_search(self) -> None:
        catalog = default_error_catalog()
        assert len(catalog.search("   ")) == len(catalog)
        hits = catalog.search("timeout")
        assert [entry.code for entry in hits] == ["network.timeout"]
        assert catalog.search("zzz-nothing") == ()

    def test_register_and_unregister(self) -> None:
        catalog = ErrorCatalog()
        error = make_error()
        assert catalog.register(error) == error
        with pytest.raises(TaxonomyError, match="Duplicate"):
            catalog.register(error)
        replacement = error.with_retry("immediate")
        assert catalog.register(replacement, replace=True).retry is RetryPolicy.IMMEDIATE
        assert catalog.unregister(error.code)
        assert not catalog.unregister(error.code)

    def test_register_rejects_non_error(self) -> None:
        with pytest.raises(TaxonomyError, match="AppError"):
            ErrorCatalog().register({"code": "validation.x"})  # type: ignore[arg-type]

    def test_iteration(self) -> None:
        catalog = default_error_catalog()
        assert [entry.code for entry in catalog] == list(catalog.codes())

    def test_validate_clean(self) -> None:
        assert default_error_catalog().validate() == ()

    def test_validate_missing_remediation(self) -> None:
        catalog = ErrorCatalog([make_error(remediation="")])
        issues = catalog.validate()
        assert [issue.code for issue in issues] == ["release.error.missing_remediation"]

    def test_validate_empty(self) -> None:
        issues = ErrorCatalog().validate()
        assert [issue.code for issue in issues] == ["release.error.empty_catalog"]

    def test_as_dict(self) -> None:
        payload = default_error_catalog().as_dict()
        assert isinstance(payload["entries"], list)
        assert payload["domains"]
        assert payload["counts"]
        rebuilt = ErrorCatalog.from_entries([entry.as_dict() for entry in default_error_catalog()])
        assert rebuilt.codes() == default_error_catalog().codes()


class TestExceptionMapping:
    @pytest.mark.parametrize(
        ("exception", "code"),
        [
            (FileNotFoundError("x"), "storage.missing"),
            (ConnectionError("x"), "network.unreachable"),
            (TimeoutError("x"), "network.timeout"),
            (PermissionError("x"), "auth.denied"),
            (OSError("x"), "storage.io_failure"),
            (KeyError("x"), "validation.missing_field"),
            (TypeError("x"), "validation.invalid_type"),
            (ValueError("x"), "validation.invalid_value"),
            (RuntimeError("x"), "release.internal"),
            (ZeroDivisionError("x"), FALLBACK_ERROR_CODE),
        ],
    )
    def test_error_code_for_exception(self, exception: BaseException, code: str) -> None:
        assert error_code_for_exception(exception) == code

    def test_explain_keeps_cause(self) -> None:
        catalog = default_error_catalog()
        explained = catalog.explain(TimeoutError("took too long"))
        assert explained.code == "network.timeout"
        assert explained.cause == "TimeoutError: took too long"
        assert explained.retryable

    def test_explain_falls_back(self) -> None:
        catalog = ErrorCatalog()
        explained = catalog.explain(ZeroDivisionError("nope"))
        assert explained.code == FALLBACK_ERROR_CODE
        assert explained.domain is ErrorDomain.RELEASE

    def test_domain_of_code(self) -> None:
        assert domain_of_code("flags.invalid_definition") is ErrorDomain.FLAGS
        assert domain_of_code("mystery.code") is ErrorDomain.RELEASE

    def test_retry_entries(self) -> None:
        entries = retry_entries(default_error_catalog())
        assert entries
        assert all(entry.retryable for entry in entries)
        assert [entry.code for entry in entries] == [
            entry.code for entry in entries if entry.retry.retryable
        ]

    def test_severity_counts(self) -> None:
        counts = severity_counts(DEFAULT_ERRORS)
        assert sum(counts.values()) == len(DEFAULT_ERRORS)
        assert counts["error"] >= 1
