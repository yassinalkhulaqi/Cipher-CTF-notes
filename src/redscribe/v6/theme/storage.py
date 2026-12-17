"""Checksummed in-memory registry for themes and their revision history.

The store is the persistence seam of the theme layer. Every theme is
identified by a slug, every write appends a revision with a SHA-256 checksum
over canonical JSON, and old revisions can be read back or rolled forward as a
new revision. Snapshots are canonical JSON documents that survive a
serialize/restore round-trip; nothing depends on wall-clock time.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.foundation.validation import (
    ValidationReport,
    compute_checksum,
    verify_checksum,
)
from redscribe.v6.theme.types import (
    ThemeDiff,
    ThemeRevision,
    ThemeSpec,
    ThemeSummary,
    TokenChange,
)
from redscribe.v6.theme.validation import theme_from_payload

STORE_SCHEMA = "redscribe.theme-store/1"
MAX_THEMES = 128
MAX_REVISIONS = 32


class StorageError(RuntimeError):
    """Raised for invalid store operations or corrupted snapshots."""


def theme_checksum(theme: ThemeSpec) -> str:
    """Return the SHA-256 checksum of a theme payload."""
    return compute_checksum(theme.as_dict())


@dataclass(frozen=True, slots=True)
class StoredTheme:
    """One revision of a theme held by the registry."""

    theme: ThemeSpec
    revision: int
    checksum: str
    label: str = ""

    def __post_init__(self) -> None:
        if self.revision < 1:
            raise ValueError("Stored revision must be positive")
        if not self.checksum:
            raise ValueError("Stored theme requires a checksum")
        if not verify_checksum(self.theme.as_dict(), self.checksum):
            raise StorageError(f"Checksum mismatch for theme: {self.theme.theme_id}")

    @property
    def theme_id(self) -> str:
        """Return the stored theme id."""
        return self.theme.theme_id

    def summary(self) -> ThemeSummary:
        """Return a compact descriptor."""
        return ThemeSummary(
            theme_id=self.theme.theme_id,
            name=self.theme.name,
            mode=self.theme.mode,
            version=self.revision,
            token_count=len(self.theme.tokens),
            builtin=self.theme.builtin,
        )

    def as_revision(self, changes: tuple[TokenChange, ...] = ()) -> ThemeRevision:
        """Return the audit record for this revision."""
        return ThemeRevision(
            theme_id=self.theme.theme_id,
            revision=self.revision,
            checksum=self.checksum,
            label=self.label,
            changes=changes,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "theme": self.theme.as_dict(),
            "revision": self.revision,
            "checksum": self.checksum,
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> StoredTheme:
        """Rebuild a stored theme from a snapshot entry."""
        if "theme" not in raw:
            raise StorageError("Stored theme entry requires a theme payload")
        theme, report = theme_from_payload(raw["theme"])
        if theme is None or not report.ok:
            details = "; ".join(issue.message for issue in report.issues) or "invalid payload"
            raise StorageError(f"Invalid stored theme: {details}")
        try:
            revision = int(str(raw.get("revision", 1)))
        except ValueError as error:
            raise StorageError(f"Invalid stored revision: {raw.get('revision')!r}") from error
        return cls(
            theme=theme,
            revision=revision,
            checksum=str(raw.get("checksum", "")) or theme_checksum(theme),
            label=str(raw.get("label", "")),
        )


def validate_store_payload(raw: object, path: str = "store") -> ValidationReport:
    """Validate a decoded store snapshot."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error("invalid_type", "Store snapshot must be a mapping", path)
    schema = raw.get("schema", STORE_SCHEMA)
    if schema != STORE_SCHEMA:
        report.add(
            ValidationIssue(
                code="unsupported_schema",
                message=f"Unsupported store schema: {schema}",
                path=f"{path}.schema",
            )
        )
    themes = raw.get("themes")
    if not isinstance(themes, list):
        report.add(
            ValidationIssue(
                code="invalid_type",
                message="themes must be a list",
                path=f"{path}.themes",
            )
        )
        return report
    if len(themes) > MAX_THEMES:
        report.add(
            ValidationIssue(
                code="too_many",
                message=f"At most {MAX_THEMES} themes per snapshot",
                path=f"{path}.themes",
            )
        )
    seen: set[str] = set()
    for index, entry in enumerate(themes):
        entry_path = f"{path}.themes[{index}]"
        if not isinstance(entry, Mapping):
            report.add(
                ValidationIssue(
                    code="invalid_type",
                    message="Theme entry must be a mapping",
                    path=entry_path,
                )
            )
            continue
        theme_raw = entry.get("theme")
        theme, theme_report = theme_from_payload(theme_raw)
        report.extend(theme_report.issues)
        if theme is not None:
            if theme.theme_id in seen:
                report.add(
                    ValidationIssue(
                        code="duplicate",
                        message=f"Duplicate theme in snapshot: {theme.theme_id}",
                        path=f"{entry_path}.theme.id",
                    )
                )
            seen.add(theme.theme_id)
        checksum = entry.get("checksum")
        checksum_ok = (
            checksum is None or theme is None or verify_checksum(theme.as_dict(), checksum)
        )
        if not checksum_ok:
            report.add(
                ValidationIssue(
                    code="invalid_checksum",
                    message="Stored checksum does not match the theme payload",
                    path=f"{entry_path}.checksum",
                )
            )
    return report


class ThemeStore:
    """An append-only registry of themes with bounded revision history."""

    def __init__(self, *, max_revisions: int = MAX_REVISIONS) -> None:
        if max_revisions < 1:
            raise ValueError("max_revisions must be positive")
        self._max_revisions = max_revisions
        self._current: dict[str, StoredTheme] = {}
        self._history: dict[str, list[StoredTheme]] = {}

    def __len__(self) -> int:
        return len(self._current)

    def __contains__(self, theme_id: object) -> bool:
        return isinstance(theme_id, str) and theme_id in self._current

    @property
    def theme_ids(self) -> tuple[str, ...]:
        """Return stored theme ids in sorted order."""
        return tuple(sorted(self._current))

    def put(self, theme: ThemeSpec, label: str = "") -> StoredTheme:
        """Append a new revision for a theme and make it current."""
        if theme.theme_id not in self._current and len(self._current) >= MAX_THEMES:
            raise StorageError(f"Store holds at most {MAX_THEMES} themes")
        previous = self._current.get(theme.theme_id)
        revision = previous.revision + 1 if previous else 1
        stored = StoredTheme(
            theme=theme,
            revision=revision,
            checksum=theme_checksum(theme),
            label=label,
        )
        self._current[theme.theme_id] = stored
        history = self._history.setdefault(theme.theme_id, [])
        history.append(stored)
        if len(history) > self._max_revisions:
            del history[: len(history) - self._max_revisions]
        return stored

    def get(self, theme_id: str, revision: int | None = None) -> StoredTheme | None:
        """Return the current or a historical revision of a theme."""
        if revision is None:
            return self._current.get(theme_id)
        for stored in self._history.get(theme_id, []):
            if stored.revision == revision:
                return stored
        return None

    def require(self, theme_id: str, revision: int | None = None) -> StoredTheme:
        """Return a stored theme or raise ``KeyError``."""
        stored = self.get(theme_id, revision)
        if stored is None:
            suffix = f"@r{revision}" if revision is not None else ""
            raise KeyError(f"{theme_id}{suffix}")
        return stored

    def list(self) -> tuple[ThemeSummary, ...]:
        """Return summaries of every current theme in id order."""
        return tuple(self._current[theme_id].summary() for theme_id in self.theme_ids)

    def revisions(self, theme_id: str) -> tuple[ThemeRevision, ...]:
        """Return the revision history of a theme, oldest first."""
        history = self._history.get(theme_id, [])
        entries: list[ThemeRevision] = []
        previous: StoredTheme | None = None
        for stored in history:
            changes = stored.theme.tokens.diff(previous.theme.tokens) if previous else ()
            entries.append(stored.as_revision(changes))
            previous = stored
        return tuple(entries)

    def rollback(self, theme_id: str, revision: int) -> StoredTheme:
        """Restore an old revision as a new current revision."""
        stored = self.require(theme_id, revision)
        return self.put(stored.theme, label=f"rollback to r{revision}")

    def diff(self, base_id: str, target_id: str) -> ThemeDiff:
        """Return token changes between two current themes."""
        base = self.require(base_id)
        target = self.require(target_id)
        return ThemeDiff(
            base_id=base_id,
            target_id=target_id,
            changes=base.theme.tokens.diff(target.theme.tokens),
        )

    def delete(self, theme_id: str) -> bool:
        """Remove a theme from the current set, keeping history."""
        removed = self._current.pop(theme_id, None)
        return removed is not None

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Verify every stored checksum and return the failures."""
        issues: list[ValidationIssue] = []
        for theme_id in self.theme_ids:
            stored = self._current[theme_id]
            if not verify_checksum(stored.theme.as_dict(), stored.checksum):
                issues.append(
                    ValidationIssue(
                        code="invalid_checksum",
                        message="Current revision checksum mismatch",
                        path=theme_id,
                    )
                )
            history = self._history.get(theme_id, [])
            for stored_revision in history:
                if not verify_checksum(stored_revision.theme.as_dict(), stored_revision.checksum):
                    issues.append(
                        ValidationIssue(
                            code="invalid_checksum",
                            message="Historical revision checksum mismatch",
                            path=f"{theme_id}@r{stored_revision.revision}",
                        )
                    )
        return tuple(issues)

    def snapshot(self) -> dict[str, object]:
        """Return a canonical snapshot of the current themes."""
        return {
            "schema": STORE_SCHEMA,
            "themes": [self._current[theme_id].as_dict() for theme_id in self.theme_ids],
        }

    def snapshot_json(self) -> str:
        """Return the canonical JSON encoding of the snapshot."""
        return canonical_json(self.snapshot())

    def restore(self, payload: object) -> None:
        """Replace the store contents from a snapshot payload."""
        report = validate_store_payload(payload)
        if not report.ok or not isinstance(payload, Mapping):
            details = "; ".join(issue.message for issue in report.issues) or "invalid snapshot"
            raise StorageError(f"Cannot restore snapshot: {details}")
        entries = payload["themes"]
        if not isinstance(entries, list):
            raise StorageError("Cannot restore snapshot: themes must be a list")
        restored: dict[str, StoredTheme] = {}
        history: dict[str, list[StoredTheme]] = {}
        for entry in entries:
            if not isinstance(entry, Mapping):
                raise StorageError("Cannot restore snapshot: theme entry must be a mapping")
            stored = StoredTheme.from_dict(entry)
            restored[stored.theme_id] = stored
            history[stored.theme_id] = [stored]
        self._current = restored
        self._history = history


def encode_theme(theme: ThemeSpec) -> str:
    """Encode a theme as canonical JSON."""
    return canonical_json(theme.as_dict())


def decode_theme(text: str) -> ThemeSpec:
    """Decode a theme from canonical JSON."""
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        raise StorageError(f"Invalid theme JSON: {error.msg}") from error
    theme, report = theme_from_payload(raw)
    if theme is None or not report.ok:
        details = "; ".join(issue.message for issue in report.issues) or "invalid payload"
        raise StorageError(f"Invalid theme JSON: {details}")
    return theme


__all__: tuple[str, ...] = (
    "MAX_REVISIONS",
    "MAX_THEMES",
    "STORE_SCHEMA",
    "StorageError",
    "StoredTheme",
    "ThemeStore",
    "decode_theme",
    "encode_theme",
    "theme_checksum",
    "validate_store_payload",
)
