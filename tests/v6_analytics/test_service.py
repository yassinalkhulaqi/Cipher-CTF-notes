"""Tests for the analytics service facade."""

from __future__ import annotations

import pytest

from redscribe.v6.analytics.service import (
    AnalyticsError,
    AnalyticsService,
    create_service,
    demo_goals,
    demo_series,
)
from redscribe.v6.analytics.types import (
    AggregationKind,
    ChartType,
    Goal,
    GoalDirection,
    GoalStatus,
    MetricSeries,
    Sample,
    Widget,
)


@pytest.fixture
def service() -> AnalyticsService:
    return create_service(seed=True)


class TestSeed:
    def test_seed_is_deterministic(self) -> None:
        first = create_service(seed=True)
        second = create_service(seed=True)
        assert first.snapshot()["checksum"] == second.snapshot()["checksum"]

    def test_seed_counts(self, service: AnalyticsService) -> None:
        report = service.health_report()
        assert report["status"] == "ok"
        counts = report["counts"]
        assert counts["series"] == 3
        assert counts["dashboards"] == 1
        assert counts["goals"] == 2
        assert service.validate().ok

    def test_demo_models(self) -> None:
        assert len(demo_series()) == 3
        assert len(demo_goals()) == 2
        assert all(isinstance(entry, MetricSeries) for entry in demo_series())
        assert all(isinstance(entry, Goal) for entry in demo_goals())


class TestSeriesOperations:
    def test_put_and_list(self) -> None:
        service = AnalyticsService()
        stored = service.put_series(
            {
                "name": "Latency",
                "unit": "seconds",
                "samples": [{"sequence": 0, "value": 1.5}],
            }
        )
        assert stored.name == "latency"
        assert stored.revision == 1
        assert service.get_series("latency") == stored
        assert service.list_series() == (stored,)

    def test_put_bumps_revision(self) -> None:
        service = AnalyticsService()
        first = service.put_series(MetricSeries(name="latency"))
        second = service.put_series(first.record(2.0))
        assert second.revision == 2

    def test_put_invalid_raises(self) -> None:
        service = AnalyticsService()
        with pytest.raises(AnalyticsError):
            service.put_series({"name": "Bad Name"})
        with pytest.raises(AnalyticsError):
            service.put_series(
                {
                    "name": "latency",
                    "samples": [
                        {"sequence": 1, "value": 1},
                        {"sequence": 1, "value": 2},
                    ],
                }
            )
        with pytest.raises(AnalyticsError):
            service.put_series("nope")  # type: ignore[arg-type]

    def test_record(self, service: AnalyticsService) -> None:
        before = service.require_series("tickets")
        updated = service.record(
            "tickets",
            15,
            date="2026-01-14",
            dimensions={"team": "web"},
            label="Wed",
        )
        assert updated.latest().sequence == before.next_sequence()
        assert updated.latest().value == 15
        assert updated.latest().dimensions == {"team": "web"}
        with pytest.raises(KeyError):
            service.record("missing", 1)

    def test_record_rejects_bad_dimensions(self, service: AnalyticsService) -> None:
        with pytest.raises(ValueError):
            service.record("tickets", 1, dimensions={"Bad Key": "x"})

    def test_remove_series_drops_goals(self, service: AnalyticsService) -> None:
        assert service.remove_series("findings")
        assert service.get_series("findings") is None
        assert tuple(goal.goal_id for goal in service.list_goals()) == ("close-tickets",)
        assert not service.remove_series("findings")

    def test_require_series(self, service: AnalyticsService) -> None:
        assert service.require_series("cvss").name == "cvss"
        with pytest.raises(KeyError):
            service.require_series("missing")


class TestComputations:
    def test_stats(self, service: AnalyticsService) -> None:
        stats = service.series_stats("findings")
        assert stats.count == 6
        assert stats.total == 30

    def test_aggregate(self, service: AnalyticsService) -> None:
        result = service.aggregate("findings", AggregationKind.MEAN)
        assert result.value == 5.0
        assert result.count == 6
        moving = service.aggregate("findings", "moving-average", window=2)
        assert moving.window == 2
        assert len(moving.points) == 5

    def test_aggregate_invalid(self, service: AnalyticsService) -> None:
        with pytest.raises(AnalyticsError):
            service.aggregate("findings", "mode")
        with pytest.raises(KeyError):
            service.aggregate("missing", "mean")

    def test_aggregate_all(self, service: AnalyticsService) -> None:
        results = service.aggregate_all("findings")
        assert len(results) == 8
        assert results[0].kind is AggregationKind.COUNT
        assert results[0].value == 6

    def test_group(self, service: AnalyticsService) -> None:
        result = service.group("findings", "severity")
        assert tuple(group.value for group in result.groups) == ("high", "low", "medium")
        assert result.group("high").count == 3
        with pytest.raises(ValueError):
            service.group("findings", "Bad Key")

    def test_bucket(self, service: AnalyticsService) -> None:
        result = service.bucket("findings", "day")
        assert result.start == "2026-01-05"
        assert result.end == "2026-01-13"
        assert len(result.buckets) == 9
        assert len(result.gaps) == 3
        week = service.bucket("findings", "week")
        assert len(week.buckets) == 2

    def test_bucket_invalid(self, service: AnalyticsService) -> None:
        with pytest.raises(AnalyticsError):
            service.bucket("findings", "hour")
        with pytest.raises(AnalyticsError):
            service.bucket("findings", start="2026-02-01", end="2026-01-01")

    def test_export(self, service: AnalyticsService) -> None:
        csv = service.export("findings", "csv")
        assert csv.splitlines()[0] == "sequence,date,value,label,severity"
        assert service.export("findings", "json").startswith('{"description"')
        with pytest.raises(AnalyticsError):
            service.export("findings", "xml")


class TestGoals:
    def test_list_and_get(self, service: AnalyticsService) -> None:
        assert tuple(goal.goal_id for goal in service.list_goals()) == (
            "close-tickets",
            "triage-all",
        )
        assert service.get_goal("CLOSE-TICKETS") is not None
        assert service.get_goal("missing") is None

    def test_set_goal_replaces(self, service: AnalyticsService) -> None:
        goal = Goal(goal_id="close-tickets", metric="tickets", target=10)
        service.set_goal(goal)
        assert service.get_goal("close-tickets") == goal
        assert len(service.list_goals()) == 2

    def test_set_goal_invalid(self, service: AnalyticsService) -> None:
        with pytest.raises(AnalyticsError):
            service.set_goal({"id": "Bad Id", "metric": "tickets", "target": 1})
        with pytest.raises(AnalyticsError):
            service.set_goal({"id": "g", "metric": "tickets", "target": 0})
        with pytest.raises(AnalyticsError):
            service.set_goal("nope")  # type: ignore[arg-type]

    def test_evaluate_goal(self, service: AnalyticsService) -> None:
        progress = service.evaluate_goal("close-tickets")
        assert progress.current == 8
        assert progress.status is GoalStatus.AT_RISK
        assert progress.direction is GoalDirection.DECREASE
        assert progress.remaining == 2
        triage = service.evaluate_goal("triage-all")
        assert triage.status is GoalStatus.OFF_TRACK
        with pytest.raises(KeyError):
            service.evaluate_goal("missing")

    def test_evaluate_goals_skips_missing_metrics(self, service: AnalyticsService) -> None:
        service.set_goal(Goal(goal_id="orphan", metric="orphan", target=1))
        results = service.evaluate_goals()
        assert tuple(entry.goal_id for entry in results) == (
            "close-tickets",
            "triage-all",
        )

    def test_remove_goal(self, service: AnalyticsService) -> None:
        assert service.remove_goal("triage-all")
        assert not service.remove_goal("triage-all")

    def test_empty_series_goal(self) -> None:
        service = AnalyticsService()
        service.put_series(MetricSeries(name="empty"))
        service.set_goal(Goal(goal_id="g", metric="empty", target=5))
        assert service.evaluate_goal("g").current == 0


class TestDashboards:
    def test_create_and_get(self) -> None:
        service = AnalyticsService()
        dashboard = service.create_dashboard(
            "Main",
            "Main dashboard",
            columns=2,
            widgets=[{"id": "w1", "title": "W", "metric": "latency"}],
        )
        assert dashboard.dashboard_id == "main"
        assert service.get_dashboard("main") == dashboard
        assert service.list_dashboards() == (dashboard,)

    def test_create_invalid(self) -> None:
        service = AnalyticsService()
        with pytest.raises(AnalyticsError):
            service.create_dashboard("main", "")
        with pytest.raises(AnalyticsError):
            service.create_dashboard("main", "Main", columns=0)

    def test_widget_lifecycle(self) -> None:
        service = AnalyticsService()
        service.put_series(MetricSeries(name="latency", samples=(Sample(0, 1),)))
        service.create_dashboard("main", "Main")
        added = service.add_widget(
            "main",
            Widget(widget_id="w1", title="W", metric="latency"),
        )
        assert len(added.widgets) == 1
        moved = service.move_widget("main", "w1", 2, 1)
        assert moved.widget("w1").key == (2, 1, "w1")
        resized = service.resize_widget("main", "w1", 3)
        assert resized.widget("w1").span == 3
        removed = service.remove_widget("main", "w1")
        assert removed.widgets == ()
        with pytest.raises(KeyError):
            service.move_widget("main", "missing", 0, 0)
        with pytest.raises(KeyError):
            service.add_widget("missing", Widget(widget_id="w", title="W", metric="latency"))

    def test_add_widget_invalid(self) -> None:
        service = AnalyticsService()
        service.create_dashboard("main", "Main")
        with pytest.raises(AnalyticsError):
            service.add_widget("main", {"id": "Bad Id", "title": "W", "metric": "latency"})
        with pytest.raises(AnalyticsError):
            service.add_widget("main", "nope")  # type: ignore[arg-type]

    def test_dashboard_view(self, service: AnalyticsService) -> None:
        view = service.dashboard_view("security-overview")
        assert view.rows == 2
        assert len(view.widgets) == 4
        assert len(view.goals) == 2
        first = view.widget("findings-by-severity")
        assert first is not None
        assert first.available
        assert first.geometry is not None
        assert first.geometry.as_dict()["kind"] == "bar"
        donut = view.widget("severity-share")
        assert donut is not None
        assert donut.geometry is not None
        assert donut.geometry.as_dict()["kind"] == "donut"
        assert view.as_dict()["checksum"]
        assert view.widget("missing") is None

    def test_dashboard_view_missing_series(self) -> None:
        service = AnalyticsService()
        service.create_dashboard(
            "main",
            "Main",
            widgets=[Widget(widget_id="w1", title="W", metric="ghost")],
        )
        view = service.dashboard_view("main")
        entry = view.widgets[0]
        assert not entry.available
        assert entry.aggregate.count == 0
        assert "Unknown series" in entry.error

    def test_dashboard_view_geometry_error(self) -> None:
        service = AnalyticsService()
        service.put_series(
            MetricSeries(
                name="signed",
                samples=(Sample(0, -1), Sample(1, 2)),
            )
        )
        service.create_dashboard(
            "main",
            "Main",
            widgets=[
                Widget(
                    widget_id="w1",
                    title="W",
                    metric="signed",
                    chart=ChartType.DONUT,
                )
            ],
        )
        entry = service.dashboard_view("main").widgets[0]
        assert entry.geometry is None
        assert entry.error
        assert service.widget_geometry("main", "w1") is None
        assert service.widget_geometry("main", "missing") is None

    def test_stat_widget_has_no_geometry(self) -> None:
        service = AnalyticsService()
        service.put_series(MetricSeries(name="latency", samples=(Sample(0, 1),)))
        service.create_dashboard(
            "main",
            "Main",
            widgets=[
                Widget(
                    widget_id="w1",
                    title="W",
                    metric="latency",
                    chart=ChartType.STAT,
                )
            ],
        )
        assert service.dashboard_view("main").widgets[0].geometry is None

    def test_remove_dashboard(self, service: AnalyticsService) -> None:
        assert service.remove_dashboard("security-overview")
        assert not service.remove_dashboard("security-overview")


class TestSnapshotAndHealth:
    def test_snapshot_restore_round_trip(self, service: AnalyticsService) -> None:
        snapshot = service.snapshot()
        other = AnalyticsService()
        other.restore(snapshot)
        counts = other.health_report()["counts"]
        assert counts["series"] == 3
        assert counts["dashboards"] == 1
        assert counts["goals"] == 2
        assert other.aggregate("findings", "sum").value == 30
        assert other.get_goal("triage-all") is not None
        assert other.sequence >= 1

    def test_restore_invalid(self, service: AnalyticsService) -> None:
        with pytest.raises(AnalyticsError):
            service.restore([])  # type: ignore[arg-type]
        with pytest.raises(AnalyticsError):
            service.restore({"series": "nope", "dashboards": {}})
        with pytest.raises(AnalyticsError):
            service.restore({"series": {}, "dashboards": {}, "goals": [{"id": "Bad Id"}]})
        with pytest.raises(AnalyticsError):
            service.restore({"series": {}, "dashboards": {}, "sequence": -1})

    def test_restore_bad_goal_entry(self) -> None:
        service = AnalyticsService()
        with pytest.raises(AnalyticsError):
            service.restore({"series": {}, "dashboards": {}, "goals": ["nope"]})

    def test_audit_log(self, service: AnalyticsService) -> None:
        entries = service.audit_log()
        assert entries
        sequences = [entry.sequence for entry in entries]
        assert sequences == sorted(sequences)
        assert sequences == list(range(1, len(sequences) + 1))
        assert entries[0].action == "series.put"
        assert entries[0].as_dict()["target"] == "findings"

    def test_issues_and_clear(self, service: AnalyticsService) -> None:
        assert service.issues() == ()
        service.clear()
        assert service.list_series() == ()
        assert service.list_goals() == ()
        assert service.audit_log() == ()
        assert service.sequence == 0
        assert service.health_report()["status"] == "ok"
