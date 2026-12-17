"""Revisioned in-memory storage for analytics series and dashboards.

Both stores keep an append-only revision log per record so snapshots can be
verified and restored without timestamps. Every write bumps the record revision,
every snapshot embeds a canonical checksum and every restore re-validates the
payload before replacing live state.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from redscribe.v6.analytics.types import (
    Dashboard,
    MetricSeries,
    MetricUnit,
    parse_series_name,
    parse_widget_id,
)
from redscribe.v6.analytics.validation import (
    validate_dashboard_payload,
    validate_series_payload,
)
from redscribe.v6.foundation.types import ValidationIssue, canonical_json


class StoreIntegrityError(RuntimeError):
    """Raised when stored analytics state fails an integrity invariant."""


@dataclass(frozen=True, slots=True)
class SeriesRevision:
    """One immutable entry in a series' history."""

    name: str
    revision: int
    checksum: str
    label: str = ""
    sample_count: int = 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "revision": self.revision,
            "checksum": self.checksum,
            "label": self.label,
            "sample_count": self.sample_count,
        }


@dataclass(frozen=True, slots=True)
class DashboardRevision:
    """One immutable entry in a dashboard's history."""

    dashboard_id: str
    revision: int
    checksum: str
    label: str = ""
    widget_count: int = 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "dashboard_id": self.dashboard_id,
            "revision": self.revision,
            "checksum": self.checksum,
            "label": self.label,
            "widget_count": self.widget_count,
        }


class SeriesStore:
    """An in-memory metric series store with revision history."""

    def __init__(self) -> None:
        self._series: dict[str, MetricSeries] = {}
        self._history: dict[str, tuple[SeriesRevision, ...]] = {}

    def __len__(self) -> int:
        """Return the number of stored series."""
        return len(self._series)

    def __contains__(self, name: object) -> bool:
        """Return whether a series is stored."""
        return isinstance(name, str) and name.strip().casefold() in self._series

    def put(self, series: MetricSeries, *, label: str = "") -> MetricSeries:
        """Store a series, bumping its revision when it already exists."""
        if not isinstance(series, MetricSeries):
            raise StoreIntegrityError("Series store accepts MetricSeries values")
        previous = self._series.get(series.name)
        revision = 1 if previous is None else previous.revision + 1
        stored = series.with_revision(revision)
        self._series[stored.name] = stored
        entry = SeriesRevision(
            name=stored.name,
            revision=stored.revision,
            checksum=stored.checksum(),
            label=label,
            sample_count=len(stored),
        )
        self._history[stored.name] = (*self._history.get(stored.name, ()), entry)
        return stored

    def put_many(
        self,
        series: Sequence[MetricSeries],
        *,
        label: str = "",
    ) -> tuple[MetricSeries, ...]:
        """Store several series in order and return the stored values."""
        return tuple(self.put(entry, label=label) for entry in series)

    def get(self, name: str) -> MetricSeries | None:
        """Return a series by name."""
        return self._series.get(str(name).strip().casefold())

    def require(self, name: str) -> MetricSeries:
        """Return a series or raise ``KeyError``."""
        found = self.get(name)
        if found is None:
            raise KeyError(f"Unknown series: {name}")
        return found

    def delete(self, name: str, *, label: str = "") -> bool:
        """Delete a series and record a deletion revision."""
        key = str(name).strip().casefold()
        if key not in self._series:
            return False
        del self._series[key]
        last = self._history.get(key, ())
        version = 1 if not last else last[-1].revision + 1
        entry = SeriesRevision(
            name=key,
            revision=version,
            checksum="deleted",
            label=label or "delete",
        )
        self._history[key] = (*last, entry)
        return True

    def list(self) -> tuple[MetricSeries, ...]:
        """Return every series in name order."""
        return tuple(self._series[key] for key in sorted(self._series))

    def names(self) -> tuple[str, ...]:
        """Return stored series names in order."""
        return tuple(sorted(self._series))

    def by_unit(self, unit: MetricUnit | str) -> tuple[MetricSeries, ...]:
        """Return series sharing a unit."""
        resolved = MetricUnit.parse(unit)
        return tuple(entry for entry in self.list() if entry.unit is resolved)

    def search(self, term: str) -> tuple[MetricSeries, ...]:
        """Return series whose name or canonical body contains text."""
        needle = str(term).strip().casefold()
        if not needle:
            return ()
        return tuple(
            entry
            for entry in self.list()
            if needle in entry.name or needle in canonical_json(entry.as_dict()).casefold()
        )

    def history(self, name: str) -> tuple[SeriesRevision, ...]:
        """Return the revision history of one series."""
        return self._history.get(str(name).strip().casefold(), ())

    def all_history(self) -> tuple[SeriesRevision, ...]:
        """Return every revision in stable order."""
        return tuple(revision for name in sorted(self._history) for revision in self._history[name])

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Validate every stored series and its revision continuity."""
        issues: list[ValidationIssue] = []
        for entry in self.list():
            report = validate_series_payload(entry.as_dict(), entry.name)
            issues.extend(report.issues)
            history = self._history.get(entry.name, ())
            issues.extend(_history_issues(entry.name, entry.revision, history))
        return tuple(issues)

    def is_valid(self) -> bool:
        """Return whether every stored series validates."""
        return not self.validate()

    def snapshot(self) -> dict[str, object]:
        """Return a checksummed snapshot of series and history."""
        payload = {
            "series": [entry.as_dict() for entry in self.list()],
            "history": [entry.as_dict() for entry in self.all_history()],
        }
        return {**payload, "checksum": canonical_json(payload)}

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore series and history from a snapshot."""
        if not isinstance(payload, Mapping):
            raise StoreIntegrityError("Series snapshot must be a mapping")
        raw_series = payload.get("series", ())
        raw_history = payload.get("history", ())
        if not isinstance(raw_series, Sequence) or isinstance(raw_series, (str, bytes)):
            raise StoreIntegrityError("Series snapshot entries must be sequences")
        if not isinstance(raw_history, Sequence) or isinstance(raw_history, (str, bytes)):
            raise StoreIntegrityError("Series history entries must be sequences")
        series: dict[str, MetricSeries] = {}
        for entry in raw_series:
            try:
                parsed = MetricSeries.from_dict(entry)
            except (KeyError, TypeError, ValueError) as error:
                raise StoreIntegrityError(f"Invalid series entry: {error}") from error
            if parsed.name in series:
                raise StoreIntegrityError(f"Duplicate series in snapshot: {parsed.name}")
            series[parsed.name] = parsed
        history: dict[str, tuple[SeriesRevision, ...]] = {}
        for entry in raw_history:
            if not isinstance(entry, Mapping):
                raise StoreIntegrityError("Series history entries must be mappings")
            revision = SeriesRevision(
                name=str(entry.get("name", "")),
                revision=int(entry.get("revision", 0)),
                checksum=str(entry.get("checksum", "")),
                label=str(entry.get("label", "")),
                sample_count=int(entry.get("sample_count", 0)),
            )
            history[revision.name] = (*history.get(revision.name, ()), revision)
        self._series = series
        self._history = history

    def clear(self) -> None:
        """Remove every series and its history."""
        self._series.clear()
        self._history.clear()


class DashboardStore:
    """An in-memory dashboard store with revision history."""

    def __init__(self) -> None:
        self._dashboards: dict[str, Dashboard] = {}
        self._history: dict[str, tuple[DashboardRevision, ...]] = {}

    def __len__(self) -> int:
        """Return the number of stored dashboards."""
        return len(self._dashboards)

    def put(self, dashboard: Dashboard, *, label: str = "") -> Dashboard:
        """Store a dashboard, bumping its revision when it already exists."""
        if not isinstance(dashboard, Dashboard):
            raise StoreIntegrityError("Dashboard store accepts Dashboard values")
        previous = self._dashboards.get(dashboard.dashboard_id)
        revision = 1 if previous is None else previous.revision + 1
        stored = dashboard.with_revision(revision)
        self._dashboards[stored.dashboard_id] = stored
        entry = DashboardRevision(
            dashboard_id=stored.dashboard_id,
            revision=stored.revision,
            checksum=canonical_json(stored.as_dict()),
            label=label,
            widget_count=len(stored.widgets),
        )
        self._history[stored.dashboard_id] = (
            *self._history.get(stored.dashboard_id, ()),
            entry,
        )
        return stored

    def get(self, dashboard_id: str) -> Dashboard | None:
        """Return a dashboard by identifier."""
        return self._dashboards.get(str(dashboard_id).strip().casefold())

    def require(self, dashboard_id: str) -> Dashboard:
        """Return a dashboard or raise ``KeyError``."""
        found = self.get(dashboard_id)
        if found is None:
            raise KeyError(f"Unknown dashboard: {dashboard_id}")
        return found

    def delete(self, dashboard_id: str, *, label: str = "") -> bool:
        """Delete a dashboard and record a deletion revision."""
        key = str(dashboard_id).strip().casefold()
        if key not in self._dashboards:
            return False
        del self._dashboards[key]
        last = self._history.get(key, ())
        version = 1 if not last else last[-1].revision + 1
        entry = DashboardRevision(
            dashboard_id=key,
            revision=version,
            checksum="deleted",
            label=label or "delete",
        )
        self._history[key] = (*last, entry)
        return True

    def list(self) -> tuple[Dashboard, ...]:
        """Return every dashboard in identifier order."""
        return tuple(self._dashboards[key] for key in sorted(self._dashboards))

    def ids(self) -> tuple[str, ...]:
        """Return stored dashboard identifiers."""
        return tuple(sorted(self._dashboards))

    def history(self, dashboard_id: str) -> tuple[DashboardRevision, ...]:
        """Return the revision history of one dashboard."""
        return self._history.get(str(dashboard_id).strip().casefold(), ())

    def all_history(self) -> tuple[DashboardRevision, ...]:
        """Return every dashboard revision in stable order."""
        return tuple(revision for key in sorted(self._history) for revision in self._history[key])

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Validate every stored dashboard."""
        issues: list[ValidationIssue] = []
        for entry in self.list():
            report = validate_dashboard_payload(entry.as_dict(), entry.dashboard_id)
            issues.extend(report.issues)
            history = self._history.get(entry.dashboard_id, ())
            issues.extend(_history_issues(entry.dashboard_id, entry.revision, history))
        return tuple(issues)

    def is_valid(self) -> bool:
        """Return whether every stored dashboard validates."""
        return not self.validate()

    def snapshot(self) -> dict[str, object]:
        """Return a checksummed snapshot of dashboards and history."""
        payload = {
            "dashboards": [entry.as_dict() for entry in self.list()],
            "history": [entry.as_dict() for entry in self.all_history()],
        }
        return {**payload, "checksum": canonical_json(payload)}

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore dashboards and history from a snapshot."""
        if not isinstance(payload, Mapping):
            raise StoreIntegrityError("Dashboard snapshot must be a mapping")
        raw_dashboards = payload.get("dashboards", ())
        raw_history = payload.get("history", ())
        if not isinstance(raw_dashboards, Sequence) or isinstance(raw_dashboards, (str, bytes)):
            raise StoreIntegrityError("Dashboard snapshot entries must be sequences")
        if not isinstance(raw_history, Sequence) or isinstance(raw_history, (str, bytes)):
            raise StoreIntegrityError("Dashboard history entries must be sequences")
        dashboards: dict[str, Dashboard] = {}
        for entry in raw_dashboards:
            try:
                parsed = Dashboard.from_dict(entry)
            except (KeyError, TypeError, ValueError) as error:
                raise StoreIntegrityError(f"Invalid dashboard entry: {error}") from error
            if parsed.dashboard_id in dashboards:
                raise StoreIntegrityError(f"Duplicate dashboard in snapshot: {parsed.dashboard_id}")
            dashboards[parsed.dashboard_id] = parsed
        history: dict[str, tuple[DashboardRevision, ...]] = {}
        for entry in raw_history:
            if not isinstance(entry, Mapping):
                raise StoreIntegrityError("Dashboard history entries must be mappings")
            revision = DashboardRevision(
                dashboard_id=str(entry.get("dashboard_id", "")),
                revision=int(entry.get("revision", 0)),
                checksum=str(entry.get("checksum", "")),
                label=str(entry.get("label", "")),
                widget_count=int(entry.get("widget_count", 0)),
            )
            history[revision.dashboard_id] = (
                *history.get(revision.dashboard_id, ()),
                revision,
            )
        self._dashboards = dashboards
        self._history = history

    def clear(self) -> None:
        """Remove every dashboard and its history."""
        self._dashboards.clear()
        self._history.clear()


class AnalyticsStore:
    """A combined store for analytics series and dashboards."""

    def __init__(
        self,
        *,
        series: SeriesStore | None = None,
        dashboards: DashboardStore | None = None,
    ) -> None:
        self.series = SeriesStore() if series is None else series
        self.dashboards = DashboardStore() if dashboards is None else dashboards

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Validate both sub-stores."""
        return (*self.series.validate(), *self.dashboards.validate())

    def is_valid(self) -> bool:
        """Return whether the whole store validates."""
        return not self.integrity_check()

    def counts(self) -> dict[str, int]:
        """Return record counts for health reports."""
        return {
            "series": len(self.series),
            "dashboards": len(self.dashboards),
        }

    def snapshot(self) -> dict[str, object]:
        """Return a combined checksummed snapshot."""
        payload = {
            "series": self.series.snapshot(),
            "dashboards": self.dashboards.snapshot(),
        }
        return {**payload, "checksum": canonical_json(payload)}

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore both sub-stores from a combined snapshot."""
        if not isinstance(payload, Mapping):
            raise StoreIntegrityError("Analytics snapshot must be a mapping")
        series = payload.get("series", {})
        dashboards = payload.get("dashboards", {})
        if not isinstance(series, Mapping) or not isinstance(dashboards, Mapping):
            raise StoreIntegrityError("Analytics snapshot sections must be mappings")
        self.series.restore(series)
        self.dashboards.restore(dashboards)
        issues = self.integrity_check()
        if issues:
            raise StoreIntegrityError(issues[0].message)

    def clear(self) -> None:
        """Remove all stored analytics records."""
        self.series.clear()
        self.dashboards.clear()


def _history_issues(
    name: str,
    revision: int,
    history: Sequence[SeriesRevision] | Sequence[DashboardRevision],
) -> tuple[ValidationIssue, ...]:
    """Return integrity issues for one revision chain."""
    if not history:
        return (
            ValidationIssue(
                code="missing_field",
                message="Record has no revision history",
                path=name,
            ),
        )
    versions = [entry.revision for entry in history]
    if versions != list(range(1, versions[-1] + 1)):
        return (
            ValidationIssue(
                code="invalid_value",
                message="Revision versions are not contiguous",
                path=name,
            ),
        )
    if versions[-1] != revision:
        return (
            ValidationIssue(
                code="invalid_value",
                message="Head revision does not match the stored record",
                path=name,
            ),
        )
    return ()


def checksum_of(value: object) -> str:
    """Return the canonical checksum of any analytics value."""
    return canonical_json(value)


def snapshot_checksum(snapshot: Mapping[str, Any]) -> str:
    """Return the checksum embedded in a snapshot, if present."""
    return str(snapshot.get("checksum", ""))


def series_names(store: SeriesStore) -> tuple[str, ...]:
    """Return stored series names."""
    return store.names()


def dashboard_ids(store: DashboardStore) -> tuple[str, ...]:
    """Return stored dashboard identifiers."""
    return store.ids()


def validate_store_name(name: object) -> str:
    """Validate a series name for store lookups."""
    return parse_series_name(name)


def validate_dashboard_name(name: object) -> str:
    """Validate a dashboard id for store lookups."""
    return parse_widget_id(name)
