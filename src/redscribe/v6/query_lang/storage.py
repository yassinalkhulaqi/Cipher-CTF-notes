"""In-memory storage for saved searches, vocabulary and query history.

The store owns all monotonic identifier allocation: saved-search ids are
assigned from a single increasing counter and are never reused after a delete.
Snapshots are canonical JSON with a checksum, so restore can reject tampered
payloads deterministically.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from redscribe.v6.query_lang.types import (
    MAX_HISTORY,
    MAX_SAVED_SEARCHES,
    MAX_VOCABULARY_FIELDS,
    MAX_VOCABULARY_VALUES,
    FieldVocabulary,
    QueryIssue,
    SavedSearch,
    checksum,
    is_field_name,
)
from redscribe.v6.query_lang.validation import validate_saved_search


class QueryStoreError(RuntimeError):
    """Raised for invalid saved-search or snapshot operations."""


def _ordered(values: Iterable[SavedSearch], *, pinned_first: bool) -> tuple[SavedSearch, ...]:
    """Sort saved searches deterministically."""
    entries = tuple(values)
    if not pinned_first:
        return tuple(sorted(entries, key=lambda entry: entry.id))
    return tuple(
        sorted(
            entries,
            key=lambda entry: (0 if entry.pinned else 1, entry.name.casefold(), entry.id),
        )
    )


class QueryStore:
    """A deterministic in-memory repository for saved searches and vocabulary."""

    def __init__(self) -> None:
        self._saved: dict[int, SavedSearch] = {}
        self._next_id = 1
        self._vocabulary: dict[str, tuple[str, ...]] = {}
        self._history: list[str] = []

    def __len__(self) -> int:
        """Return the number of saved searches."""
        return len(self._saved)

    def __contains__(self, saved_id: object) -> bool:
        """Return whether a saved search id exists."""
        return isinstance(saved_id, int) and saved_id in self._saved

    @property
    def next_id(self) -> int:
        """Return the next identifier that will be assigned."""
        return self._next_id

    def save(self, name: str, query: str, *, pinned: bool = False) -> SavedSearch:
        """Create a saved search with a fresh monotonic id."""
        if len(self._saved) >= MAX_SAVED_SEARCHES:
            raise QueryStoreError(f"At most {MAX_SAVED_SEARCHES} saved searches are supported")
        candidate = SavedSearch(
            id=self._next_id,
            name=name,
            query=query,
            pinned=pinned,
        )
        self._ensure_unique_name(candidate.name, exclude=None)
        self._saved[candidate.id] = candidate
        self._next_id += 1
        return candidate

    def get(self, saved_id: int) -> SavedSearch | None:
        """Return a saved search by id."""
        return self._saved.get(saved_id)

    def require(self, saved_id: int) -> SavedSearch:
        """Return a saved search or raise KeyError."""
        entry = self._saved.get(saved_id)
        if entry is None:
            raise KeyError(f"Unknown saved search: {saved_id}")
        return entry

    def by_name(self, name: str) -> SavedSearch | None:
        """Return a saved search by case-insensitive name."""
        folded = name.strip().casefold()
        for entry in _ordered(self._saved.values(), pinned_first=False):
            if entry.name.casefold() == folded:
                return entry
        return None

    def update(
        self,
        saved_id: int,
        *,
        name: str | None = None,
        query: str | None = None,
        pinned: bool | None = None,
    ) -> SavedSearch:
        """Apply a partial update to a saved search."""
        current = self.require(saved_id)
        candidate = SavedSearch(
            id=current.id,
            name=current.name if name is None else name,
            query=current.query if query is None else query,
            pinned=current.pinned if pinned is None else pinned,
        )
        self._ensure_unique_name(candidate.name, exclude=candidate.id)
        self._saved[candidate.id] = candidate
        return candidate

    def toggle_pin(self, saved_id: int) -> SavedSearch:
        """Flip the pinned flag of a saved search."""
        current = self.require(saved_id)
        return self.update(saved_id, pinned=not current.pinned)

    def delete(self, saved_id: int) -> bool:
        """Delete a saved search, returning whether it existed."""
        return self._saved.pop(saved_id, None) is not None

    def list(self) -> tuple[SavedSearch, ...]:
        """Return saved searches ordered by id."""
        return _ordered(self._saved.values(), pinned_first=False)

    def ordered(self, *, pinned_first: bool = True) -> tuple[SavedSearch, ...]:
        """Return saved searches ordered for display."""
        return _ordered(self._saved.values(), pinned_first=pinned_first)

    def pinned(self) -> tuple[SavedSearch, ...]:
        """Return only pinned saved searches in display order."""
        return tuple(entry for entry in self.ordered() if entry.pinned)

    def names(self) -> tuple[str, ...]:
        """Return saved search names in id order."""
        return tuple(entry.name for entry in self.list())

    def _ensure_unique_name(self, name: str, *, exclude: int | None) -> None:
        """Reject duplicate names, ignoring one id during updates."""
        folded = name.strip().casefold()
        for entry in self._saved.values():
            if entry.id != exclude and entry.name.casefold() == folded:
                raise QueryStoreError(f"Saved search name already exists: {name}")

    def set_vocabulary(self, field_name: str, values: Iterable[str]) -> tuple[str, ...]:
        """Replace the candidate values of one vocabulary field."""
        if not is_field_name(field_name):
            raise QueryStoreError(f"Invalid vocabulary field: {field_name}")
        rendered = tuple(values)
        if len(rendered) > MAX_VOCABULARY_VALUES:
            raise QueryStoreError(f"At most {MAX_VOCABULARY_VALUES} values per field")
        if field_name not in self._vocabulary and len(self._vocabulary) >= MAX_VOCABULARY_FIELDS:
            raise QueryStoreError(f"At most {MAX_VOCABULARY_FIELDS} vocabulary fields")
        try:
            vocabulary = FieldVocabulary(fields=self._vocabulary).with_values(field_name, rendered)
        except ValueError as error:
            raise QueryStoreError(str(error)) from error
        self._vocabulary[field_name] = vocabulary.values_for(field_name)
        return self._vocabulary[field_name]

    def vocabulary(self) -> FieldVocabulary:
        """Return the stored field vocabulary."""
        return FieldVocabulary(fields=self._vocabulary)

    def remove_vocabulary(self, field_name: str) -> bool:
        """Remove one vocabulary field."""
        return self._vocabulary.pop(field_name, None) is not None

    def record_history(self, query: str) -> tuple[str, ...]:
        """Record a query in the bounded, de-duplicated history."""
        text = query.strip()
        if not text:
            return self.history()
        if self._history and self._history[-1] == text:
            return self.history()
        self._history.append(text)
        if len(self._history) > MAX_HISTORY:
            del self._history[: len(self._history) - MAX_HISTORY]
        return self.history()

    def history(self) -> tuple[str, ...]:
        """Return query history oldest first."""
        return tuple(self._history)

    def recent(self, limit: int = 10) -> tuple[str, ...]:
        """Return the most recent queries, newest first."""
        if limit < 0:
            raise QueryStoreError("History limit cannot be negative")
        return tuple(reversed(self._history[-limit:])) if limit else ()

    def clear_history(self) -> None:
        """Drop the query history."""
        self._history.clear()

    def snapshot(self) -> dict[str, object]:
        """Return a checksummed, serializable snapshot."""
        payload: dict[str, object] = {
            "next_id": self._next_id,
            "saved": [entry.as_dict() for entry in self.list()],
            "vocabulary": {name: list(values) for name, values in sorted(self._vocabulary.items())},
            "history": list(self._history),
        }
        return {**payload, "checksum": checksum(payload)}

    def restore(self, payload: Mapping[str, object]) -> None:
        """Restore state from a snapshot, rejecting inconsistent payloads."""
        if not isinstance(payload, Mapping):
            raise QueryStoreError("Snapshot must be a mapping")
        raw = dict(payload)
        stored = raw.pop("checksum", "")
        if stored and str(stored) != checksum(raw):
            raise QueryStoreError("Snapshot checksum mismatch")
        next_id = raw.get("next_id", 1)
        if not isinstance(next_id, int) or isinstance(next_id, bool) or next_id < 1:
            raise QueryStoreError("Snapshot next_id must be a positive integer")
        raw_saved = raw.get("saved", ())
        if isinstance(raw_saved, (str, bytes)) or not isinstance(raw_saved, Sequence):
            raise QueryStoreError("Snapshot saved searches must be a sequence")
        saved: dict[int, SavedSearch] = {}
        names: set[str] = set()
        for entry in raw_saved:
            if not isinstance(entry, Mapping):
                raise QueryStoreError("Saved search entries must be mappings")
            try:
                candidate = SavedSearch.from_dict(entry)
            except (ValueError, TypeError) as error:
                raise QueryStoreError(f"Invalid saved search: {error}") from error
            if candidate.id in saved:
                raise QueryStoreError(f"Duplicate saved search id: {candidate.id}")
            if candidate.name.casefold() in names:
                raise QueryStoreError(f"Duplicate saved search name: {candidate.name}")
            if candidate.id >= next_id:
                raise QueryStoreError("Saved search id must be below next_id")
            saved[candidate.id] = candidate
            names.add(candidate.name.casefold())
        raw_vocabulary = raw.get("vocabulary", {})
        if not isinstance(raw_vocabulary, Mapping):
            raise QueryStoreError("Snapshot vocabulary must be a mapping")
        vocabulary: dict[str, tuple[str, ...]] = {}
        for key, values in raw_vocabulary.items():
            if not is_field_name(key):
                raise QueryStoreError(f"Invalid vocabulary field: {key}")
            if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
                raise QueryStoreError("Vocabulary values must be sequences")
            vocabulary[str(key)] = tuple(str(value) for value in values)
        try:
            FieldVocabulary(fields=vocabulary)
        except ValueError as error:
            raise QueryStoreError(str(error)) from error
        raw_history = raw.get("history", ())
        if isinstance(raw_history, (str, bytes)) or not isinstance(raw_history, Sequence):
            raise QueryStoreError("Snapshot history must be a sequence")
        history = [str(entry) for entry in raw_history]
        if len(history) > MAX_HISTORY:
            raise QueryStoreError(f"Snapshot history exceeds {MAX_HISTORY} entries")
        if any(not entry.strip() for entry in history):
            raise QueryStoreError("Snapshot history entries cannot be blank")
        self._saved = saved
        self._next_id = next_id
        self._vocabulary = vocabulary
        self._history = history

    def integrity_check(self) -> tuple[QueryIssue, ...]:
        """Validate identifiers, names, vocabulary and history."""
        issues: list[QueryIssue] = []
        ids = sorted(self._saved)
        if ids and ids[-1] >= self._next_id:
            issues.append(
                QueryIssue(
                    code="invalid_sequence",
                    message="next_id must be greater than every saved id",
                    path="saved",
                )
            )
        seen_names: set[str] = set()
        for saved_id in ids:
            entry = self._saved[saved_id]
            issues.extend(validate_saved_search(entry, f"saved[{saved_id}]"))
            folded = entry.name.casefold()
            if folded in seen_names:
                issues.append(
                    QueryIssue(
                        code="duplicate_name",
                        message=f"Duplicate saved search name: {entry.name}",
                        path=f"saved[{saved_id}].name",
                    )
                )
            seen_names.add(folded)
        for name, values in sorted(self._vocabulary.items()):
            if list(values) != sorted(set(values)):
                issues.append(
                    QueryIssue(
                        code="invalid_vocabulary",
                        message=f"Vocabulary values for {name} must be sorted and unique",
                        path=f"vocabulary.{name}",
                    )
                )
        if len(self._history) > MAX_HISTORY:
            issues.append(
                QueryIssue(
                    code="too_many",
                    message=f"History exceeds {MAX_HISTORY} entries",
                    path="history",
                )
            )
        return tuple(issues)

    def is_valid(self) -> bool:
        """Return whether the integrity check passes."""
        return not self.integrity_check()

    def clear(self) -> None:
        """Remove all stored state and reset the id counter."""
        self._saved.clear()
        self._vocabulary.clear()
        self._history.clear()
        self._next_id = 1
