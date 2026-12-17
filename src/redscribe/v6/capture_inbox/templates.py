"""Declarative note templates that expand inbox items into drafts.

A template is pure data: a title pattern, tag patterns and labelled sections
whose fields name values from the item (its text, its kind, or a metadata key
produced by the parsers). Expansion substitutes ``{placeholders}`` from that
value map only -- there is no expression language, no attribute access and no
code execution, so a template can never reach outside the item it renders.

Built-in templates exist for every capture kind, and the registry lets the
service add or replace templates at runtime.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from redscribe.v6.capture_inbox.parsers import parse_credential_line
from redscribe.v6.capture_inbox.types import (
    MAX_TITLE_LENGTH,
    CaptureItem,
    CaptureKind,
    ExpansionResult,
    NoteDraft,
    NoteTemplate,
    TemplateSection,
    ValidationIssue,
    normalize_tag,
    truncate_text,
)

ISSUE_UNKNOWN_PLACEHOLDER = "unknown_placeholder"
ISSUE_INVALID_TAG = "invalid_tag"
ISSUE_MISSING_FIELD = "missing_field"
ISSUE_KIND_MISMATCH = "kind_mismatch"
ISSUE_EMPTY_DRAFT = "empty_draft"

_PLACEHOLDER = re.compile(r"\{([a-z0-9_.]+)\}")

BUILTIN_TEMPLATES: tuple[NoteTemplate, ...] = (
    NoteTemplate(
        id="url.note",
        name="URL note",
        kind=CaptureKind.URL,
        title="URL: {host}",
        tags=("capture", "url", "host:{host}"),
        sections=(
            TemplateSection("Target", "url", required=True),
            TemplateSection("Scheme", "scheme"),
            TemplateSection("Host", "host"),
            TemplateSection("Port", "port"),
            TemplateSection("Path", "path"),
            TemplateSection("Query", "query"),
            TemplateSection("Fragment", "fragment"),
        ),
        description="Record a captured URL with its decomposed parts.",
    ),
    NoteTemplate(
        id="flag.note",
        name="Flag note",
        kind=CaptureKind.FLAG,
        title="Flag: {prefix}",
        tags=("capture", "flag", "ctf"),
        sections=(
            TemplateSection("Flag", "text", required=True),
            TemplateSection("Prefix", "prefix"),
            TemplateSection("Body", "body"),
            TemplateSection("Valid", "valid"),
            TemplateSection("Issue", "issue"),
        ),
        description="Record a CTF flag token and its validation outcome.",
    ),
    NoteTemplate(
        id="hash.note",
        name="Hash note",
        kind=CaptureKind.HASH,
        title="Hash: {algorithm} {short}",
        tags=("capture", "hash", "{algorithm}"),
        sections=(
            TemplateSection("Digest", "value", required=True),
            TemplateSection("Algorithm", "algorithm"),
            TemplateSection("Short", "short"),
        ),
        description="Record a hex digest with its inferred algorithm.",
    ),
    NoteTemplate(
        id="ip.note",
        name="IP note",
        kind=CaptureKind.IP,
        title="IP: {address}",
        tags=("capture", "ip", "scope:{scope}"),
        sections=(
            TemplateSection("Address", "address", required=True),
            TemplateSection("Version", "version"),
            TemplateSection("Scope", "scope"),
        ),
        description="Record an addressed host and its scope classification.",
    ),
    NoteTemplate(
        id="code.note",
        name="Code note",
        kind=CaptureKind.CODE,
        title="Snippet: {language}",
        tags=("capture", "code"),
        sections=(
            TemplateSection("Code", "text", required=True),
            TemplateSection("Language", "language"),
            TemplateSection("Lines", "lines"),
        ),
        description="Record a captured code block with its language.",
    ),
    NoteTemplate(
        id="credential.note",
        name="Credential note",
        kind=CaptureKind.CREDENTIAL,
        title="Credential: {identity}",
        tags=("capture", "credential"),
        sections=(
            TemplateSection("Identity", "identity"),
            TemplateSection("Secret", "secret_display", required=True),
            TemplateSection("Source", "source"),
        ),
        description="Record a credential pair with its secret masked by default.",
    ),
    NoteTemplate(
        id="note.default",
        name="Free note",
        kind=CaptureKind.NOTE,
        title="{preview}",
        tags=("capture", "note"),
        sections=(TemplateSection("Note", "text", required=True),),
        description="Record free text as a plain note.",
    ),
)

DEFAULT_TEMPLATE_IDS: Mapping[CaptureKind, str] = {
    CaptureKind.URL: "url.note",
    CaptureKind.FLAG: "flag.note",
    CaptureKind.HASH: "hash.note",
    CaptureKind.IP: "ip.note",
    CaptureKind.CODE: "code.note",
    CaptureKind.CREDENTIAL: "credential.note",
    CaptureKind.NOTE: "note.default",
}


def template_values(item: CaptureItem) -> dict[str, str]:
    """Build the placeholder value map for one item."""
    values: dict[str, str] = {
        "id": item.id,
        "kind": item.kind.value,
        "state": item.state.value,
        "source": item.source,
        "confidence": f"{item.confidence:.2f}",
        "preview": item.preview(160),
        "text": item.text,
        "tags": ", ".join(item.tags),
        "fingerprint": item.fingerprint,
        "fingerprint.short": item.fingerprint[:12],
        "secret_display": item.metadata.get("masked", "***"),
    }
    values.update(dict(item.metadata.items()))
    if not values.get("identity"):
        values["identity"] = "unknown"
    return values


def render_pattern(
    pattern: str,
    values: Mapping[str, str],
) -> tuple[str, tuple[ValidationIssue, ...]]:
    """Substitute placeholders from a closed value map.

    Unknown placeholders render as an empty string and produce an issue, so a
    draft is never emitted with unresolved braces.
    """
    issues: list[ValidationIssue] = []

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in values:
            return values[name]
        issues.append(
            ValidationIssue(
                code=ISSUE_UNKNOWN_PLACEHOLDER,
                message=f"Unknown placeholder: {name}",
                path=name,
            )
        )
        return ""

    rendered = _PLACEHOLDER.sub(replace, pattern)
    return rendered, tuple(issues)


def expand(
    template: NoteTemplate,
    item: CaptureItem,
    *,
    include_secret: bool = False,
) -> ExpansionResult:
    """Expand a template over an item into a validated note draft."""
    if not template.applies_to(item.kind):
        return ExpansionResult(
            issues=(
                ValidationIssue(
                    code=ISSUE_KIND_MISMATCH,
                    message=f"Template {template.id} does not apply to {item.kind.value}",
                    path="kind",
                ),
            )
        )
    values = template_values(item)
    if include_secret and item.kind is CaptureKind.CREDENTIAL:
        pairs = parse_credential_line(item.text)
        if pairs:
            values["secret_display"] = pairs[0].reveal()
    title, title_issues = render_pattern(template.title, values)
    issues: list[ValidationIssue] = list(title_issues)
    tags: list[str] = []
    for pattern in template.tags:
        rendered, tag_issues = render_pattern(pattern, values)
        issues.extend(tag_issues)
        try:
            tags.append(normalize_tag(rendered))
        except ValueError as error:
            issues.append(ValidationIssue(code=ISSUE_INVALID_TAG, message=str(error), path=pattern))
    blocks: list[str] = []
    for section in template.sections:
        value = values.get(section.field, "")
        if not value:
            if section.required:
                issues.append(
                    ValidationIssue(
                        code=ISSUE_MISSING_FIELD,
                        message=f"Missing template field: {section.field}",
                        path=section.field,
                    )
                )
            continue
        blocks.append(f"## {section.label}\n\n{value}")
    if not blocks:
        issues.append(
            ValidationIssue(
                code=ISSUE_EMPTY_DRAFT,
                message="Template produced an empty body",
                path="body",
            )
        )
    if issues:
        return ExpansionResult(draft=None, issues=tuple(issues))
    working_title = truncate_text(title.strip(), MAX_TITLE_LENGTH) or item.preview()
    draft = NoteDraft(
        title=working_title,
        body="\n\n".join(blocks),
        tags=tuple(tags),
        kind=item.kind,
        template_id=template.id,
    )
    return ExpansionResult(draft=draft)


def template_from_payload(raw: Mapping[str, Any]) -> NoteTemplate:
    """Build a template from a decoded API payload."""
    if not isinstance(raw, Mapping):
        raise ValueError("Template payload must be a mapping")
    sections_raw = raw.get("sections", ())
    if isinstance(sections_raw, (str, bytes)) or not isinstance(sections_raw, Iterable):
        raise ValueError("Template sections must be a sequence")
    sections: list[TemplateSection] = []
    for entry in sections_raw:
        if not isinstance(entry, Mapping):
            raise ValueError("Template section must be a mapping")
        sections.append(
            TemplateSection(
                label=str(entry.get("label", "")),
                field=str(entry.get("field", "")),
                required=bool(entry.get("required", False)),
            )
        )
    kind_raw = raw.get("kind")
    return NoteTemplate(
        id=str(raw.get("id", "")),
        name=str(raw.get("name", "")),
        kind=None if kind_raw is None else CaptureKind.parse(str(kind_raw)),
        title=str(raw.get("title", "")),
        tags=tuple(str(tag) for tag in raw.get("tags", ())),
        sections=tuple(sections),
        description=str(raw.get("description", "")),
    )


class TemplateRegistry:
    """An ordered, validated collection of note templates."""

    def __init__(self, templates: Iterable[NoteTemplate] = ()) -> None:
        self._templates: dict[str, NoteTemplate] = {}
        for template in templates:
            self._templates[template.id] = template

    @classmethod
    def builtin(cls) -> TemplateRegistry:
        """Return a registry seeded with every built-in template."""
        return cls(BUILTIN_TEMPLATES)

    def __len__(self) -> int:
        """Return the number of registered templates."""
        return len(self._templates)

    def register(self, template: NoteTemplate, *, replace: bool = False) -> NoteTemplate:
        """Register a template, refusing silent replacement by default."""
        if not isinstance(template, NoteTemplate):
            raise ValueError("Template must be a NoteTemplate")
        if template.id in self._templates and not replace:
            raise ValueError(f"Template already registered: {template.id}")
        self._templates[template.id] = template
        return template

    def get(self, template_id: str) -> NoteTemplate | None:
        """Return a template by id."""
        return self._templates.get(template_id)

    def require(self, template_id: str) -> NoteTemplate:
        """Return a template by id or raise ``KeyError``."""
        template = self.get(template_id)
        if template is None:
            raise KeyError(f"Unknown template: {template_id}")
        return template

    def all(self) -> tuple[NoteTemplate, ...]:
        """Return every template sorted by id."""
        return tuple(self._templates[key] for key in sorted(self._templates))

    def ids(self) -> tuple[str, ...]:
        """Return every template id sorted."""
        return tuple(sorted(self._templates))

    def for_kind(self, kind: CaptureKind | str) -> tuple[NoteTemplate, ...]:
        """Return every template applicable to a kind, sorted by id."""
        resolved = CaptureKind.parse(kind)
        return tuple(template for template in self.all() if template.applies_to(resolved))

    def default_for(self, kind: CaptureKind | str) -> NoteTemplate | None:
        """Return the preferred template for a kind, if any."""
        resolved = CaptureKind.parse(kind)
        preferred = DEFAULT_TEMPLATE_IDS.get(resolved)
        if preferred is not None and preferred in self._templates:
            return self._templates[preferred]
        candidates = self.for_kind(resolved)
        return candidates[0] if candidates else None

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Validate every registered template's placeholders and tags."""
        issues: list[ValidationIssue] = []
        known = {
            "id",
            "kind",
            "state",
            "source",
            "confidence",
            "preview",
            "text",
            "tags",
            "fingerprint",
            "fingerprint.short",
            "secret_display",
            "identity",
            "url",
            "scheme",
            "host",
            "port",
            "path",
            "query",
            "fragment",
            "prefix",
            "body",
            "valid",
            "issue",
            "algorithm",
            "value",
            "short",
            "address",
            "version",
            "scope",
            "language",
            "lines",
            "fenced",
            "closed",
            "masked",
            "secret_length",
        }
        for template in self.all():
            for name in sorted(template.placeholders()):
                if name not in known:
                    issues.append(
                        ValidationIssue(
                            code=ISSUE_UNKNOWN_PLACEHOLDER,
                            message=f"Unknown placeholder: {name}",
                            path=f"{template.id}.{name}",
                        )
                    )
            for pattern in template.tags:
                rendered = _PLACEHOLDER.sub("x", pattern)
                try:
                    normalize_tag(rendered)
                except ValueError as error:
                    issues.append(
                        ValidationIssue(
                            code=ISSUE_INVALID_TAG,
                            message=str(error),
                            path=f"{template.id}.tags",
                        )
                    )
        return tuple(issues)

    def snapshot(self) -> tuple[dict[str, object], ...]:
        """Return every template as JSON-safe data."""
        return tuple(template.as_dict() for template in self.all())

    def restore(self, payload: Iterable[Mapping[str, Any]]) -> None:
        """Replace the registry contents from decoded data."""
        templates = [template_from_payload(entry) for entry in payload]
        self._templates = {template.id: template for template in templates}
