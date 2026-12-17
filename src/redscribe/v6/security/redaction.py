"""Redaction rules and the span-reporting redaction engine.

A :class:`RedactionRule` pairs a regular expression with a replacement token,
so previews and audit details can be masked without ever echoing the original
value. :func:`redact_text` resolves overlapping matches deterministically
(leftmost, then the rule declared first) and reports every replaced span, which
lets the UI highlight exactly what was hidden.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.security.types import (
    MAX_SCAN_TEXT,
    RedactionResult,
    RedactionSpan,
)

MAX_RULE_HITS = 1024


@dataclass(frozen=True, slots=True)
class RedactionRule:
    """A pattern plus the replacement that hides it."""

    id: str
    pattern: str
    replacement: str = "[redacted]"
    group: int = 0
    description: str = ""
    _compiled: re.Pattern[str] | None = None

    def __post_init__(self) -> None:
        if not self.id or not re.match(r"^[a-z][a-z0-9_.-]*$", self.id):
            raise ValueError(f"Invalid redaction rule id: {self.id}")
        if self.group < 0:
            raise ValueError("Redaction group cannot be negative")
        try:
            compiled = re.compile(self.pattern)
        except re.error as error:
            raise ValueError(f"Invalid redaction pattern for {self.id}: {error}") from error
        object.__setattr__(self, "_compiled", compiled)

    @property
    def regex(self) -> re.Pattern[str]:
        """Return the compiled pattern."""
        if self._compiled is None:  # pragma: no cover - guarded by __post_init__
            raise ValueError("Redaction rule was not compiled")
        return self._compiled

    def matches(self, text: str) -> tuple[tuple[int, int], ...]:
        """Return spans this rule would replace."""
        spans: list[tuple[int, int]] = []
        for match in self.regex.finditer(text):
            try:
                start, end = match.span(self.group)
            except IndexError:
                start, end = match.span(0)
            if end > start:
                spans.append((start, end))
        return tuple(spans)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "pattern": self.pattern,
            "replacement": self.replacement,
            "group": self.group,
            "description": self.description,
        }


DEFAULT_REDACTION_RULES: tuple[RedactionRule, ...] = (
    RedactionRule(
        id="assignment.secret",
        pattern=r"(?i)(?:password|passwd|pwd|secret|token)\s*[=:]\s*[\"']?([^\s\"'<>]{6,128})",
        group=1,
        description="Credential assignment values",
    ),
    RedactionRule(
        id="bearer.header",
        pattern=r"(?i)\bbearer\s+([A-Za-z0-9._~+/=-]{12,512})",
        group=1,
        description="Bearer tokens in headers",
    ),
    RedactionRule(
        id="aws.key",
        pattern=r"\b((?:AKIA|ASIA)[0-9A-Z]{16})\b",
        group=1,
        description="AWS access key identifiers",
    ),
    RedactionRule(
        id="jwt.token",
        pattern=r"\b(eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})",
        group=1,
        description="Compact JWTs",
    ),
    RedactionRule(
        id="pem.key",
        pattern=r"(-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----)",
        group=1,
        description="PEM private key headers",
    ),
    RedactionRule(
        id="recovery.code",
        pattern=r"\b([A-Z2-9]{4}(?:-[A-Z2-9]{4}){3})\b",
        group=1,
        description="Grouped recovery codes",
    ),
)


@dataclass(frozen=True, slots=True)
class RedactionPolicy:
    """An ordered rule set with a fallback replacement."""

    rules: tuple[RedactionRule, ...] = DEFAULT_REDACTION_RULES
    fallback: str = "[redacted]"

    def __post_init__(self) -> None:
        object.__setattr__(self, "rules", tuple(self.rules))
        if not self.fallback:
            raise ValueError("Redaction fallback cannot be blank")
        problems = validate_redaction_rules(self.rules)
        if problems:
            raise ValueError(problems[0])

    @classmethod
    def default(cls) -> RedactionPolicy:
        """Return the built-in policy."""
        return cls()

    def rule(self, rule_id: str) -> RedactionRule | None:
        """Return one rule by id."""
        return next((rule for rule in self.rules if rule.id == rule_id), None)

    def ids(self) -> tuple[str, ...]:
        """Return sorted rule identifiers."""
        return tuple(sorted(rule.id for rule in self.rules))

    def redact(self, text: str) -> RedactionResult:
        """Apply every rule and report the replaced spans."""
        return redact_text(text, self.rules, fallback=self.fallback)

    def preview(self, text: str, *, limit: int = 120) -> str:
        """Return a redacted, truncated preview safe for logging."""
        rendered = self.redact(text).text.replace("\n", " ")
        if len(rendered) <= limit:
            return rendered
        return f"{rendered[: max(0, limit - 1)]}…"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "rules": [rule.as_dict() for rule in self.rules],
            "fallback": self.fallback,
        }


@dataclass(frozen=True, slots=True)
class _Candidate:
    """One rule match before overlap resolution."""

    start: int
    end: int
    order: int
    rule: RedactionRule


def redact_text(
    text: str,
    rules: Iterable[RedactionRule] = DEFAULT_REDACTION_RULES,
    *,
    fallback: str = "[redacted]",
) -> RedactionResult:
    """Replace every non-overlapping match and return span metadata.

    Overlap resolution is deterministic: matches are ordered by start offset,
    then by declaration order of the rule, then by longer span. A match that
    overlaps an accepted span is dropped, so replacements never nest.
    """
    if not isinstance(text, str):
        raise ValueError("Redaction input must be text")
    if len(text) > MAX_SCAN_TEXT:
        raise ValueError(f"Redaction input exceeds {MAX_SCAN_TEXT} characters")
    candidates: list[_Candidate] = []
    for order, rule in enumerate(rules):
        for start, end in rule.matches(text):
            candidates.append(_Candidate(start=start, end=end, order=order, rule=rule))
    candidates.sort(key=lambda item: (item.start, item.order, -(item.end - item.start)))
    accepted: list[_Candidate] = []
    cursor = 0
    for candidate in candidates:
        if candidate.start < cursor:
            continue
        accepted.append(candidate)
        cursor = candidate.end
        if len(accepted) >= MAX_RULE_HITS:
            break
    pieces: list[str] = []
    spans: list[RedactionSpan] = []
    counts: dict[str, int] = {}
    position = 0
    for candidate in accepted:
        pieces.append(text[position : candidate.start])
        replacement = candidate.rule.replacement or fallback
        pieces.append(replacement)
        spans.append(
            RedactionSpan(
                start=candidate.start,
                end=candidate.end,
                rule_id=candidate.rule.id,
                replacement=replacement,
                original_length=candidate.end - candidate.start,
            )
        )
        counts[candidate.rule.id] = counts.get(candidate.rule.id, 0) + 1
        position = candidate.end
    pieces.append(text[position:])
    return RedactionResult(text="".join(pieces), spans=tuple(spans), counts=counts)


def redact_value(
    value: object,
    policy: RedactionPolicy | None = None,
    *,
    depth: int = 0,
) -> object:
    """Recursively redact every string inside a JSON-like value."""
    active = RedactionPolicy.default() if policy is None else policy
    if depth > 12:
        return active.fallback
    if isinstance(value, str):
        return active.redact(value).text
    if isinstance(value, Mapping):
        return {
            str(key): redact_value(item, active, depth=depth + 1) for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_value(item, active, depth=depth + 1) for item in value]
    return value


def redact_fields(
    fields: Mapping[str, object],
    policy: RedactionPolicy | None = None,
) -> dict[str, object]:
    """Redact a mapping and return a plain dictionary."""
    rendered = redact_value(dict(fields), policy)
    return rendered if isinstance(rendered, dict) else {}


def merge_policies(*policies: RedactionPolicy) -> RedactionPolicy:
    """Combine policies, keeping the first occurrence of each rule id."""
    seen: dict[str, RedactionRule] = {}
    fallback = "[redacted]"
    for policy in policies:
        fallback = policy.fallback
        for rule in policy.rules:
            seen.setdefault(rule.id, rule)
    return RedactionPolicy(rules=tuple(seen.values()), fallback=fallback)


def policy_from_rules(
    rules: Iterable[RedactionRule],
    *,
    fallback: str = "[redacted]",
) -> RedactionPolicy:
    """Build a policy from an iterable of rules."""
    return RedactionPolicy(rules=tuple(rules), fallback=fallback)


def validate_redaction_rules(rules: Iterable[RedactionRule]) -> tuple[str, ...]:
    """Return problems found in a rule collection (empty when valid)."""
    problems: list[str] = []
    seen: set[str] = set()
    for rule in rules:
        if rule.id in seen:
            problems.append(f"duplicate redaction rule id: {rule.id}")
        seen.add(rule.id)
    return tuple(sorted(problems))


def span_signature(result: RedactionResult) -> str:
    """Return a deterministic checksum of a redaction result."""
    return canonical_json(
        {
            "text": result.text,
            "spans": [span.as_dict() for span in result.spans],
        }
    )


@dataclass(frozen=True, slots=True)
class RedactionPreview:
    """A preview pairing the masked text with per-rule counts."""

    text: str
    counts: Mapping[str, int] = field(default_factory=dict)
    truncated: bool = False
    original_length: int = 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "text": self.text,
            "counts": dict(sorted(self.counts.items())),
            "truncated": self.truncated,
            "original_length": self.original_length,
        }


def make_preview(
    text: str,
    policy: RedactionPolicy | None = None,
    *,
    limit: int = 120,
) -> RedactionPreview:
    """Redact and truncate text into a log-safe preview."""
    active = RedactionPolicy.default() if policy is None else policy
    result = active.redact(text)
    rendered = result.text.replace("\n", " ")
    truncated = len(rendered) > limit
    if truncated:
        rendered = f"{rendered[: max(0, limit - 1)]}…"
    return RedactionPreview(
        text=rendered,
        counts=result.counts,
        truncated=truncated,
        original_length=len(text),
    )
