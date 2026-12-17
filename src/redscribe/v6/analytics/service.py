"""The analytics service: series, aggregations, goals and dashboards.

The service is the single stateful facade of the domain. It owns a revisioned
store, a deterministic goal registry and a monotonic audit log, and it turns
validated payloads into computed views. Reads never mutate state; writes always
go through the store so revisions stay contiguous.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.analytics.aggregate import (
    aggregate,
    aggregate_many,
    group_by,
    summary,
)
from redscribe.v6.analytics.buckets import bucket_series
from redscribe.v6.analytics.charts import geometry_for, keys_for
from redscribe.v6.analytics.exports import export_series
from redscribe.v6.analytics.storage import AnalyticsStore, StoreIntegrityError
from redscribe.v6.analytics.types import (
    ANALYTICS_VERSION,
    DEFAULT_GRID_COLUMNS,
    DEFAULT_MOVING_WINDOW,
    MAX_GOALS,
    AggregateResult,
    AggregationKind,
    BucketGranularity,
    BucketResult,
    ChartGeometry,
    ChartType,
    Dashboard,
    ExportFormat,
    Goal,
    GoalDirection,
    GoalProgress,
    GridPlacement,
    GroupResult,
    MetricSeries,
    MetricUnit,
    Sample,
    SeriesStats,
    Widget,
    placement_map,
)
from redscribe.v6.analytics.validation import (
    require_valid,
    validate_aggregate_request,
    validate_bucket_request,
    validate_dashboard_payload,
    validate_export_request,
    validate_goal_collection,
    validate_goal_payload,
    validate_series_payload,
    validate_widget_payload,
)
from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.foundation.validation import ValidationReport


class AnalyticsError(RuntimeError):
    """Raised for invalid analytics operations."""


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One deterministic entry in the service audit log."""

    sequence: int
    action: str
    target: str
    fields: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.sequence, int) or self.sequence < 0:
            raise ValueError("Audit sequence must be a non-negative integer")
        if not self.action:
            raise ValueError("Audit action cannot be blank")
        object.__setattr__(self, "fields", dict(self.fields))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "action": self.action,
            "target": self.target,
            "fields": dict(self.fields),
        }


@dataclass(frozen=True, slots=True)
class WidgetView:
    """A widget resolved against live series data."""

    widget: Widget
    placement: GridPlacement
    aggregate: AggregateResult
    geometry: ChartGeometry | None = None
    available: bool = True
    error: str = ""

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "widget": self.widget.as_dict(),
            "placement": self.placement.as_dict(),
            "aggregate": self.aggregate.as_dict(),
            "geometry": None if self.geometry is None else self.geometry.as_dict(),
            "available": self.available,
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class DashboardView:
    """A dashboard resolved into placements, widget data and goals."""

    dashboard: Dashboard
    placements: tuple[GridPlacement, ...]
    rows: int
    widgets: tuple[WidgetView, ...]
    goals: tuple[GoalProgress, ...] = ()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        payload = {
            "dashboard": self.dashboard.as_dict(),
            "placements": [placement.as_dict() for placement in self.placements],
            "rows": self.rows,
            "widgets": [widget.as_dict() for widget in self.widgets],
            "goals": [goal.as_dict() for goal in self.goals],
        }
        return {**payload, "checksum": canonical_json(payload)}

    def widget(self, widget_id: str) -> WidgetView | None:
        """Return one resolved widget by id."""
        needle = str(widget_id).strip().casefold()
        for entry in self.widgets:
            if entry.widget.widget_id == needle:
                return entry
        return None


class AnalyticsService:
    """Facade coordinating the analytics store, computations and goals."""

    def __init__(self, store: AnalyticsStore | None = None) -> None:
        self.store = AnalyticsStore() if store is None else store
        self._goals: dict[str, Goal] = {}
        self._audit: list[AuditEntry] = []
        self._sequence = 0

    def _record(self, action: str, target: str, fields: Mapping[str, object] | None = None) -> None:
        """Append one audit entry with a monotonic sequence."""
        self._sequence += 1
        self._audit.append(
            AuditEntry(
                sequence=self._sequence,
                action=action,
                target=target,
                fields={} if fields is None else fields,
            )
        )

    def _require(self, report: ValidationReport, label: str) -> None:
        """Raise an analytics error when a report contains issues."""
        try:
            require_valid(report, label)
        except ValueError as error:
            raise AnalyticsError(str(error)) from error

    def audit_log(self) -> tuple[AuditEntry, ...]:
        """Return the audit log in chronological order."""
        return tuple(self._audit)

    @property
    def sequence(self) -> int:
        """Return the last audit sequence."""
        return self._sequence

    def put_series(
        self,
        series: MetricSeries | Mapping[str, Any],
        *,
        label: str = "",
    ) -> MetricSeries:
        """Validate and store a metric series."""
        candidate = self._coerce_series(series)
        self._require(validate_series_payload(candidate.as_dict()), "series")
        stored = self.store.series.put(candidate, label=label)
        self._record(
            "series.put",
            stored.name,
            {"revision": stored.revision, "samples": len(stored)},
        )
        return stored

    def _coerce_series(self, series: MetricSeries | Mapping[str, Any]) -> MetricSeries:
        """Normalize a series input."""
        if isinstance(series, MetricSeries):
            return series
        if isinstance(series, Mapping):
            try:
                return MetricSeries.from_dict(series)
            except (KeyError, TypeError, ValueError) as error:
                raise AnalyticsError(str(error)) from error
        raise AnalyticsError("Series input must be a MetricSeries or mapping")

    def record(
        self,
        name: str,
        value: float,
        *,
        date: str = "",
        dimensions: Mapping[str, str] | None = None,
        label: str = "",
    ) -> MetricSeries:
        """Append one sample to a stored series using the next sequence."""
        current = self.store.series.require(name)
        updated = current.record(
            value,
            date=date,
            dimensions=dimensions,
            label=label,
        )
        stored = self.store.series.put(updated, label="record")
        self._record(
            "series.record",
            stored.name,
            {"sequence": stored.samples[-1].sequence, "value": stored.samples[-1].value},
        )
        return stored

    def get_series(self, name: str) -> MetricSeries | None:
        """Return a stored series."""
        return self.store.series.get(name)

    def require_series(self, name: str) -> MetricSeries:
        """Return a stored series or raise ``KeyError``."""
        return self.store.series.require(name)

    def list_series(self) -> tuple[MetricSeries, ...]:
        """Return every stored series in name order."""
        return self.store.series.list()

    def remove_series(self, name: str) -> bool:
        """Delete a series and its goals."""
        removed = self.store.series.delete(name)
        if removed:
            key = str(name).strip().casefold()
            self._goals = {
                goal_id: goal for goal_id, goal in self._goals.items() if goal.metric != key
            }
            self._record("series.delete", key)
        return removed

    def series_stats(self, name: str) -> SeriesStats:
        """Return a descriptive summary of a series."""
        return summary(self.store.series.require(name))

    def aggregate(
        self,
        name: str,
        kind: AggregationKind | str = AggregationKind.MEAN,
        *,
        window: int = DEFAULT_MOVING_WINDOW,
    ) -> AggregateResult:
        """Aggregate one stored series."""
        request = {"series": name, "kind": kind, "window": window}
        self._require(validate_aggregate_request(request), "aggregate request")
        return aggregate(self.store.series.require(name), kind, window=window)

    def aggregate_all(
        self,
        name: str,
        kinds: Sequence[AggregationKind | str] = (
            AggregationKind.COUNT,
            AggregationKind.SUM,
            AggregationKind.MEAN,
            AggregationKind.P50,
            AggregationKind.P90,
            AggregationKind.P95,
            AggregationKind.P99,
            AggregationKind.STDDEV,
        ),
    ) -> tuple[AggregateResult, ...]:
        """Aggregate one series with several kinds."""
        return aggregate_many(self.store.series.require(name), kinds)

    def group(self, name: str, dimension: str) -> GroupResult:
        """Group a stored series by one dimension."""
        return group_by(self.store.series.require(name), dimension)

    def bucket(
        self,
        name: str,
        granularity: BucketGranularity | str = BucketGranularity.DAY,
        *,
        start: str = "",
        end: str = "",
        fill_gaps: bool = True,
    ) -> BucketResult:
        """Bucket a stored series by calendar granularity."""
        request = {
            "series": name,
            "granularity": granularity,
            "start": start,
            "end": end,
            "fill_gaps": fill_gaps,
        }
        self._require(validate_bucket_request(request), "bucket request")
        return bucket_series(
            self.store.series.require(name),
            granularity,
            start=start,
            end=end,
            fill_gaps=fill_gaps,
        )

    def export(
        self,
        name: str,
        export_format: ExportFormat | str = ExportFormat.JSON,
    ) -> str:
        """Export a stored series as CSV or JSON."""
        request = {"series": name, "format": export_format}
        self._require(validate_export_request(request), "export request")
        return export_series(self.store.series.require(name), export_format)

    def set_goal(self, goal: Goal | Mapping[str, Any]) -> Goal:
        """Validate and register a goal, replacing one with the same id."""
        candidate = self._coerce_goal(goal)
        self._require(validate_goal_payload(candidate.as_dict()), "goal")
        if len(self._goals) >= MAX_GOALS and candidate.goal_id not in self._goals:
            raise AnalyticsError(f"At most {MAX_GOALS} goals are supported")
        self._goals[candidate.goal_id] = candidate
        self._record("goal.set", candidate.goal_id, {"metric": candidate.metric})
        return candidate

    def _coerce_goal(self, goal: Goal | Mapping[str, Any]) -> Goal:
        """Normalize a goal input."""
        if isinstance(goal, Goal):
            return goal
        if isinstance(goal, Mapping):
            try:
                return Goal.from_dict(goal)
            except (KeyError, TypeError, ValueError) as error:
                raise AnalyticsError(str(error)) from error
        raise AnalyticsError("Goal input must be a Goal or mapping")

    def remove_goal(self, goal_id: str) -> bool:
        """Delete a registered goal."""
        key = str(goal_id).strip().casefold()
        removed = self._goals.pop(key, None) is not None
        if removed:
            self._record("goal.delete", key)
        return removed

    def list_goals(self) -> tuple[Goal, ...]:
        """Return registered goals sorted by id."""
        return tuple(self._goals[key] for key in sorted(self._goals))

    def get_goal(self, goal_id: str) -> Goal | None:
        """Return one registered goal."""
        return self._goals.get(str(goal_id).strip().casefold())

    def evaluate_goal(self, goal_id: str) -> GoalProgress:
        """Evaluate one goal against the latest value of its metric."""
        goal = self.get_goal(goal_id)
        if goal is None:
            raise KeyError(f"Unknown goal: {goal_id}")
        series = self.store.series.require(goal.metric)
        latest = series.latest()
        progress = goal.progress(0.0 if latest is None else latest.value)
        self._record(
            "goal.evaluate",
            goal.goal_id,
            {"status": progress.status.value, "progress": progress.progress},
        )
        return progress

    def evaluate_goals(self) -> tuple[GoalProgress, ...]:
        """Evaluate every goal whose metric exists."""
        results: list[GoalProgress] = []
        for goal in self.list_goals():
            series = self.store.series.get(goal.metric)
            if series is None:
                continue
            latest = series.latest()
            results.append(goal.progress(0.0 if latest is None else latest.value))
        return tuple(results)

    def create_dashboard(
        self,
        dashboard_id: str,
        title: str,
        *,
        columns: int = DEFAULT_GRID_COLUMNS,
        widgets: Sequence[Widget | Mapping[str, Any]] = (),
    ) -> Dashboard:
        """Create and store a dashboard."""
        entries = tuple(self._coerce_widget(entry) for entry in widgets)
        try:
            dashboard = Dashboard(
                dashboard_id=dashboard_id,
                title=title,
                columns=columns,
                widgets=entries,
            )
        except ValueError as error:
            raise AnalyticsError(str(error)) from error
        self._require(validate_dashboard_payload(dashboard.as_dict()), "dashboard")
        stored = self.store.dashboards.put(dashboard)
        self._record(
            "dashboard.create",
            stored.dashboard_id,
            {"widgets": len(stored.widgets)},
        )
        return stored

    def _coerce_widget(self, widget: Widget | Mapping[str, Any]) -> Widget:
        """Normalize a widget input."""
        if isinstance(widget, Widget):
            return widget
        if isinstance(widget, Mapping):
            try:
                return Widget.from_dict(widget)
            except (KeyError, TypeError, ValueError) as error:
                raise AnalyticsError(str(error)) from error
        raise AnalyticsError("Widget input must be a Widget or mapping")

    def get_dashboard(self, dashboard_id: str) -> Dashboard | None:
        """Return a stored dashboard."""
        return self.store.dashboards.get(dashboard_id)

    def list_dashboards(self) -> tuple[Dashboard, ...]:
        """Return every stored dashboard."""
        return self.store.dashboards.list()

    def remove_dashboard(self, dashboard_id: str) -> bool:
        """Delete a dashboard."""
        removed = self.store.dashboards.delete(dashboard_id)
        if removed:
            self._record("dashboard.delete", str(dashboard_id).strip().casefold())
        return removed

    def add_widget(
        self,
        dashboard_id: str,
        widget: Widget | Mapping[str, Any],
    ) -> Dashboard:
        """Add or replace a widget on a dashboard."""
        candidate = self._coerce_widget(widget)
        self._require(validate_widget_payload(candidate.as_dict()), "widget")
        current = self.store.dashboards.require(dashboard_id)
        updated = current.with_widget(candidate)
        self._require(validate_dashboard_payload(updated.as_dict()), "dashboard")
        stored = self.store.dashboards.put(updated, label="widget.add")
        self._record(
            "dashboard.widget.add",
            stored.dashboard_id,
            {"widget": candidate.widget_id},
        )
        return stored

    def move_widget(
        self,
        dashboard_id: str,
        widget_id: str,
        row: int,
        column: int,
    ) -> Dashboard:
        """Reposition one widget."""
        current = self.store.dashboards.require(dashboard_id)
        updated = current.moved_widget(widget_id, row, column)
        stored = self.store.dashboards.put(updated, label="widget.move")
        self._record(
            "dashboard.widget.move",
            stored.dashboard_id,
            {"widget": widget_id, "row": row, "column": column},
        )
        return stored

    def resize_widget(self, dashboard_id: str, widget_id: str, span: int) -> Dashboard:
        """Resize one widget's span."""
        current = self.store.dashboards.require(dashboard_id)
        updated = current.resized_widget(widget_id, span)
        stored = self.store.dashboards.put(updated, label="widget.resize")
        self._record(
            "dashboard.widget.resize",
            stored.dashboard_id,
            {"widget": widget_id, "span": span},
        )
        return stored

    def remove_widget(self, dashboard_id: str, widget_id: str) -> Dashboard:
        """Remove one widget from a dashboard."""
        current = self.store.dashboards.require(dashboard_id)
        updated = current.without_widget(widget_id)
        stored = self.store.dashboards.put(updated, label="widget.remove")
        self._record(
            "dashboard.widget.remove",
            stored.dashboard_id,
            {"widget": widget_id},
        )
        return stored

    def dashboard_view(self, dashboard_id: str) -> DashboardView:
        """Resolve a dashboard into placements, aggregates and geometry."""
        dashboard = self.store.dashboards.require(dashboard_id)
        placements = dashboard.placements()
        positions = placement_map(placements)
        widgets: list[WidgetView] = []
        goal_progress: dict[str, GoalProgress] = {}
        for widget in dashboard.widgets:
            placement = positions[widget.widget_id]
            series = self.store.series.get(widget.metric)
            if series is None:
                empty = AggregateResult(
                    series=widget.metric,
                    kind=widget.aggregation,
                    value=0.0,
                    count=0,
                )
                widgets.append(
                    WidgetView(
                        widget=widget,
                        placement=placement,
                        aggregate=empty,
                        available=False,
                        error=f"Unknown series: {widget.metric}",
                    )
                )
                continue
            limited = series.window(widget.limit)
            result = aggregate(limited, widget.aggregation)
            values = (
                tuple(point.value for point in result.points) if result.points else limited.values()
            )
            geometry: ChartGeometry | None = None
            error = ""
            if widget.chart.uses_geometry:
                try:
                    geometry = geometry_for(
                        widget.chart,
                        values,
                        keys=keys_for(limited),
                    )
                except ValueError as geometry_error:
                    error = str(geometry_error)
            widgets.append(
                WidgetView(
                    widget=widget,
                    placement=placement,
                    aggregate=result,
                    geometry=geometry,
                    available=True,
                    error=error,
                )
            )
            for goal in self.list_goals():
                if goal.metric != widget.metric:
                    continue
                latest = series.latest()
                goal_progress[goal.goal_id] = goal.progress(0.0 if latest is None else latest.value)
        return DashboardView(
            dashboard=dashboard,
            placements=placements,
            rows=dashboard.rows(),
            widgets=tuple(widgets),
            goals=tuple(goal_progress[key] for key in sorted(goal_progress)),
        )

    def widget_geometry(
        self,
        dashboard_id: str,
        widget_id: str,
    ) -> ChartGeometry | None:
        """Return the geometry for one resolved widget."""
        view = self.dashboard_view(dashboard_id)
        entry = view.widget(widget_id)
        return None if entry is None else entry.geometry

    def validate(self) -> ValidationReport:
        """Validate the store, goals and dashboards."""
        report = ValidationReport()
        report.extend(self.store.integrity_check())
        report.merge(validate_goal_collection([goal.as_dict() for goal in self.list_goals()]))
        for dashboard in self.list_dashboards():
            report.merge(validate_dashboard_payload(dashboard.as_dict()))
        return report

    def health_report(self) -> dict[str, object]:
        """Return a deterministic health summary."""
        report = self.validate()
        counts = self.store.counts()
        return {
            "status": "ok" if report.ok else "degraded",
            "version": ANALYTICS_VERSION,
            "counts": {
                **counts,
                "goals": len(self._goals),
                "audit": len(self._audit),
            },
            "sequence": self._sequence,
            "issues": [issue.as_dict() for issue in report.issues],
        }

    def snapshot(self) -> dict[str, object]:
        """Return a complete, checksummed service snapshot."""
        payload = {
            "version": ANALYTICS_VERSION,
            "series": self.store.series.snapshot(),
            "dashboards": self.store.dashboards.snapshot(),
            "goals": [goal.as_dict() for goal in self.list_goals()],
            "sequence": self._sequence,
        }
        return {**payload, "checksum": canonical_json(payload)}

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Validate and restore a service snapshot."""
        if not isinstance(payload, Mapping):
            raise AnalyticsError("Snapshot must be a mapping")
        series = payload.get("series", {})
        dashboards = payload.get("dashboards", {})
        goals = payload.get("goals", ())
        if not isinstance(series, Mapping) or not isinstance(dashboards, Mapping):
            raise AnalyticsError("Snapshot store sections must be mappings")
        goal_report = validate_goal_collection(goals)
        if not goal_report.ok:
            self._require(goal_report, "goals")
        sequence = payload.get("sequence", 0)
        if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 0:
            raise AnalyticsError("Snapshot sequence must be a non-negative integer")
        try:
            self.store.restore({"series": series, "dashboards": dashboards})
        except StoreIntegrityError as error:
            raise AnalyticsError(str(error)) from error
        restored: dict[str, Goal] = {}
        if isinstance(goals, Sequence) and not isinstance(goals, (str, bytes)):
            for entry in goals:
                try:
                    goal = Goal.from_dict(entry)
                except (KeyError, TypeError, ValueError) as error:
                    raise AnalyticsError(f"Invalid goal in snapshot: {error}") from error
                restored[goal.goal_id] = goal
        self._goals = restored
        self._sequence = sequence
        self._audit.clear()
        self._record("service.restore", "analytics", {"goals": len(restored)})

    def clear(self) -> None:
        """Reset the service to an empty state."""
        self.store.clear()
        self._goals.clear()
        self._audit.clear()
        self._sequence = 0

    def issues(self) -> tuple[ValidationIssue, ...]:
        """Return validation issues for the whole service."""
        return self.validate().issues


def create_service(*, seed: bool = False) -> AnalyticsService:
    """Build a service, optionally seeded with deterministic demo data."""
    service = AnalyticsService()
    if seed:
        for series in demo_series():
            service.put_series(series, label="seed")
        for goal in demo_goals():
            service.set_goal(goal)
        service.create_dashboard(
            "security-overview",
            "Security overview",
            columns=4,
            widgets=(
                Widget(
                    widget_id="findings-by-severity",
                    title="Findings by severity",
                    metric="findings",
                    chart=ChartType.BAR,
                    span=2,
                ),
                Widget(
                    widget_id="mean-cvss",
                    title="Mean CVSS",
                    metric="cvss",
                    chart=ChartType.LINE,
                    span=2,
                ),
                Widget(
                    widget_id="open-tickets",
                    title="Open tickets",
                    metric="tickets",
                    chart=ChartType.SPARKLINE,
                    span=1,
                ),
                Widget(
                    widget_id="severity-share",
                    title="Severity share",
                    metric="findings",
                    chart=ChartType.DONUT,
                    span=1,
                ),
            ),
        )
    return service


def demo_series() -> tuple[MetricSeries, ...]:
    """Return deterministic demo series used by seeds and stories."""
    findings = MetricSeries(
        name="findings",
        unit=MetricUnit.COUNT,
        description="Findings triaged per day",
        samples=(
            _demo_sample(0, 3, "2026-01-05", {"severity": "high"}, "Mon"),
            _demo_sample(1, 5, "2026-01-06", {"severity": "medium"}, "Tue"),
            _demo_sample(2, 4, "2026-01-07", {"severity": "low"}, "Wed"),
            _demo_sample(3, 9, "2026-01-09", {"severity": "high"}, "Fri"),
            _demo_sample(4, 2, "2026-01-12", {"severity": "medium"}, "Mon"),
            _demo_sample(5, 7, "2026-01-13", {"severity": "high"}, "Tue"),
        ),
    )
    cvss = MetricSeries(
        name="cvss",
        unit=MetricUnit.SCORE,
        description="Mean CVSS of the day's findings",
        samples=(
            _demo_sample(0, 5.4, "2026-01-05"),
            _demo_sample(1, 6.1, "2026-01-06"),
            _demo_sample(2, 4.8, "2026-01-07"),
            _demo_sample(3, 7.2, "2026-01-09"),
            _demo_sample(4, 6.6, "2026-01-12"),
            _demo_sample(5, 8.1, "2026-01-13"),
        ),
    )
    tickets = MetricSeries(
        name="tickets",
        unit=MetricUnit.COUNT,
        description="Open remediation tickets",
        samples=tuple(
            _demo_sample(index, value, f"2026-01-{5 + index:02d}")
            for index, value in enumerate((12, 11, 13, 10, 9, 8))
        ),
    )
    return (findings, cvss, tickets)


def demo_goals() -> tuple[Goal, ...]:
    """Return deterministic demo goals."""
    return (
        Goal(goal_id="close-tickets", metric="tickets", target=6, direction=GoalDirection.DECREASE),
        Goal(goal_id="triage-all", metric="findings", target=30, direction=GoalDirection.INCREASE),
    )


def _demo_sample(
    sequence: int,
    value: float,
    date: str,
    dimensions: Mapping[str, str] | None = None,
    label: str = "",
) -> Sample:
    """Build one demo sample."""
    return Sample(
        sequence=sequence,
        value=value,
        date=date,
        label=label,
        dimensions={} if dimensions is None else dimensions,
    )
