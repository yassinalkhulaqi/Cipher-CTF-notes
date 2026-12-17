"""Structured validation for security-layer payloads.

Every validator returns a :class:`ValidationReport` of
:class:`~redscribe.v6.foundation.types.ValidationIssue` values instead of
raising, so one API call can surface every problem in a request. Codes are
stable strings shared with the frontend.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from enum import Enum

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import (
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    CODE_TOO_LONG,
    CODE_TOO_MANY,
    ValidationReport,
    issue,
)
from redscribe.v6.security.redaction import RedactionRule
from redscribe.v6.security.scanning import DetectionRule, validate_rules
from redscribe.v6.security.types import (
    MAX_PASSPHRASE_LENGTH,
    MAX_SECRET_NAME,
    MAX_SECRET_VALUE,
    MIN_PASSPHRASE_LENGTH,
    Confidence,
    PrivacyMode,
    SealedEnvelope,
    SecretKind,
    is_recovery_code,
    normalize_recovery_code,
)

CODE_WEAK_PASSPHRASE = "weak_passphrase"
CODE_PASSPHRASE_MISMATCH = "passphrase_mismatch"
CODE_INVALID_ENVELOPE = "invalid_envelope"
CODE_INVALID_NAME = "invalid_name"
CODE_INVALID_TEXT = "invalid_text"
CODE_INVALID_CODE = "invalid_recovery_code"
CODE_INVALID_MODE = "invalid_mode"
CODE_INVALID_COUNT = "invalid_count"
CODE_INVALID_RULE = "invalid_rule"
CODE_DUPLICATE_RULE = "duplicate_rule"

MIN_SCORE = 2
COMMON_PASSPHRASES: frozenset[str] = frozenset(
    {
        "password",
        "password123",
        "passw0rd",
        "letmein",
        "changeme",
        "qwertyuiop",
        "123456789012",
        "correcthorsebatterystaple",
        "redscribe",
        "administrator",
    }
)
_CHARACTER_CLASSES = (
    re.compile(r"[a-z]"),
    re.compile(r"[A-Z]"),
    re.compile(r"[0-9]"),
    re.compile(r"[^A-Za-z0-9]"),
)


def enum_text(value: object) -> str:
    """Render an enum member by its value and anything else as text."""
    if isinstance(value, Enum):
        return str(value.value)
    return str(value)


def character_classes(passphrase: str) -> int:
    """Count how many character classes a passphrase uses."""
    return sum(1 for pattern in _CHARACTER_CLASSES if pattern.search(passphrase))


def passphrase_score(passphrase: str) -> int:
    """Score a passphrase from 0 (useless) to 4 (strong).

    The score combines a length tier with the number of character classes; it
    is a policy heuristic, not an entropy estimate.
    """
    if not isinstance(passphrase, str) or not passphrase:
        return 0
    length = len(passphrase)
    if length < 8:
        length_tier = 0
    elif length < MIN_PASSPHRASE_LENGTH:
        length_tier = 1
    elif length < 24:
        length_tier = 2
    else:
        length_tier = 3
    class_tier = min(character_classes(passphrase), 4)
    if length_tier == 0:
        return 0
    return min(4, length_tier + (1 if class_tier >= 2 else 0) + (1 if class_tier >= 3 else 0))


def passphrase_notes(passphrase: str) -> tuple[str, ...]:
    """Return human-readable weaknesses found in a passphrase."""
    notes: list[str] = []
    if len(passphrase) < MIN_PASSPHRASE_LENGTH:
        notes.append(f"shorter than {MIN_PASSPHRASE_LENGTH} characters")
    if character_classes(passphrase) < 2:
        notes.append("uses a single character class")
    if passphrase.casefold() in COMMON_PASSPHRASES:
        notes.append("is a well-known passphrase")
    if re.search(r"(.)\1{3,}", passphrase):
        notes.append("repeats one character four or more times")
    if re.fullmatch(r"\d+", passphrase):
        notes.append("contains digits only")
    if (
        passphrase.casefold()
        in {
            "".join(sorted(passphrase.casefold())),
        }
        and len(set(passphrase)) > 1
    ):
        notes.append("characters are sorted")
    return tuple(notes)


def validate_passphrase(
    raw: object,
    path: str = "passphrase",
    *,
    enforce_strength: bool = True,
) -> ValidationReport:
    """Validate a passphrase for length, type and optional strength policy."""
    report = ValidationReport()
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return report.error(CODE_INVALID_TYPE, "Passphrase bytes must be UTF-8", path)
    elif isinstance(raw, str):
        text = raw
    else:
        return report.error(CODE_INVALID_TYPE, "Passphrase must be text", path)
    if len(text) < MIN_PASSPHRASE_LENGTH:
        report.error(
            CODE_WEAK_PASSPHRASE,
            f"Passphrase must contain at least {MIN_PASSPHRASE_LENGTH} characters",
            path,
        )
        return report
    if len(text) > MAX_PASSPHRASE_LENGTH:
        report.error(
            CODE_TOO_LONG,
            f"Passphrase must contain at most {MAX_PASSPHRASE_LENGTH} characters",
            path,
        )
        return report
    if text != text.strip():
        report.warning("Passphrase has leading or trailing whitespace", path)
    if enforce_strength:
        if text.casefold() in COMMON_PASSPHRASES:
            report.error(CODE_WEAK_PASSPHRASE, "Passphrase is too common", path)
        elif len(set(text)) < 4:
            report.error(
                CODE_WEAK_PASSPHRASE,
                "Passphrase repeats too few distinct characters",
                path,
            )
        elif text.isdigit():
            report.error(CODE_WEAK_PASSPHRASE, "Passphrase cannot be digits only", path)
        elif passphrase_score(text) < MIN_SCORE:
            report.error(
                CODE_WEAK_PASSPHRASE,
                "Passphrase is too weak; use more length or character classes",
                path,
            )
    for note in passphrase_notes(text):
        if note in {"shorter than 12 characters", "is a well-known passphrase"}:
            continue
        report.warning(f"Passphrase {note}", path)
    return report


def validate_envelope_payload(raw: object, path: str = "envelope") -> ValidationReport:
    """Validate a wire envelope mapping without authenticating it."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Envelope must be a mapping", path)
    try:
        SealedEnvelope.from_dict(raw)
    except ValueError as error:
        report.error(CODE_INVALID_ENVELOPE, str(error), path)
    return report


def validate_secret_name(raw: object, path: str = "name") -> ValidationReport:
    """Validate a secret record name."""
    report = ValidationReport()
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Secret name must be text", path)
    if not raw or len(raw) > MAX_SECRET_NAME:
        return report.error(
            CODE_INVALID_NAME,
            f"Secret name must be 1-{MAX_SECRET_NAME} characters",
            path,
        )
    if not re.match(r"^[A-Za-z0-9]", raw) or "\n" in raw or "\r" in raw:
        return report.error(
            CODE_INVALID_NAME,
            "Secret name must start alphanumerically and stay on one line",
            path,
        )
    if any(token in raw.casefold() for token in ("passphrase", "password")):
        report.warning("Secret name mentions a credential; names are logged", path)
    return report


def validate_secret_value(raw: object, path: str = "value") -> ValidationReport:
    """Validate a plaintext secret value before sealing."""
    report = ValidationReport()
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Secret value must be text", path)
    if not raw:
        return report.error(CODE_INVALID_VALUE, "Secret value cannot be empty", path)
    if len(raw) > MAX_SECRET_VALUE:
        report.error(
            CODE_TOO_LONG,
            f"Secret value exceeds {MAX_SECRET_VALUE} characters",
            path,
        )
    return report


def validate_seal_payload(raw: object, path: str = "payload") -> ValidationReport:
    """Validate a seal request: passphrase, name and plaintext."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Seal payload must be a mapping", path)
    for name in ("passphrase", "name", "value"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    if "passphrase" in raw:
        report.merge(validate_passphrase(raw["passphrase"], f"{path}.passphrase"))
    if "name" in raw:
        report.merge(validate_secret_name(raw["name"], f"{path}.name"))
    if "value" in raw:
        report.merge(validate_secret_value(raw["value"], f"{path}.value"))
    return report


def validate_open_payload(raw: object, path: str = "payload") -> ValidationReport:
    """Validate an open request: passphrase and record id."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Open payload must be a mapping", path)
    for name in ("passphrase", "id"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    if "passphrase" in raw:
        report.merge(validate_passphrase(raw["passphrase"], f"{path}.passphrase"))
    if "id" in raw and (not isinstance(raw["id"], str) or not raw["id"]):
        report.error(CODE_INVALID_VALUE, "Record id cannot be blank", f"{path}.id")
    return report


def validate_rotation_payload(raw: object, path: str = "payload") -> ValidationReport:
    """Validate a rotation request with two distinct passphrases."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Rotation payload must be a mapping", path)
    for name in ("old_passphrase", "new_passphrase"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    if "old_passphrase" in raw:
        report.merge(
            validate_passphrase(
                raw["old_passphrase"],
                f"{path}.old_passphrase",
                enforce_strength=False,
            )
        )
    if "new_passphrase" in raw:
        report.merge(validate_passphrase(raw["new_passphrase"], f"{path}.new_passphrase"))
    old = raw.get("old_passphrase")
    new = raw.get("new_passphrase")
    if isinstance(old, str) and isinstance(new, str) and old == new:
        report.error(
            CODE_PASSPHRASE_MISMATCH,
            "New passphrase must differ from the old one",
            f"{path}.new_passphrase",
        )
    return report


def validate_mode_payload(raw: object, path: str = "payload") -> ValidationReport:
    """Validate a privacy-mode change request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Mode payload must be a mapping", path)
    if "mode" not in raw:
        return report.error(CODE_MISSING_FIELD, "Missing field: mode", f"{path}.mode")
    try:
        PrivacyMode.parse(enum_text(raw["mode"]))
    except ValueError:
        report.error(CODE_INVALID_MODE, f"Unknown privacy mode: {raw['mode']}", f"{path}.mode")
    reason = raw.get("reason", "")
    if reason is not None and not isinstance(reason, str):
        report.error(CODE_INVALID_TYPE, "Mode reason must be text", f"{path}.reason")
    proof = raw.get("proof")
    if proof is not None and not isinstance(proof, str):
        report.error(CODE_INVALID_TYPE, "Mode proof must be text", f"{path}.proof")
    return report


def validate_scan_payload(raw: object, path: str = "payload") -> ValidationReport:
    """Validate a scan request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Scan payload must be a mapping", path)
    if "text" not in raw:
        return report.error(CODE_MISSING_FIELD, "Missing field: text", f"{path}.text")
    text = raw["text"]
    if not isinstance(text, str):
        report.error(CODE_INVALID_TYPE, "Scan text must be a string", f"{path}.text")
    elif len(text) > MAX_SECRET_VALUE * 4:
        report.error(CODE_TOO_LONG, "Scan text is too large", f"{path}.text")
    include_entropy = raw.get("include_entropy", True)
    if not isinstance(include_entropy, bool):
        report.error(
            CODE_INVALID_TYPE,
            "include_entropy must be a boolean",
            f"{path}.include_entropy",
        )
    return report


def validate_redact_payload(raw: object, path: str = "payload") -> ValidationReport:
    """Validate a redaction request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Redact payload must be a mapping", path)
    text = raw.get("text")
    if text is None:
        report.error(CODE_MISSING_FIELD, "Missing field: text", f"{path}.text")
    elif not isinstance(text, str):
        report.error(CODE_INVALID_TYPE, "Redact text must be a string", f"{path}.text")
    rules = raw.get("rules")
    if rules is not None:
        report.merge(validate_redaction_rule_list(rules, f"{path}.rules"))
    return report


def validate_recovery_issue_payload(raw: object, path: str = "payload") -> ValidationReport:
    """Validate a recovery-code issue request."""
    report = ValidationReport()
    if raw is None:
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Recovery payload must be a mapping", path)
    count = raw.get("count", 5)
    if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 20:
        report.error(CODE_INVALID_COUNT, "Recovery count must be between 1 and 20", f"{path}.count")
    return report


def validate_recovery_code(raw: object, path: str = "code") -> ValidationReport:
    """Validate a recovery code in grouped or compact form."""
    report = ValidationReport()
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Recovery code must be text", path)
    try:
        normalize_recovery_code(raw)
    except ValueError as error:
        report.error(CODE_INVALID_CODE, str(error), path)
    else:
        if not is_recovery_code(raw) and "-" in raw:
            report.warning("Recovery code grouping is non-standard", path)
    return report


def validate_recovery_consume_payload(raw: object, path: str = "payload") -> ValidationReport:
    """Validate a recovery-code consumption request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Recovery payload must be a mapping", path)
    if "code" not in raw:
        return report.error(CODE_MISSING_FIELD, "Missing field: code", f"{path}.code")
    report.merge(validate_recovery_code(raw["code"], f"{path}.code"))
    return report


def validate_detection_rule(raw: object, path: str = "rule") -> ValidationReport:
    """Validate one detection rule definition."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Detection rule must be a mapping", path)
    for name in ("id", "kind", "pattern"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    try:
        SecretKind.parse(enum_text(raw.get("kind", "")))
    except ValueError:
        report.error(
            CODE_INVALID_VALUE,
            f"Unknown secret kind: {raw.get('kind')}",
            f"{path}.kind",
        )
    try:
        Confidence.parse(enum_text(raw.get("confidence", Confidence.MEDIUM.value)))
    except ValueError:
        report.error(CODE_INVALID_VALUE, "Unknown confidence", f"{path}.confidence")
    try:
        DetectionRule(
            id=str(raw.get("id", "")),
            kind=SecretKind.parse(enum_text(raw.get("kind", SecretKind.GENERIC.value))),
            pattern=str(raw.get("pattern", "")),
            confidence=Confidence.parse(enum_text(raw.get("confidence", Confidence.MEDIUM.value))),
            description=str(raw.get("description", "")),
            secret_group=int(str(raw.get("secret_group", 0))),
            replacement=str(raw.get("replacement", "[redacted]")),
        )
    except (ValueError, TypeError) as error:
        report.error(CODE_INVALID_RULE, str(error), path)
    return report


def validate_redaction_rule(raw: object, path: str = "rule") -> ValidationReport:
    """Validate one redaction rule definition."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Redaction rule must be a mapping", path)
    for name in ("id", "pattern"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    try:
        RedactionRule(
            id=str(raw.get("id", "")),
            pattern=str(raw.get("pattern", "")),
            replacement=str(raw.get("replacement", "[redacted]")),
            group=int(str(raw.get("group", 0))),
            description=str(raw.get("description", "")),
        )
    except (ValueError, TypeError) as error:
        report.error(CODE_INVALID_RULE, str(error), path)
    return report


def validate_redaction_rule_list(raw: object, path: str = "rules") -> ValidationReport:
    """Validate a sequence of redaction rule definitions."""
    report = ValidationReport()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return report.error(CODE_INVALID_TYPE, "Rules must be a sequence", path)
    if len(raw) > 32:
        return report.error(CODE_TOO_MANY, "At most 32 rules are supported", path)
    seen: set[str] = set()
    for position, entry in enumerate(raw):
        child = f"{path}[{position}]"
        report.merge(validate_redaction_rule(entry, child))
        if isinstance(entry, Mapping):
            rule_id = str(entry.get("id", ""))
            if rule_id and rule_id in seen:
                report.error(CODE_DUPLICATE_RULE, f"Duplicate rule id: {rule_id}", child)
            seen.add(rule_id)
    return report


def validate_rule_collection(
    rules: Sequence[DetectionRule],
    path: str = "rules",
) -> ValidationReport:
    """Validate a collection of compiled detection rules."""
    report = ValidationReport()
    for problem in validate_rules(rules):
        report.error(CODE_DUPLICATE_RULE, problem, path)
    for rule in rules:
        if not rule.description:
            report.warning(f"Rule {rule.id} has no description", f"{path}.{rule.id}")
    return report


def validate_audit_query(raw: object, path: str = "payload") -> ValidationReport:
    """Validate an audit query request."""
    report = ValidationReport()
    if raw is None:
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Audit query must be a mapping", path)
    kind = raw.get("kind")
    if kind is not None:
        from redscribe.v6.security.audit import is_audit_kind

        if not is_audit_kind(kind):
            report.error(CODE_INVALID_VALUE, f"Unknown audit kind: {kind}", f"{path}.kind")
    limit = raw.get("limit", 50)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 500:
        report.error(CODE_INVALID_COUNT, "Audit limit must be between 1 and 500", f"{path}.limit")
    return report


def first_code(issues: Sequence[ValidationIssue]) -> str:
    """Return the first issue code, or an empty string."""
    return issues[0].code if issues else ""


def issues_at(report: ValidationReport, path: str) -> tuple[ValidationIssue, ...]:
    """Return issues anchored at one path prefix."""
    return tuple(
        entry for entry in report.issues if entry.path == path or entry.path.startswith(f"{path}.")
    )


def summarize_report(report: ValidationReport) -> str:
    """Render a one-line deterministic summary of a report."""
    if report.ok:
        return "ok"
    first = report.first()
    if first is None:
        return "invalid"
    return f"{len(report.issues)} issue(s); first={first.code}: {first.message}"


def issue_at(code: str, message: str, path: str) -> ValidationIssue:
    """Small re-export so callers can build issues with one import."""
    return issue(code, message, path)
