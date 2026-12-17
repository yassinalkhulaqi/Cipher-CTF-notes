"""Release notes: structured sections, validated links and markdown output.

Release notes are data first and markdown second. Entries carry a summary, an
optional ticket and secure links; sections are canonical and rendered in a
fixed order. Rendering is pure, so the same notes always produce byte-identical
markdown on every platform.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.release.types import (
    MAX_ENTRIES,
    MAX_LINKS,
    MAX_TITLE_LENGTH,
    RELEASE_SECTIONS,
    VERSION_PATTERN,
    ReleaseSection,
    is_semantic_version,
    require_int,
    require_text,
    title_case,
)

MAX_SUMMARY_LENGTH = 280
MAX_URL_LENGTH = 500
TICKET_PATTERN_TEXT = "ticket references use PROJECT-123 form"


def _is_ticket(value: str) -> bool:
    """Return whether text looks like a tracker ticket such as RS-123."""
    if not value or "-" not in value:
        return False
    prefix, _, number = value.partition("-")
    return prefix.isupper() and prefix.isalnum() and number.isdigit()


def parse_version(value: str) -> tuple[int, int, int, str]:
    """Parse a semantic version into numeric parts and a prerelease tag."""
    match = VERSION_PATTERN.match(value.strip()) if isinstance(value, str) else None
    if match is None:
        raise ValueError(f"Invalid semantic version: {value}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3)), match.group(4) or ""


def compare_versions(left: str, right: str) -> int:
    """Compare two semantic versions, returning -1, 0 or 1."""
    left_parts = parse_version(left)
    right_parts = parse_version(right)
    for lhs, rhs in zip(left_parts[:3], right_parts[:3], strict=True):
        if lhs != rhs:
            return -1 if lhs < rhs else 1
    left_pre, right_pre = left_parts[3], right_parts[3]
    if left_pre == right_pre:
        return 0
    if not left_pre:
        return 1
    if not right_pre:
        return -1
    return -1 if left_pre < right_pre else 1


@dataclass(frozen=True, slots=True)
class ReleaseLink:
    """A labelled, secure link inside a release entry."""

    label: str
    url: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "label", require_text(self.label, "link label", MAX_TITLE_LENGTH))
        url = require_text(self.url, "link url", MAX_URL_LENGTH)
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError(f"Release links must be absolute https URLs: {url}")
        if any(ch.isspace() for ch in url):
            raise ValueError("Release link URLs cannot contain whitespace")
        object.__setattr__(self, "url", url)

    @property
    def host(self) -> str:
        """Return the link host."""
        return urlparse(self.url).netloc

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"label": self.label, "url": self.url}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ReleaseLink:
        """Build a link from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Release link payload must be a mapping")
        return cls(label=str(raw.get("label", "")), url=str(raw.get("url", "")))


@dataclass(frozen=True, slots=True)
class ReleaseEntry:
    """One bullet of a release note section."""

    summary: str
    links: tuple[ReleaseLink, ...] = ()
    ticket: str = ""
    breaking: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "summary",
            require_text(self.summary, "entry summary", MAX_SUMMARY_LENGTH),
        )
        links = tuple(self.links)
        if len(links) > MAX_LINKS:
            raise ValueError(f"An entry supports at most {MAX_LINKS} links")
        for link in links:
            if not isinstance(link, ReleaseLink):
                raise ValueError("Entry links must be ReleaseLink values")
        if len({link.url for link in links}) != len(links):
            raise ValueError("Entry links must be unique by URL")
        object.__setattr__(self, "links", links)
        if self.ticket:
            ticket = require_text(self.ticket, "entry ticket", 32).upper()
            if not _is_ticket(ticket):
                raise ValueError(f"Invalid ticket reference ({TICKET_PATTERN_TEXT}): {ticket}")
            object.__setattr__(self, "ticket", ticket)
        if not isinstance(self.breaking, bool):
            raise ValueError("entry breaking must be a boolean")

    def render_line(self) -> str:
        """Render the entry as one deterministic markdown bullet."""
        prefix = "- **Breaking:** " if self.breaking else "- "
        parts = [f"{prefix}{self.summary}"]
        if self.ticket:
            parts.append(f" ({self.ticket})")
        for link in self.links:
            parts.append(f" [{link.label}]({link.url})")
        return "".join(parts)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "summary": self.summary,
            "links": [link.as_dict() for link in self.links],
            "ticket": self.ticket,
            "breaking": self.breaking,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ReleaseEntry:
        """Build an entry from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Release entry payload must be a mapping")
        links = raw.get("links", ())
        if isinstance(links, (str, bytes)) or not isinstance(links, Iterable):
            raise ValueError("Entry links must be a sequence")
        return cls(
            summary=str(raw.get("summary", "")),
            links=tuple(
                ReleaseLink.from_dict(entry) for entry in links if isinstance(entry, Mapping)
            ),
            ticket=str(raw.get("ticket", "")),
            breaking=bool(raw.get("breaking", False)),
        )


@dataclass(frozen=True, slots=True)
class SectionNotes:
    """A canonical section with at least one entry."""

    section: ReleaseSection
    entries: tuple[ReleaseEntry, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "section", ReleaseSection.parse(self.section))
        entries = tuple(self.entries)
        if not entries:
            raise ValueError("A release section needs at least one entry")
        if len(entries) > MAX_ENTRIES:
            raise ValueError(f"A section supports at most {MAX_ENTRIES} entries")
        for entry in entries:
            if not isinstance(entry, ReleaseEntry):
                raise ValueError("Section entries must be ReleaseEntry values")
        object.__setattr__(self, "entries", entries)

    @property
    def count(self) -> int:
        """Return the number of entries."""
        return len(self.entries)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "section": self.section.value,
            "entries": [entry.as_dict() for entry in self.entries],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SectionNotes:
        """Build a section from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Release section payload must be a mapping")
        entries = raw.get("entries", ())
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Iterable):
            raise ValueError("Section entries must be a sequence")
        return cls(
            section=ReleaseSection.parse(str(raw.get("section", ""))),
            entries=tuple(
                ReleaseEntry.from_dict(entry) for entry in entries if isinstance(entry, Mapping)
            ),
        )


@dataclass(frozen=True, slots=True)
class ReleaseNotes:
    """A complete, validated release note document."""

    version: str
    sections: tuple[SectionNotes, ...]
    title: str = ""
    summary: str = ""

    def __post_init__(self) -> None:
        version = require_text(self.version, "release version", 32)
        if not is_semantic_version(version):
            raise ValueError(f"Invalid semantic version: {version}")
        object.__setattr__(self, "version", version)
        sections = tuple(self.sections)
        if not sections:
            raise ValueError("Release notes need at least one section")
        for section in sections:
            if not isinstance(section, SectionNotes):
                raise ValueError("Sections must be SectionNotes values")
        if len({section.section for section in sections}) != len(sections):
            raise ValueError("Release sections must be unique")
        ordered = tuple(sorted(sections, key=lambda item: item.section.position))
        total = sum(section.count for section in ordered)
        if total > MAX_ENTRIES:
            raise ValueError(f"Release notes support at most {MAX_ENTRIES} entries")
        object.__setattr__(self, "sections", ordered)
        tooltip = self.title or f"Release {version}"
        object.__setattr__(self, "title", require_text(tooltip, "release title", MAX_TITLE_LENGTH))
        if self.summary:
            object.__setattr__(
                self,
                "summary",
                require_text(self.summary, "release summary", MAX_SUMMARY_LENGTH * 2),
            )

    @property
    def entry_count(self) -> int:
        """Return the total number of entries."""
        return sum(section.count for section in self.sections)

    @property
    def breaking_count(self) -> int:
        """Return the number of breaking entries."""
        return sum(1 for section in self.sections for entry in section.entries if entry.breaking)

    def section(self, section: ReleaseSection | str) -> SectionNotes | None:
        """Return one section by kind."""
        resolved = ReleaseSection.parse(section)
        return next(
            (item for item in self.sections if item.section is resolved),
            None,
        )

    def entries(self, section: ReleaseSection | str) -> tuple[ReleaseEntry, ...]:
        """Return entries of one section, or an empty tuple."""
        found = self.section(section)
        return () if found is None else found.entries

    def counts(self) -> dict[str, int]:
        """Return entry counts per section."""
        return {section.section.value: section.count for section in self.sections}

    def breaking_entries(self) -> tuple[ReleaseEntry, ...]:
        """Return every breaking entry in section order."""
        return tuple(
            entry for section in self.sections for entry in section.entries if entry.breaking
        )

    def links(self) -> tuple[ReleaseLink, ...]:
        """Return every distinct link in document order."""
        seen: dict[str, ReleaseLink] = {}
        for section in self.sections:
            for entry in section.entries:
                for link in entry.links:
                    seen.setdefault(link.url, link)
        return tuple(seen.values())

    def tickets(self) -> tuple[str, ...]:
        """Return referenced tickets in document order."""
        seen: dict[str, None] = {}
        for section in self.sections:
            for entry in section.entries:
                if entry.ticket:
                    seen.setdefault(entry.ticket, None)
        return tuple(seen)

    def render_markdown(self) -> str:
        """Render the notes as deterministic markdown."""
        lines: list[str] = [f"# {self.title}", ""]
        if self.summary:
            lines.extend([self.summary, ""])
        lines.extend([f"## {self.version}", ""])
        for section in self.sections:
            lines.extend([f"### {section.section.heading}", ""])
            lines.extend(entry.render_line() for entry in section.entries)
            lines.append("")
        return "\n".join(lines).rstrip("\n") + "\n"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "version": self.version,
            "title": self.title,
            "summary": self.summary,
            "sections": [section.as_dict() for section in self.sections],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ReleaseNotes:
        """Build notes from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Release notes payload must be a mapping")
        sections = raw.get("sections", ())
        if isinstance(sections, (str, bytes)) or not isinstance(sections, Iterable):
            raise ValueError("Release sections must be a sequence")
        return cls(
            version=str(raw.get("version", "")),
            title=str(raw.get("title", "")),
            summary=str(raw.get("summary", "")),
            sections=tuple(
                SectionNotes.from_dict(entry) for entry in sections if isinstance(entry, Mapping)
            ),
        )


def validate_release_notes(notes: ReleaseNotes) -> tuple[ValidationIssue, ...]:
    """Check document-level invariants beyond construction."""
    issues: list[ValidationIssue] = []
    seen: dict[str, int] = {}
    for section in notes.sections:
        for entry in section.entries:
            key = entry.summary.casefold()
            seen[key] = seen.get(key, 0) + 1
    for summary, count in sorted(seen.items()):
        if count > 1:
            issues.append(
                ValidationIssue(
                    code="release.notes.duplicate_entry",
                    message=f"Entry summary is repeated {count} times",
                    path=f"entries.{summary}",
                )
            )
    if not notes.section(ReleaseSection.ADDED):
        issues.append(
            ValidationIssue(
                code="release.notes.missing_added",
                message="Release notes should describe at least one addition",
                path="sections",
            )
        )
    for link in notes.links():
        if not link.url.startswith("https://"):
            issues.append(
                ValidationIssue(
                    code="release.notes.insecure_link",
                    message=f"Link is not secure: {link.url}",
                    path=f"links.{link.label}",
                )
            )
    return tuple(issues)


def render_release_notes(notes: ReleaseNotes) -> str:
    """Render notes as markdown (module-level convenience)."""
    return notes.render_markdown()


def section_label(section: ReleaseSection | str) -> str:
    """Return the display title of a section."""
    return ReleaseSection.parse(section).heading


def group_entries_by_ticket(
    notes: ReleaseNotes,
) -> dict[str, tuple[ReleaseEntry, ...]]:
    """Group entries by ticket, with unticketed entries under an empty key."""
    groups: dict[str, list[ReleaseEntry]] = {}
    for section in notes.sections:
        for entry in section.entries:
            groups.setdefault(entry.ticket, []).append(entry)
    return {key: tuple(value) for key, value in sorted(groups.items())}


DEFAULT_NOTES: ReleaseNotes = ReleaseNotes(
    version="6.0.0",
    title="RedScribe 6.0",
    summary="The v6 platform: one local-first notebook for every engagement.",
    sections=(
        SectionNotes(
            section=ReleaseSection.ADDED,
            entries=(
                ReleaseEntry(
                    summary="Release polish layer with error catalog and budgets",
                    ticket="RS-601",
                ),
                ReleaseEntry(
                    summary="Onboarding tours, empty states and skeleton previews",
                    ticket="RS-602",
                ),
                ReleaseEntry(
                    summary="Feature flags with deterministic rollout buckets",
                    ticket="RS-603",
                ),
            ),
        ),
        SectionNotes(
            section=ReleaseSection.CHANGED,
            entries=(
                ReleaseEntry(
                    summary="API envelopes now carry a stable request id",
                    ticket="RS-610",
                ),
            ),
        ),
        SectionNotes(
            section=ReleaseSection.FIXED,
            entries=(
                ReleaseEntry(
                    summary="Skeletons no longer collapse on narrow viewports",
                    ticket="RS-620",
                ),
            ),
        ),
        SectionNotes(
            section=ReleaseSection.SECURITY,
            entries=(
                ReleaseEntry(
                    summary="Release links are restricted to https",
                    ticket="RS-630",
                ),
            ),
        ),
    ),
)


def section_titles(notes: ReleaseNotes) -> tuple[str, ...]:
    """Return rendered section headings in document order."""
    return tuple(section.section.heading for section in notes.sections)


def format_counts(notes: ReleaseNotes) -> str:
    """Render per-section counts as a compact line."""
    return ", ".join(f"{title_case(name)}: {count}" for name, count in notes.counts().items())


def require_entries(entries: Iterable[ReleaseEntry]) -> tuple[ReleaseEntry, ...]:
    """Freeze entries into a tuple, requiring at least one."""
    frozen = tuple(entries)
    if not frozen:
        raise ValueError("At least one entry is required")
    return frozen


def version_sort_key(notes: ReleaseNotes) -> tuple[int, int, int, str]:
    """Return a sortable key for a release document."""
    major, minor, patch, prerelease = parse_version(notes.version)
    return (major, minor, patch, prerelease)


def sort_releases(
    notes: Iterable[ReleaseNotes], *, newest_first: bool = True
) -> tuple[ReleaseNotes, ...]:
    """Sort releases by semantic version."""
    ordered = sorted(notes, key=version_sort_key, reverse=newest_first)
    return tuple(ordered)


def ensure_sections(notes: ReleaseNotes) -> int:
    """Return how many canonical sections are present."""
    present = {section.section for section in notes.sections}
    counted = require_int(len(present), "section count", minimum=0)
    return sum(1 for section in RELEASE_SECTIONS if section in present) or counted * 0
