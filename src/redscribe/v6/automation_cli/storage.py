"""Versioned in-memory storage for macro definitions.

The store keeps the current macro table plus an append-only revision history
with monotonic integer revisions. Snapshots are canonical JSON documents with
a SHA-256 checksum, so a restored store is byte-for-byte reproducible and any
tampering is detected before state is replaced.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.automation_cli.types import (
    API_VERSION,
    MAX_MACROS,
    MacroDefinition,
    MacroVariable,
    ValidationIssue,
    canonical_json,
    checksum,
)

OP_PUT = "put"
OP_DELETE = "delete"


class MacroStoreError(ValueError):
    """Raised when a macro or snapshot cannot be stored."""

    def __init__(self, message: str, issues: Sequence[ValidationIssue] = ()) -> None:
        super().__init__(message)
        self.issues = tuple(issues)

    @property
    def code(self) -> str:
        """Return the first issue code, or a generic code."""
        return self.issues[0].code if self.issues else "macro_store_error"


@dataclass(frozen=True, slots=True)
class MacroRevision:
    """One recorded change to the macro table."""

    revision: int
    name: str
    op: str
    checksum: str
    macro: MacroDefinition | None = None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "revision": self.revision,
            "name": self.name,
            "op": self.op,
            "checksum": self.checksum,
            "macro": self.macro.as_dict() if self.macro else None,
        }


def macro_from_dict(raw: object) -> MacroDefinition:
    """Build a macro definition from a decoded JSON mapping."""
    if not isinstance(raw, Mapping):
        raise MacroStoreError(
            "Macro payload must be a mapping",
            (ValidationIssue("invalid_type", "Macro payload must be a mapping", "macro"),),
        )
    variables_raw = raw.get("variables", ())
    if not isinstance(variables_raw, Sequence) or isinstance(variables_raw, str):
        raise MacroStoreError("Macro variables must be a list")
    variables: list[MacroVariable] = []
    for entry in variables_raw:
        if not isinstance(entry, Mapping):
            raise MacroStoreError("Macro variable must be a mapping")
        variables.append(
            MacroVariable(
                name=str(entry.get("name", "")),
                default=entry.get("default") if isinstance(entry.get("default"), str) else None,
                summary=str(entry.get("summary", "")),
            )
        )
    steps_raw = raw.get("steps", ())
    if not isinstance(steps_raw, Sequence) or isinstance(steps_raw, str):
        raise MacroStoreError("Macro steps must be a list")
    steps = tuple(str(step) for step in steps_raw)
    try:
        return MacroDefinition(
            name=str(raw.get("name", "")),
            summary=str(raw.get("summary", "")),
            steps=steps,
            variables=tuple(variables),
        )
    except ValueError as error:
        raise MacroStoreError(str(error)) from error


@dataclass(slots=True)
class _StoreState:
    """Mutable storage behind the macro store."""

    macros: dict[str, MacroDefinition] = field(default_factory=dict)
    history: list[MacroRevision] = field(default_factory=list)
    revision: int = 0


class MacroStore:
    """A revisioned macro table with checksummed snapshot round-trips."""

    def __init__(self, macros: Mapping[str, MacroDefinition] | None = None) -> None:
        self._state = _StoreState()
        initial = dict(macros or {})
        for name in sorted(initial):
            self.put(initial[name])

    @property
    def revision(self) -> int:
        """Return the latest revision number."""
        return self._state.revision

    def put(self, macro: MacroDefinition) -> MacroRevision:
        """Insert or replace a macro, recording a revision."""
        if not isinstance(macro, MacroDefinition):
            raise MacroStoreError("Only MacroDefinition values can be stored")
        if len(self._state.macros) >= MAX_MACROS and macro.name not in self._state.macros:
            raise MacroStoreError(f"At most {MAX_MACROS} macros can be stored")
        self._state.revision += 1
        self._state.macros[macro.name] = macro
        revision = MacroRevision(
            revision=self._state.revision,
            name=macro.name,
            op=OP_PUT,
            checksum=checksum(macro.as_dict()),
            macro=macro,
        )
        self._state.history.append(revision)
        return revision

    def delete(self, name: str) -> MacroRevision | None:
        """Delete a macro by name, recording a tombstone revision."""
        removed = self._state.macros.pop(name, None)
        if removed is None:
            return None
        self._state.revision += 1
        revision = MacroRevision(
            revision=self._state.revision,
            name=name,
            op=OP_DELETE,
            checksum=checksum({"name": name, "op": OP_DELETE}),
        )
        self._state.history.append(revision)
        return revision

    def get(self, name: str) -> MacroDefinition | None:
        """Return a macro by name."""
        return self._state.macros.get(name)

    def require(self, name: str) -> MacroDefinition:
        """Return a macro or raise a store error."""
        macro = self.get(name)
        if macro is None:
            raise MacroStoreError(
                f"Unknown macro: {name}",
                (ValidationIssue("not_found", f"Unknown macro: {name}", f"macros.{name}"),),
            )
        return macro

    def all(self) -> tuple[MacroDefinition, ...]:
        """Return every macro sorted by name."""
        return tuple(self._state.macros[name] for name in sorted(self._state.macros))

    def as_mapping(self) -> dict[str, MacroDefinition]:
        """Return a plain copy of the macro table."""
        return dict(self._state.macros)

    def names(self) -> tuple[str, ...]:
        """Return the sorted macro names."""
        return tuple(sorted(self._state.macros))

    def history(self, name: str = "") -> tuple[MacroRevision, ...]:
        """Return revisions, optionally filtered to one macro."""
        entries = [entry for entry in self._state.history if not name or entry.name == name]
        return tuple(entries)

    def snapshot(self) -> dict[str, object]:
        """Return a checksummed snapshot of the store."""
        payload: dict[str, object] = {
            "version": API_VERSION,
            "revision": self._state.revision,
            "macros": [macro.as_dict() for macro in self.all()],
        }
        return {**payload, "checksum": checksum(payload)}

    def restore(self, snapshot: object) -> int:
        """Replace the store contents from a snapshot and return the count."""
        if not isinstance(snapshot, Mapping):
            raise MacroStoreError("Snapshot must be a mapping")
        payload = {
            "version": snapshot.get("version", ""),
            "revision": snapshot.get("revision", 0),
            "macros": snapshot.get("macros", []),
        }
        expected = checksum(payload)
        recorded = snapshot.get("checksum", "")
        if recorded != expected:
            raise MacroStoreError(
                "Snapshot checksum mismatch",
                (ValidationIssue("invalid_checksum", "Snapshot checksum mismatch", "snapshot"),),
            )
        revision = payload["revision"]
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
            raise MacroStoreError("Snapshot revision must be a non-negative integer")
        raw_macros = payload["macros"]
        if not isinstance(raw_macros, Sequence) or isinstance(raw_macros, str):
            raise MacroStoreError("Snapshot macros must be a list")
        restored: dict[str, MacroDefinition] = {}
        for entry in raw_macros:
            macro = macro_from_dict(entry)
            if macro.name in restored:
                raise MacroStoreError(f"Duplicate macro in snapshot: {macro.name}")
            restored[macro.name] = macro
        self._state.macros = restored
        self._state.revision = max(revision, self._state.revision)
        return len(restored)

    def encode(self) -> str:
        """Encode the snapshot as canonical JSON."""
        return canonical_json(self.snapshot())

    @classmethod
    def decode(cls, text: str, *, restore: bool = True) -> MacroStore:
        """Decode a store from canonical JSON, optionally restoring its macros."""
        if not isinstance(text, str):
            raise MacroStoreError("Encoded store must be a string")
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as error:
            raise MacroStoreError(f"Invalid store JSON: {error}") from error
        store = cls()
        if restore:
            store.restore(raw)
        return store

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe description of the store."""
        return self.snapshot()

    def __len__(self) -> int:
        """Return the number of stored macros."""
        return len(self._state.macros)
