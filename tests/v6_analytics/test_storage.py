"""Tests for revisioned analytics stores."""

from __future__ import annotations

import pytest

from redscribe.v6.analytics.storage import (
    AnalyticsStore,
    DashboardRevision,
    DashboardStore,
    SeriesRevision,
    SeriesStore,
    StoreIntegrityError,
    checksum_of,
    dashboard_ids,
    series_names,
    snapshot_checksum,
    validate_dashboard_name,
    validate_store_name,
)
from redscribe.v6.analytics.types import (
    Dashboard,
    MetricSeries,
    MetricUnit,
    Sample,
    Widget,
)


def series(name: str = "latency", value: float = 1.0) -> MetricSeries:
    return MetricSeries(
        name=name,
        unit=MetricUnit.SECONDS,
        samples=(Sample(sequence=0, value=value, dimensions={"tag": "web"}),),
    )


def dashboard(dashboard_id: str = "main") -> Dashboard:
    return Dashboard(
        dashboard_id=dashboard_id,
        title="Main",
        widgets=(Widget(widget_id="w1", title="Latency", metric="latency"),),
    )


class TestSeriesStore:
    def test_put_and_get(self) -> None:
        store = SeriesStore()
        stored = store.put(series())
        assert stored.revision == 1
        assert store.get("LATENCY") == stored
        assert store.require("latency") == stored
        assert len(store) == 1
        assert "latency" in store
        assert "missing" not in store

    def test_put_bumps_revision(self) -> None:
        store = SeriesStore()
        first = store.put(series())
        second = store.put(first.record(2.0))
        assert second.revision == 2
        assert tuple(entry.revision for entry in store.history("latency")) == (1, 2)
        assert store.history("latency")[1].sample_count == 2

    def test_put_rejects_non_series(self) -> None:
        with pytest.raises(StoreIntegrityError):
            SeriesStore().put("nope")  # type: ignore[arg-type]

    def test_put_many(self) -> None:
        store = SeriesStore()
        stored = store.put_many((series("a"), series("b")))
        assert tuple(entry.name for entry in stored) == ("a", "b")
        assert store.names() == ("a", "b")

    def test_require_missing(self) -> None:
        with pytest.raises(KeyError):
            SeriesStore().require("missing")

    def test_list_by_unit_search(self) -> None:
        store = SeriesStore()
        store.put(series("latency"))
        store.put(MetricSeries(name="count", unit=MetricUnit.COUNT))
        assert tuple(entry.name for entry in store.list()) == ("count", "latency")
        assert tuple(entry.name for entry in store.by_unit("seconds")) == ("latency",)
        assert tuple(entry.name for entry in store.search("LAT")) == ("latency",)
        assert store.search("   ") == ()

    def test_delete(self) -> None:
        store = SeriesStore()
        store.put(series())
        assert store.delete("latency")
        assert not store.delete("latency")
        assert store.get("latency") is None
        assert store.history("latency")[-1].checksum == "deleted"

    def test_validate(self) -> None:
        store = SeriesStore()
        store.put(series())
        assert store.validate() == ()
        assert store.is_valid()

    def test_snapshot_restore_round_trip(self) -> None:
        store = SeriesStore()
        store.put(series("a"))
        store.put(series("b"))
        snapshot = store.snapshot()
        assert snapshot_checksum(snapshot)
        other = SeriesStore()
        other.restore(snapshot)
        assert other.names() == ("a", "b")
        assert other.history("a")[0].revision == 1
        assert other.snapshot()["checksum"] == snapshot["checksum"]

    def test_restore_rejects_bad_payloads(self) -> None:
        store = SeriesStore()
        with pytest.raises(StoreIntegrityError):
            store.restore([])  # type: ignore[arg-type]
        with pytest.raises(StoreIntegrityError):
            store.restore({"series": "nope"})
        with pytest.raises(StoreIntegrityError):
            store.restore({"series": [{"name": "a"}], "history": ["nope"]})
        with pytest.raises(StoreIntegrityError):
            store.restore({"series": [{"name": "a"}, {"name": "a"}], "history": []})

    def test_restore_without_history_is_invalid(self) -> None:
        store = SeriesStore()
        store.restore({"series": [series().as_dict()], "history": []})
        assert not store.is_valid()

    def test_clear(self) -> None:
        store = SeriesStore()
        store.put(series())
        store.clear()
        assert store.names() == ()
        assert store.all_history() == ()

    def test_revision_model(self) -> None:
        revision = SeriesRevision(name="a", revision=1, checksum="x" * 64)
        assert revision.as_dict()["name"] == "a"


class TestDashboardStore:
    def test_put_and_get(self) -> None:
        store = DashboardStore()
        stored = store.put(dashboard())
        assert stored.revision == 1
        assert store.get("MAIN") == stored
        assert store.require("main") == stored
        assert store.ids() == ("main",)
        assert len(store) == 1

    def test_put_bumps_revision(self) -> None:
        store = DashboardStore()
        first = store.put(dashboard())
        second = store.put(first.with_widget(Widget(widget_id="w2", title="B", metric="latency")))
        assert second.revision == 2
        assert tuple(entry.revision for entry in store.history("main")) == (1, 2)

    def test_put_rejects_non_dashboard(self) -> None:
        with pytest.raises(StoreIntegrityError):
            DashboardStore().put({})  # type: ignore[arg-type]

    def test_require_missing(self) -> None:
        with pytest.raises(KeyError):
            DashboardStore().require("missing")

    def test_delete(self) -> None:
        store = DashboardStore()
        store.put(dashboard())
        assert store.delete("main")
        assert not store.delete("main")
        assert store.history("main")[-1].checksum == "deleted"

    def test_validate(self) -> None:
        store = DashboardStore()
        store.put(dashboard())
        assert store.validate() == ()
        assert store.is_valid()

    def test_snapshot_restore(self) -> None:
        store = DashboardStore()
        store.put(dashboard())
        other = DashboardStore()
        other.restore(store.snapshot())
        assert other.ids() == ("main",)
        assert other.get("main") == store.get("main")

    def test_restore_rejects_bad(self) -> None:
        store = DashboardStore()
        with pytest.raises(StoreIntegrityError):
            store.restore("nope")  # type: ignore[arg-type]
        with pytest.raises(StoreIntegrityError):
            store.restore({"dashboards": "nope"})
        with pytest.raises(StoreIntegrityError):
            store.restore({"dashboards": [{"id": "a"}], "history": ["nope"]})
        with pytest.raises(StoreIntegrityError):
            store.restore({"dashboards": [{"id": "a", "title": "A"}, {"id": "a", "title": "B"}]})

    def test_clear(self) -> None:
        store = DashboardStore()
        store.put(dashboard())
        store.clear()
        assert store.ids() == ()
        assert store.all_history() == ()

    def test_revision_model(self) -> None:
        revision = DashboardRevision(dashboard_id="main", revision=1, checksum="x")
        assert revision.as_dict()["dashboard_id"] == "main"


class TestAnalyticsStore:
    def test_counts_and_integrity(self) -> None:
        store = AnalyticsStore()
        store.series.put(series())
        store.dashboards.put(dashboard())
        assert store.counts() == {"series": 1, "dashboards": 1}
        assert store.integrity_check() == ()
        assert store.is_valid()

    def test_snapshot_restore(self) -> None:
        store = AnalyticsStore()
        store.series.put(series())
        store.dashboards.put(dashboard())
        snapshot = store.snapshot()
        other = AnalyticsStore()
        other.restore(snapshot)
        assert other.counts() == {"series": 1, "dashboards": 1}

    def test_restore_rejects_bad(self) -> None:
        store = AnalyticsStore()
        with pytest.raises(StoreIntegrityError):
            store.restore([])  # type: ignore[arg-type]
        with pytest.raises(StoreIntegrityError):
            store.restore({"series": "nope", "dashboards": {}})
        with pytest.raises(StoreIntegrityError):
            store.restore({"series": {"series": [series().as_dict()], "history": []}})

    def test_clear(self) -> None:
        store = AnalyticsStore()
        store.series.put(series())
        store.dashboards.put(dashboard())
        store.clear()
        assert store.counts() == {"series": 0, "dashboards": 0}

    def test_helpers(self) -> None:
        store = AnalyticsStore()
        store.series.put(series("a"))
        store.dashboards.put(dashboard("main"))
        assert series_names(store.series) == ("a",)
        assert dashboard_ids(store.dashboards) == ("main",)
        assert checksum_of({"b": 1, "a": 2}) == '{"a":2,"b":1}'
        assert validate_store_name("latency") == "latency"
        assert validate_dashboard_name("main") == "main"
