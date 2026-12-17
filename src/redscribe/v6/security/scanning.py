"""Secret detection rules and the deterministic scanner.

Detectors are declarative :class:`DetectionRule` values: a regular expression,
the capture group that holds the secret, a :class:`SecretKind` and a
:class:`Confidence`. Scanning never returns the matched secret itself, only a
masked preview and the span, so a finding is safe to log, store and ship to the
frontend.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from redscribe.v6.security.types import (
    MAX_SCAN_TEXT,
    Confidence,
    ScanFinding,
    ScanSummary,
    SecretKind,
    count_by,
    highest_confidence,
    line_of,
    mask_secret,
)

MAX_FINDINGS = 512
CONTEXT_WINDOW = 24


@dataclass(frozen=True, slots=True)
class DetectionRule:
    """A declarative secret detector."""

    id: str
    kind: SecretKind
    pattern: str
    confidence: Confidence = Confidence.MEDIUM
    description: str = ""
    secret_group: int = 0
    replacement: str = "[redacted]"
    _compiled: re.Pattern[str] | None = None

    def __post_init__(self) -> None:
        if not self.id or not re.match(r"^[a-z][a-z0-9_.-]*$", self.id):
            raise ValueError(f"Invalid detection rule id: {self.id}")
        object.__setattr__(self, "kind", SecretKind.parse(self.kind))
        object.__setattr__(self, "confidence", Confidence.parse(self.confidence))
        if self.secret_group < 0:
            raise ValueError("Secret group cannot be negative")
        if not self.replacement:
            raise ValueError("Detection replacement cannot be blank")
        try:
            compiled = re.compile(self.pattern)
        except re.error as error:
            raise ValueError(f"Invalid detection pattern for {self.id}: {error}") from error
        object.__setattr__(self, "_compiled", compiled)

    @property
    def regex(self) -> re.Pattern[str]:
        """Return the compiled pattern."""
        if self._compiled is None:  # pragma: no cover - guarded by __post_init__
            raise ValueError("Detection rule was not compiled")
        return self._compiled

    def matches(self, text: str) -> tuple[tuple[int, int], ...]:
        """Return secret spans produced by this rule over a text."""
        spans: list[tuple[int, int]] = []
        for match in self.regex.finditer(text):
            try:
                start, end = match.span(self.secret_group)
            except IndexError:
                start, end = match.span(0)
            if end > start:
                spans.append((start, end))
        return tuple(spans)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation (no compiled state)."""
        return {
            "id": self.id,
            "kind": self.kind.value,
            "pattern": self.pattern,
            "confidence": self.confidence.value,
            "description": self.description,
            "secret_group": self.secret_group,
            "replacement": self.replacement,
        }


DEFAULT_RULES: tuple[DetectionRule, ...] = (
    DetectionRule(
        id="aws.access_key",
        kind=SecretKind.API_KEY,
        pattern=r"\b((?:AKIA|ASIA)[0-9A-Z]{16})\b",
        confidence=Confidence.HIGH,
        description="AWS access key identifier",
        secret_group=1,
    ),
    DetectionRule(
        id="aws.secret_key",
        kind=SecretKind.API_KEY,
        pattern=(
            r"(?i)aws_?secret_?access_?key\s*[=:]\s*[\"']?"
            r"([A-Za-z0-9/+=]{40})"
        ),
        confidence=Confidence.HIGH,
        description="AWS secret access key assignment",
        secret_group=1,
    ),
    DetectionRule(
        id="github.token",
        kind=SecretKind.TOKEN,
        pattern=r"\b(gh[pousr]_[A-Za-z0-9]{36,255})\b",
        confidence=Confidence.HIGH,
        description="GitHub personal access or app token",
        secret_group=1,
    ),
    DetectionRule(
        id="slack.token",
        kind=SecretKind.TOKEN,
        pattern=r"\b(xox[abprs]-[A-Za-z0-9-]{10,250})\b",
        confidence=Confidence.HIGH,
        description="Slack bot, user or app token",
        secret_group=1,
    ),
    DetectionRule(
        id="stripe.secret_key",
        kind=SecretKind.API_KEY,
        pattern=r"\b(sk_(?:live|test)_[A-Za-z0-9]{16,247})\b",
        confidence=Confidence.HIGH,
        description="Stripe secret API key",
        secret_group=1,
    ),
    DetectionRule(
        id="private_key.block",
        kind=SecretKind.PRIVATE_KEY,
        pattern=(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
        confidence=Confidence.HIGH,
        description="PEM private key header",
    ),
    DetectionRule(
        id="jwt.compact",
        kind=SecretKind.JWT,
        pattern=(r"\b(eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})"),
        confidence=Confidence.HIGH,
        description="Compact JSON Web Token",
        secret_group=1,
    ),
    DetectionRule(
        id="password.assignment",
        kind=SecretKind.PASSWORD,
        pattern=(
            r"(?i)(?:password|passwd|pwd)\s*[=:]\s*[\"']?"
            r"([^\s\"'<>]{8,128})"
        ),
        confidence=Confidence.MEDIUM,
        description="Password assignment with a literal value",
        secret_group=1,
    ),
    DetectionRule(
        id="generic.api_key",
        kind=SecretKind.API_KEY,
        pattern=(
            r"(?i)(?:api[_-]?key|apikey|access[_-]?token)"
            r"\s*[=:]\s*[\"']?([A-Za-z0-9_\-]{16,128})"
        ),
        confidence=Confidence.MEDIUM,
        description="Generic API key assignment",
        secret_group=1,
    ),
    DetectionRule(
        id="bearer.token",
        kind=SecretKind.TOKEN,
        pattern=r"(?i)\bbearer\s+([A-Za-z0-9._~+/=-]{12,512})",
        confidence=Confidence.MEDIUM,
        description="Authorization bearer token",
        secret_group=1,
    ),
    DetectionRule(
        id="recovery.code",
        kind=SecretKind.RECOVERY_CODE,
        pattern=r"\b([A-Z2-9]{4}(?:-[A-Z2-9]{4}){3})\b",
        confidence=Confidence.LOW,
        description="Grouped single-use recovery code",
        secret_group=1,
    ),
)

HIGH_ENTROPY_MIN_LENGTH = 24


def shannon_entropy(text: str) -> float:
    """Return the Shannon entropy in bits per character."""
    if not text:
        return 0.0
    counts: dict[str, int] = {}
    for char in text:
        counts[char] = counts.get(char, 0) + 1
    total = len(text)
    return -sum((count / total) * math.log2(count / total) for count in counts.values())


def looks_high_entropy(text: str) -> bool:
    """Return whether text resembles a random secret.

    Requires a minimum length, a mix of at least three character classes and an
    entropy above 3.5 bits per character. The heuristic intentionally stays
    conservative to avoid flagging prose or identifiers.
    """
    if len(text) < HIGH_ENTROPY_MIN_LENGTH or len(text) > 512:
        return False
    classes = sum(
        (
            any(char.islower() for char in text),
            any(char.isupper() for char in text),
            any(char.isdigit() for char in text),
            any(not char.isalnum() for char in text),
        )
    )
    return classes >= 3 and shannon_entropy(text) >= 3.5


def high_entropy_candidates(
    text: str,
    *,
    minimum: int = HIGH_ENTROPY_MIN_LENGTH,
) -> tuple[tuple[int, int], ...]:
    """Return spans of long alphanumeric runs that look random."""
    spans: list[tuple[int, int]] = []
    for match in re.finditer(rf"[A-Za-z0-9_+/=-]{{{minimum},512}}", text):
        candidate = match.group(0)
        if looks_high_entropy(candidate):
            spans.append(match.span())
    return tuple(spans)


def scan_secrets(
    text: str,
    rules: Iterable[DetectionRule] = DEFAULT_RULES,
    *,
    include_entropy: bool = True,
    limit: int = MAX_FINDINGS,
) -> tuple[ScanFinding, ...]:
    """Scan text and return non-overlapping findings in document order.

    Overlapping detectors are resolved deterministically: the finding with the
    stronger confidence wins, then the longer span, then the lower rule id.
    """
    if not isinstance(text, str):
        raise ValueError("Scan input must be text")
    if len(text) > MAX_SCAN_TEXT:
        raise ValueError(f"Scan input exceeds {MAX_SCAN_TEXT} characters")
    if limit < 1:
        raise ValueError("Finding limit must be positive")
    candidates: list[ScanFinding] = []
    for rule in rules:
        for start, end in rule.matches(text):
            candidates.append(
                ScanFinding(
                    rule_id=rule.id,
                    kind=rule.kind,
                    confidence=rule.confidence,
                    start=start,
                    end=end,
                    line=line_of(text, start),
                    preview=mask_secret(text[start:end]),
                )
            )
    if include_entropy:
        for index, (start, end) in enumerate(high_entropy_candidates(text)):
            candidates.append(
                ScanFinding(
                    rule_id=f"entropy.run.{index + 1}",
                    kind=SecretKind.HIGH_ENTROPY,
                    confidence=Confidence.LOW,
                    start=start,
                    end=end,
                    line=line_of(text, start),
                    preview=mask_secret(text[start:end]),
                )
            )
    ordered = sorted(
        candidates,
        key=lambda item: (-item.confidence.rank, -(item.end - item.start), item.rule_id),
    )
    accepted: list[ScanFinding] = []
    for candidate in ordered:
        if any(candidate.overlaps(existing) for existing in accepted):
            continue
        accepted.append(candidate)
        if len(accepted) >= limit:
            break
    return tuple(sorted(accepted, key=lambda item: (item.start, item.end, item.rule_id)))


def summarize_findings(findings: Iterable[ScanFinding]) -> ScanSummary:
    """Aggregate findings into a deterministic summary."""
    entries = tuple(findings)
    return ScanSummary(
        total=len(entries),
        by_kind=count_by(finding.kind.value for finding in entries),
        by_confidence=count_by(finding.confidence.value for finding in entries),
        highest=highest_confidence(finding.confidence for finding in entries),
    )


def contains_secret(
    text: str,
    rules: Iterable[DetectionRule] = DEFAULT_RULES,
) -> bool:
    """Return whether text contains any medium-or-higher confidence secret."""
    return any(
        finding.confidence.rank >= Confidence.MEDIUM.rank
        for finding in scan_secrets(text, rules, include_entropy=False)
    )


def redact_preview(
    text: str,
    findings: Iterable[ScanFinding],
    *,
    limit: int = 120,
) -> str:
    """Render a short preview with every finding masked.

    The function rebuilds the text around the spans so the raw secret never
    reaches the output, then truncates on a character boundary.
    """
    spans = sorted(findings, key=lambda item: item.start)
    pieces: list[str] = []
    cursor = 0
    for finding in spans:
        if finding.start < cursor:
            continue
        pieces.append(text[cursor : finding.start])
        pieces.append("[redacted]")
        cursor = finding.end
    pieces.append(text[cursor:])
    rendered = "".join(pieces).replace("\n", " ")
    if len(rendered) <= limit:
        return rendered
    return f"{rendered[: max(0, limit - 1)]}…"


def rule_ids(rules: Iterable[DetectionRule]) -> tuple[str, ...]:
    """Return sorted rule identifiers."""
    return tuple(sorted(rule.id for rule in rules))


def rules_by_kind(
    rules: Iterable[DetectionRule],
) -> Mapping[SecretKind, tuple[DetectionRule, ...]]:
    """Group rules by secret kind."""
    grouped: dict[SecretKind, list[DetectionRule]] = {}
    for rule in rules:
        grouped.setdefault(rule.kind, []).append(rule)
    return {
        kind: tuple(group)
        for kind, group in sorted(grouped.items(), key=lambda pair: pair[0].value)
    }


def validate_rules(
    rules: Iterable[DetectionRule],
) -> tuple[str, ...]:
    """Return problems found in a rule collection (empty when valid)."""
    problems: list[str] = []
    seen: set[str] = set()
    for rule in rules:
        if rule.id in seen:
            problems.append(f"duplicate rule id: {rule.id}")
        seen.add(rule.id)
    return tuple(sorted(problems))
