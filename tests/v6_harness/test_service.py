"""Tests for harness services: fixtures, properties, goldens, snapshots, runner."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from redscribe.v6.harness.service import (
    DiscardExampleError,
    FixtureFactory,
    GoldenError,
    GoldenFileManager,
    GoldenMode,
    HarnessError,
    HarnessRunner,
    HarnessService,
    PropertyRunner,
    SnapshotAsserter,
    UnknownFixtureError,
    UnknownPropertyError,
    UnknownSuiteError,
    UnknownTargetError,
    build_demo_service,
    demo_targets,
    empty_diff,
    example_count,
    golden_summary,
    merge_sequences,
    property_summary,
    render_report,
    render_report_json,
    render_report_markdown,
    render_report_text,
    restore_payloads,
    snapshot_summary,
    store_payloads,
)
from redscribe.v6.harness.storage import ContentStore, RunStore, StoreError
from redscribe.v6.harness.types import (
    DEFAULT_EXAMPLES,
    ApprovalStatus,
    CaseKind,
    CaseSpec,
    CaseStatus,
    ChoiceGen,
    ConstantGen,
    CoverageBudget,
    FixtureKind,
    FixtureSpec,
    GoldenStatus,
    IntRange,
    ModuleLines,
    PropertySpec,
    ReportFormat,
    RunRecord,
    SuiteReport,
    SuiteSpec,
)
from redscribe.v6.harness.types import (
    TestCaseResult as CaseResult,
)
from redscribe.v6.harness.types import (
    TestFailure as Failure,
)
from redscribe.v6.harness.types import (
    TestReport as Report,
)


def boom() -> None:
    """Raise a deterministic runtime error."""
    raise RuntimeError("boom")


class TestFixtureFactory:
    def _factory(self) -> FixtureFactory:
        factory = FixtureFactory()
        factory.register(
            FixtureSpec(
                name="notes",
                count=2,
                start=3,
                template={"title": "T"},
                overrides={"revision": 2},
                pinned=((4, {"title": "P"}),),
            )
        )
        return factory

    def test_defaults_are_isolated(self) -> None:
        factory = FixtureFactory()
        first = factory.defaults("entity")
        first["tags"].append("mutated")
        second = factory.defaults(FixtureKind.ENTITY)
        assert second["tags"] == ["fixture"]
        assert factory.defaults("event")["topic"] == "harness.fixture"
        assert factory.defaults("document")["body"]["ok"] is True
        assert factory.defaults("command")["category"] == "harness"
        assert factory.defaults("finding")["severity"] == "medium"

    def test_register_and_list(self) -> None:
        factory = self._factory()
        assert tuple(spec.name for spec in factory.specs()) == ("notes",)
        assert factory.spec("notes") is not None
        assert factory.spec("missing") is None
        assert factory.require_spec("notes").count == 2
        with pytest.raises(UnknownFixtureError, match="Unknown fixture spec"):
            factory.require_spec("missing")

    def test_register_rejects_non_spec(self) -> None:
        with pytest.raises(HarnessError, match="requires a FixtureSpec"):
            FixtureFactory().register("notes")  # type: ignore[arg-type]

    def test_register_many_and_unregister(self) -> None:
        factory = FixtureFactory()
        specs = factory.register_many((FixtureSpec(name="b"), FixtureSpec(name="a")))
        assert tuple(spec.name for spec in specs) == ("b", "a")
        assert tuple(spec.name for spec in factory.specs()) == ("a", "b")
        assert factory.unregister("a")
        assert not factory.unregister("a")

    def test_reset_clears_specs_and_counters(self) -> None:
        factory = self._factory()
        factory.next_sequence("entity")
        factory.reset()
        assert factory.specs() == ()
        assert factory.next_sequence("entity") == 1

    def test_build_from_name(self) -> None:
        fixture_set = self._factory().build("notes")
        assert fixture_set.ids() == ("entity-0003", "entity-0004")
        third, fourth = fixture_set.records
        assert third.fields["title"] == "T"
        assert third.fields["revision"] == 2
        assert third.fields["tags"] == ["fixture"]
        assert fourth.fields["title"] == "P"
        assert fixture_set.spec.name == "notes"

    def test_build_from_spec(self) -> None:
        spec = FixtureSpec(name="ad-hoc", kind=FixtureKind.EVENT, count=2, start=1)
        fixture_set = FixtureFactory().build(spec)
        assert fixture_set.ids() == ("event-0001", "event-0002")
        assert all(record.kind is FixtureKind.EVENT for record in fixture_set.records)

    def test_build_one_uses_stateful_sequences(self) -> None:
        factory = FixtureFactory()
        first = factory.build_one("entity")
        second = factory.build_one(FixtureKind.ENTITY)
        event = factory.build_one("event", {"severity": "warning"})
        assert first.id == "entity-0001"
        assert second.id == "entity-0002"
        assert event.id == "event-0001"
        assert event.value("severity") == "warning"

    def test_build_many_is_sorted_and_unique(self) -> None:
        factory = FixtureFactory()
        factory.register(FixtureSpec(name="b", count=1))
        factory.register(FixtureSpec(name="a", count=1))
        built = factory.build_many(["b", "a", "b"])
        assert tuple(entry.spec.name for entry in built) == ("a", "b")

    def test_build_unknown_name(self) -> None:
        with pytest.raises(UnknownFixtureError):
            FixtureFactory().build("missing")


class TestPropertyRunner:
    def _runner(self) -> PropertyRunner:
        runner = PropertyRunner()
        runner.register_target("math.small", lambda value: value < 10)
        runner.register_target("math.always", lambda value: True)
        runner.register_target("math.never", lambda value: False)
        runner.register_target("math.boom", lambda value: (_ for _ in ()).throw(ValueError("bad")))
        runner.register_target(
            "math.discard", lambda value: (_ for _ in ()).throw(DiscardExampleError())
        )
        return runner

    def test_register_and_list(self) -> None:
        runner = self._runner()
        spec = PropertySpec(
            name="small.values",
            target="math.small",
            generators=(("value", IntRange(0, 20)),),
            max_examples=5,
        )
        runner.register(spec)
        runner.register(spec)
        assert runner.specs() == (spec,)
        assert runner.spec("small.values") == spec
        assert runner.spec("missing") is None
        assert runner.require_spec("small.values") == spec
        with pytest.raises(UnknownPropertyError):
            runner.require_spec("missing")

    def test_register_rejects_non_spec(self) -> None:
        with pytest.raises(HarnessError, match="requires a PropertySpec"):
            PropertyRunner().register(1)  # type: ignore[arg-type]

    def test_targets(self) -> None:
        runner = PropertyRunner()
        target = runner.register_target("a", lambda: True)
        assert runner.target("a") is target
        assert runner.require_target("a") is target
        with pytest.raises(UnknownTargetError):
            runner.require_target("missing")
        with pytest.raises(HarnessError, match="cannot be blank"):
            runner.register_target("", lambda: True)
        with pytest.raises(HarnessError, match="must be callable"):
            runner.register_target("b", "nope")  # type: ignore[arg-type]

    def test_passing_property(self) -> None:
        runner = self._runner()
        spec = PropertySpec(
            name="always",
            target="math.always",
            generators=(("value", IntRange(0, 3)),),
            max_examples=7,
        )
        outcome = runner.run(spec)
        assert outcome.ok
        assert outcome.status is CaseStatus.PASSED
        assert outcome.stats.examples == 7
        assert outcome.stats.passed == 7
        assert outcome.stats.failed == 0
        assert outcome.stats.ticks == 7
        assert outcome.counterexample is None
        assert len(outcome.trace) == 7

    def test_trace_is_capped(self) -> None:
        runner = self._runner()
        spec = PropertySpec(
            name="always",
            target="math.always",
            generators=(("value", IntRange(0, 3)),),
            max_examples=30,
        )
        outcome = runner.run(spec)
        assert len(outcome.trace) == 10

    def test_failing_property_shrinks_to_minimum(self) -> None:
        runner = self._runner()
        spec = PropertySpec(
            name="small",
            target="math.small",
            generators=(("value", IntRange(15, 20)),),
            max_examples=10,
        )
        outcome = runner.run(spec)
        assert not outcome.ok
        assert outcome.status is CaseStatus.FAILED
        assert outcome.stats.failed == 1
        counterexample = outcome.counterexample
        assert counterexample is not None
        assert counterexample.minimal_params == {"value": 15}
        assert counterexample.example_index == 1
        assert counterexample.shrink_count > 0
        assert counterexample.message
        assert outcome.stats.shrink_attempts > 0

    def test_target_returning_false(self) -> None:
        runner = self._runner()
        spec = PropertySpec(
            name="never",
            target="math.never",
            generators=(("value", IntRange(0, 1)),),
            max_examples=3,
        )
        outcome = runner.run(spec)
        assert outcome.counterexample is not None
        assert outcome.counterexample.message == "predicate returned False"

    def test_target_raising(self) -> None:
        runner = self._runner()
        spec = PropertySpec(
            name="boom",
            target="math.boom",
            generators=(("value", IntRange(0, 1)),),
            max_examples=3,
        )
        outcome = runner.run(spec)
        assert not outcome.ok
        assert outcome.counterexample is not None
        assert outcome.counterexample.message == "ValueError: bad"

    def test_discarded_examples(self) -> None:
        runner = self._runner()
        spec = PropertySpec(
            name="discard",
            target="math.discard",
            generators=(("value", IntRange(0, 1)),),
            max_examples=4,
        )
        outcome = runner.run(spec)
        assert outcome.ok
        assert outcome.stats.examples == 0
        assert outcome.stats.discarded == 8

    def test_explicit_target_overrides_spec(self) -> None:
        runner = self._runner()
        spec = PropertySpec(
            name="over",
            target="missing.target",
            generators=(("value", IntRange(0, 1)),),
            max_examples=2,
        )
        outcome = runner.run(spec, lambda value: True)
        assert outcome.ok
        assert outcome.stats.examples == 2

    def test_run_by_name(self) -> None:
        runner = self._runner()
        runner.register(
            PropertySpec(
                name="always",
                target="math.always",
                generators=(("value", IntRange(0, 1)),),
                max_examples=2,
            )
        )
        assert runner.run("always").stats.examples == 2

    def test_missing_target(self) -> None:
        runner = PropertyRunner()
        spec = PropertySpec(
            name="orphan",
            target="missing.target",
            generators=(("value", IntRange(0, 1)),),
            max_examples=2,
        )
        with pytest.raises(UnknownTargetError):
            runner.run(spec)

    def test_shrink_limit_zero_skips_shrinking(self) -> None:
        runner = self._runner()
        spec = PropertySpec(
            name="small",
            target="math.small",
            generators=(("value", IntRange(15, 20)),),
            max_examples=5,
            shrink_limit=0,
        )
        outcome = runner.run(spec)
        assert outcome.counterexample is not None
        assert outcome.counterexample.shrink_count == 0
        assert outcome.stats.shrink_attempts == 0


class TestGoldenFileManager:
    def test_missing_then_match(self) -> None:
        manager = GoldenFileManager()
        missing = manager.check("reports/a.json", {"b": 2, "a": 1})
        assert missing.status is GoldenStatus.MISSING
        assert missing.expected is None
        assert missing.diff is not None
        assert manager.received_mapping()["reports/a.json"] == '{"a":1,"b":2}'
        assert manager.approve("reports/a.json")
        matched = manager.check("reports/a.json", {"a": 1, "b": 2})
        assert matched.status is GoldenStatus.MATCH
        assert matched.ok

    def test_mismatch_keeps_baseline(self) -> None:
        manager = GoldenFileManager()
        manager.update("a.txt", {"x": 1})
        result = manager.check("a.txt", {"x": 2})
        assert result.status is GoldenStatus.MISMATCH
        assert not result.ok
        assert result.expected == '{"x":1}'
        assert result.received == '{"x":2}'
        assert result.diff is not None
        assert manager.approved_mapping()["a.txt"] == '{"x":1}'
        assert manager.pending() == ("a.txt",)

    def test_update_mode_writes_baseline(self) -> None:
        manager = GoldenFileManager(mode="update")
        first = manager.check("a.txt", {"x": 1})
        assert first.status is GoldenStatus.UPDATED
        assert manager.approved_mapping()["a.txt"] == '{"x":1}'
        second = manager.check("a.txt", {"x": 1})
        assert second.status is GoldenStatus.MATCH
        third = manager.check("a.txt", {"x": 2})
        assert third.status is GoldenStatus.UPDATED
        assert manager.approved_mapping()["a.txt"] == '{"x":2}'

    def test_update_is_forced_in_compare_mode(self) -> None:
        manager = GoldenFileManager()
        result = manager.update("a.txt", {"x": 1})
        assert result.status is GoldenStatus.UPDATED
        again = manager.update("a.txt", {"x": 1})
        assert again.status is GoldenStatus.MATCH
        text = manager.update_text("b.txt", "hello")
        assert text.status is GoldenStatus.UPDATED
        assert manager.approved_mapping()["b.txt"] == "hello"

    def test_check_text_and_reject(self) -> None:
        manager = GoldenFileManager()
        manager.check_text("a.txt", "hello")
        assert manager.reject("a.txt")
        assert not manager.reject("a.txt")
        assert manager.received_mapping() == {}

    def test_entries_and_checksum(self) -> None:
        manager = GoldenFileManager()
        assert manager.entries() == ()
        assert manager.checksum()
        manager.update("b.txt", "two")
        manager.update("a.txt", "one")
        entries = manager.entries()
        assert tuple(entry.path for entry in entries) == ("a.txt", "b.txt")
        assert entries[0].value() == "one"
        before = manager.checksum()
        manager.update("a.txt", "changed")
        assert manager.checksum() != before
        assert manager.stale() == ()

    def test_check_many_is_sorted(self) -> None:
        manager = GoldenFileManager(mode="update")
        results = manager.check_many({"b.txt": 2, "a.txt": 1})
        assert tuple(result.path for result in results) == ("a.txt", "b.txt")

    def test_check_many_rejects_non_mapping(self) -> None:
        with pytest.raises(GoldenError, match="must be a mapping"):
            GoldenFileManager().check_many([1])  # type: ignore[arg-type]

    def test_check_text_rejects_non_text(self) -> None:
        with pytest.raises(GoldenError, match="must be text"):
            GoldenFileManager().check_text("a.txt", 5)  # type: ignore[arg-type]

    def test_mode_parse(self) -> None:
        assert GoldenMode.parse("COMPARE") is GoldenMode.COMPARE
        assert GoldenMode.parse(GoldenMode.UPDATE) is GoldenMode.UPDATE
        assert GoldenMode.UPDATE.as_dict() == "update"
        with pytest.raises(ValueError, match="Unknown golden mode"):
            GoldenMode.parse("write")

    def test_snapshot_payload(self) -> None:
        manager = GoldenFileManager()
        manager.update("a.txt", "one")
        payload = manager.snapshot()
        assert payload["mode"] == "compare"
        assert payload["revision"] == 2
        assert payload["checksum"] == manager.checksum()


class TestSnapshotAsserter:
    def test_missing_then_approved(self) -> None:
        asserter = SnapshotAsserter()
        first = asserter.assert_value("snap/a.json", {"x": 1})
        assert first.status is ApprovalStatus.MISSING
        assert not first.ok
        assert first.approved is None
        assert asserter.pending() == ("snap/a.json",)
        assert asserter.approve("snap/a.json")
        second = asserter.assert_value("snap/a.json", {"x": 1})
        assert second.status is ApprovalStatus.APPROVED
        assert second.ok
        assert asserter.pending() == ()

    def test_changed_snapshot_needs_review(self) -> None:
        asserter = SnapshotAsserter()
        asserter.assert_value("snap/a.json", {"x": 1})
        asserter.approve("snap/a.json")
        changed = asserter.assert_value("snap/a.json", {"x": 2})
        assert changed.status is ApprovalStatus.RECEIVED
        assert not changed.ok
        assert changed.diff is not None
        assert changed.diff.added == 1
        assert changed.diff.removed == 1
        assert asserter.approve_all() == 1
        assert asserter.assert_value("snap/a.json", {"x": 2}).status is ApprovalStatus.APPROVED

    def test_reject_and_stale(self) -> None:
        asserter = SnapshotAsserter()
        asserter.assert_value("snap/a.json", {"x": 1})
        asserter.approve("snap/a.json")
        assert asserter.reject("snap/a.json")
        assert asserter.stale() == ("snap/a.json",)
        assert asserter.received_mapping() == {}
        assert asserter.approved_mapping() == {"snap/a.json": '{"x":1}'}

    def test_assert_text_and_many(self) -> None:
        asserter = SnapshotAsserter()
        results = asserter.assert_many({"b.txt": 2, "a.txt": 1})
        assert tuple(result.path for result in results) == ("a.txt", "b.txt")
        assert asserter.assert_text("c.txt", "raw").received == "raw"

    def test_invalid_inputs(self) -> None:
        asserter = SnapshotAsserter()
        with pytest.raises(ValueError, match="Path cannot be blank"):
            asserter.assert_value("", 1)
        with pytest.raises(HarnessError, match="must be text"):
            asserter.assert_text("a.txt", 5)  # type: ignore[arg-type]
        with pytest.raises(HarnessError, match="must be a mapping"):
            asserter.assert_many([1])  # type: ignore[arg-type]

    def test_snapshot_payload(self) -> None:
        asserter = SnapshotAsserter()
        asserter.assert_value("snap/a.json", {"x": 1})
        payload = asserter.snapshot()
        assert payload["pending"] == ["snap/a.json"]
        assert payload["revision"] == 1
        assert len(payload["store"]["received"]) == 1


def _sample_report() -> Report:
    cases = (
        CaseResult(
            id="unit.passes",
            suite="unit",
            name="passes",
            status=CaseStatus.PASSED,
            ticks=2,
        ),
        CaseResult(
            id="unit.fails",
            suite="unit",
            name="fails",
            status=CaseStatus.FAILED,
            ticks=3,
            failure=Failure(message="boom", expected="4", actual="5"),
        ),
        CaseResult(
            id="unit.skips",
            suite="unit",
            name="skips",
            status=CaseStatus.SKIPPED,
        ),
    )
    return Report(
        sequence=4,
        seed=9,
        suites=(SuiteReport(id="unit", name="Unit tests", cases=cases),),
    )


class TestReportRendering:
    def test_text(self) -> None:
        text = render_report_text(_sample_report())
        assert text.startswith("RedScribe harness report #4 (seed 9)")
        assert "cases=3 passed=1 failed=1 skipped=1" in text
        assert "[ok] passes (2 ticks)" in text
        assert "[FAIL] fails (3 ticks)" in text
        assert "expected: 4" in text
        assert "actual:   5" in text
        assert text.endswith("RESULT: FAIL")

    def test_text_passing(self) -> None:
        report = Report(
            sequence=1,
            suites=(
                SuiteReport(
                    id="unit",
                    name="Unit",
                    cases=(
                        CaseResult(
                            id="unit.a",
                            suite="unit",
                            name="a",
                            status=CaseStatus.PASSED,
                        ),
                    ),
                ),
            ),
        )
        assert render_report_text(report).endswith("RESULT: PASS")

    def test_json(self) -> None:
        import json

        report = _sample_report()
        rendered = render_report_json(report)
        assert json.loads(rendered) == report.as_dict()
        assert rendered == render_report_json(report)
        assert rendered.index('"seed"') < rendered.index('"suites"')

    def test_markdown(self) -> None:
        markdown = render_report_markdown(_sample_report())
        assert markdown.startswith("# Harness report #4")
        assert "| Suite | Case | Status | Ticks |" in markdown
        assert "| unit | fails | failed | 3 |" in markdown
        assert "## Failures" in markdown
        assert "### unit.fails (failed)" in markdown
        assert "- expected: `4`" in markdown
        assert "result: **FAIL**" in markdown

    def test_markdown_escapes_cells(self) -> None:
        report = Report(
            sequence=1,
            suites=(
                SuiteReport(
                    id="unit",
                    name="Unit",
                    cases=(
                        CaseResult(
                            id="unit.pipe",
                            suite="unit",
                            name="pipe",
                            status=CaseStatus.PASSED,
                        ),
                    ),
                ),
            ),
        )
        assert "| unit | pipe |" in render_report_markdown(report)

    @pytest.mark.parametrize(
        ("fmt", "prefix"),
        [("text", "RedScribe"), ("json", "{"), ("markdown", "#")],
    )
    def test_dispatch(self, fmt: str, prefix: str) -> None:
        assert render_report(_sample_report(), fmt).startswith(prefix)
        assert render_report(_sample_report(), ReportFormat.parse(fmt)).startswith(prefix)

    def test_dispatch_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown report format"):
            render_report(_sample_report(), "yaml")


class TestHarnessRunner:
    def _runner(self) -> HarnessRunner:
        fixtures = FixtureFactory()
        properties = PropertyRunner()
        runner = HarnessRunner(fixtures, properties)
        runner.register_target("math.ok", lambda: 2 + 2)
        runner.register_target("math.false", lambda: False)
        runner.register_target("math.boom", boom)
        runner.register_target("math.value", lambda: {"x": 1})
        runner.register_target(
            "fixture.accept",
            lambda record: record.kind is FixtureKind.ENTITY,
        )
        runner.register_target("fixture.reject", lambda record: False)
        fixtures.register(FixtureSpec(name="notes", count=2))
        properties.register_target("prop.always", lambda value: True)
        properties.register(
            PropertySpec(
                name="always",
                target="prop.always",
                generators=(("value", IntRange(0, 2)),),
                max_examples=3,
            )
        )
        return runner

    def _suite(self, cases: tuple[CaseSpec, ...]) -> SuiteSpec:
        return SuiteSpec(id="unit.core", name="Core", cases=cases)

    def test_register_and_discover_order(self) -> None:
        runner = self._runner()
        first = self._suite((CaseSpec(name="a", target="math.ok"),))
        second = SuiteSpec(
            id="unit.extra", name="Extra", cases=(CaseSpec(name="b", target="math.ok"),)
        )
        assert runner.discover((second, first)) == (second, first)
        assert runner.suites() == (second, first)
        assert runner.suite("unit.core") == first
        assert runner.suite("missing") is None
        assert runner.require_suite("unit.core") == first
        with pytest.raises(UnknownSuiteError):
            runner.require_suite("missing")
        assert runner.unregister("unit.core")
        assert not runner.unregister("unit.core")

    def test_targets(self) -> None:
        runner = self._runner()
        assert runner.target("math.ok") is not None
        with pytest.raises(UnknownTargetError):
            runner.require_target("missing")
        with pytest.raises(HarnessError, match="cannot be blank"):
            runner.register_target("", lambda: True)
        with pytest.raises(HarnessError, match="must be callable"):
            runner.register_target("x", 5)  # type: ignore[arg-type]

    def test_register_rejects_non_suite(self) -> None:
        with pytest.raises(HarnessError, match="requires a SuiteSpec"):
            self._runner().register_suite("unit")  # type: ignore[arg-type]

    def test_run_mixed_cases_in_order(self) -> None:
        runner = self._runner()
        suite = self._suite(
            (
                CaseSpec(name="passes", target="math.ok", ticks=2),
                CaseSpec(name="fails", target="math.false"),
                CaseSpec(name="errors", target="math.boom"),
                CaseSpec(name="expected", target="math.value", expected='{"x":2}'),
                CaseSpec(
                    name="fixtures", target="fixture.accept", mode=CaseKind.FIXTURE, fixture="notes"
                ),
                CaseSpec(
                    name="rejected", target="fixture.reject", mode=CaseKind.FIXTURE, fixture="notes"
                ),
                CaseSpec(
                    name="property",
                    target="prop.always",
                    mode=CaseKind.PROPERTY,
                    property_name="always",
                ),
                CaseSpec(name="skipped", target="math.ok", skip=True),
            )
        )
        suite_report, records = runner.run(suite)
        assert tuple(case.status for case in suite_report.cases) == (
            CaseStatus.PASSED,
            CaseStatus.FAILED,
            CaseStatus.ERROR,
            CaseStatus.FAILED,
            CaseStatus.PASSED,
            CaseStatus.FAILED,
            CaseStatus.PASSED,
            CaseStatus.SKIPPED,
        )
        assert tuple(record.sequence for record in records) == tuple(range(1, 9))
        assert tuple(record.case for record in records) == tuple(case.name for case in suite.cases)
        assert records[0].ticks == 2
        assert records[1].message == "target returned False"
        assert "RuntimeError: boom" in records[2].message
        assert records[3].message == "output does not match the expected text"
        assert records[4].ticks == 2
        assert records[5].message == "target rejected fixture entity-0001"
        assert records[7].ticks == 0
        assert suite_report.ticks == sum(record.ticks for record in records)
        assert suite_report.passed == 3
        assert suite_report.failed == 3
        assert suite_report.errors == 1
        assert suite_report.skipped == 1
        assert not suite_report.ok

    def test_run_assertion_exception_message(self) -> None:
        runner = self._runner()

        def check() -> bool:
            raise AssertionError("specific")

        runner.register_target("check", check)
        suite_report, _ = runner.run(self._suite((CaseSpec(name="a", target="check"),)))
        case = suite_report.cases[0]
        assert case.failure is not None
        assert case.failure.message == "specific"

    def test_run_assertion_without_message(self) -> None:
        runner = self._runner()

        def check() -> bool:
            raise AssertionError

        runner.register_target("check", check)
        suite_report, _ = runner.run(self._suite((CaseSpec(name="a", target="check"),)))
        assert suite_report.cases[0].failure is not None
        assert suite_report.cases[0].failure.message == "assertion failed"

    def test_run_unknown_target(self) -> None:
        runner = self._runner()
        suite_report, _ = runner.run(self._suite((CaseSpec(name="a", target="missing.target"),)))
        case = suite_report.cases[0]
        assert case.status is CaseStatus.ERROR
        assert case.failure is not None
        assert case.failure.path == "target"

    def test_run_fixture_errors(self) -> None:
        runner = self._runner()
        suite_report, _ = runner.run(
            self._suite(
                (
                    CaseSpec(
                        name="a", target="fixture.accept", mode=CaseKind.FIXTURE, fixture="missing"
                    ),
                )
            )
        )
        assert suite_report.cases[0].status is CaseStatus.ERROR
        assert suite_report.cases[0].ticks == 1

    def test_run_fixture_target_raising(self) -> None:
        runner = self._runner()

        def explode(record: Any) -> bool:
            raise AssertionError(f"bad {record.id}")

        runner.register_target("fixture.explode", explode)
        suite_report, _ = runner.run(
            self._suite(
                (
                    CaseSpec(
                        name="a", target="fixture.explode", mode=CaseKind.FIXTURE, fixture="notes"
                    ),
                )
            )
        )
        case = suite_report.cases[0]
        assert case.status is CaseStatus.FAILED
        assert case.ticks == 1
        assert case.failure is not None
        assert case.failure.actual == "entity-0001"
        assert case.failure.message == "bad entity-0001"

    def test_run_fixture_target_error(self) -> None:
        runner = self._runner()

        def explode(record: Any) -> bool:
            raise RuntimeError("kaboom")

        runner.register_target("fixture.explode", explode)
        suite_report, _ = runner.run(
            self._suite(
                (
                    CaseSpec(
                        name="a", target="fixture.explode", mode=CaseKind.FIXTURE, fixture="notes"
                    ),
                )
            )
        )
        case = suite_report.cases[0]
        assert case.status is CaseStatus.ERROR
        assert case.failure is not None
        assert case.failure.message == "RuntimeError: kaboom"

    def test_run_property_errors(self) -> None:
        runner = self._runner()
        suite_report, _ = runner.run(
            self._suite(
                (
                    CaseSpec(
                        name="a",
                        target="prop.always",
                        mode=CaseKind.PROPERTY,
                        property_name="missing",
                    ),
                )
            )
        )
        assert suite_report.cases[0].status is CaseStatus.ERROR

    def test_run_property_failure(self) -> None:
        runner = self._runner()
        runner.properties.register(
            PropertySpec(
                name="fails",
                target="prop.fails",
                generators=(("value", IntRange(15, 20)),),
                max_examples=3,
            )
        )
        runner.properties.register_target("prop.fails", lambda value: value < 10)
        suite_report, _ = runner.run(
            self._suite(
                (
                    CaseSpec(
                        name="a", target="prop.fails", mode=CaseKind.PROPERTY, property_name="fails"
                    ),
                )
            )
        )
        case = suite_report.cases[0]
        assert case.status is CaseStatus.FAILED
        assert case.failure is not None
        assert case.failure.expected == "fails"
        assert case.failure.path == "counterexample"
        assert '"value":15' in case.failure.actual

    def test_run_seed_override_and_unknown_suite(self) -> None:
        runner = self._runner()
        suite = self._suite((CaseSpec(name="a", target="math.ok"),))
        assert runner.run(suite, seed=5)[0].ok
        with pytest.raises(UnknownSuiteError):
            runner.run("missing")
        with pytest.raises(HarnessError, match="seed must be an integer"):
            runner.run(suite, seed="x")  # type: ignore[arg-type]
        with pytest.raises(HarnessError, match="seed must be between"):
            runner.run(suite, seed=-1)


class TestHarnessService:
    def _service(self) -> HarnessService:
        service = HarnessService(seed=3)
        service.register_target("math.ok", lambda: True)
        service.register_target("math.sum", lambda left=0, right=0: left + right)
        service.register_target("math.bounded", lambda left=0, right=0: left + right <= 8)
        service.register_fixture(FixtureSpec(name="notes", count=2))
        service.register_target("fixture.accept", lambda record: record.kind is FixtureKind.ENTITY)
        service.register_property(
            PropertySpec(
                name="sum.commutes",
                target="math.sum",
                generators=(("left", IntRange(0, 5)), ("right", IntRange(0, 5))),
                max_examples=4,
            )
        )
        service.register_property(
            PropertySpec(
                name="sum.bounded",
                target="math.bounded",
                generators=(("left", IntRange(0, 12)), ("right", IntRange(0, 12))),
                max_examples=4,
            )
        )
        service.register_suite(
            SuiteSpec(
                id="unit.smoke",
                name="Smoke",
                cases=(
                    CaseSpec(name="ok", target="math.ok"),
                    CaseSpec(
                        name="fixtures",
                        target="fixture.accept",
                        mode=CaseKind.FIXTURE,
                        fixture="notes",
                    ),
                    CaseSpec(
                        name="property",
                        target="math.sum",
                        mode=CaseKind.PROPERTY,
                        property_name="sum.commutes",
                    ),
                ),
            )
        )
        return service

    def test_register_target_reaches_both_registries(self) -> None:
        service = self._service()
        assert service.runner.target("math.ok") is not None
        assert service.properties.target("math.ok") is not None

    def test_run_suite_records_sequences(self) -> None:
        service = self._service()
        first = service.run_suite("unit.smoke")
        second = service.run_suite(service.runner.require_suite("unit.smoke"))
        assert first.sequence == 1
        assert second.sequence == 2
        assert first.ok
        assert first.report is not None
        assert first.report.summary.cases == 3
        assert service.latest() == second
        assert service.history() == (first, second)

    def test_run_all_in_declaration_order(self) -> None:
        service = self._service()
        service.register_suite(
            SuiteSpec(
                id="unit.extra",
                name="Extra",
                cases=(CaseSpec(name="ok", target="math.ok"),),
            )
        )
        runs = service.run_all()
        assert tuple(run.suite for run in runs) == ("unit.smoke", "unit.extra")
        assert tuple(run.sequence for run in runs) == (1, 2)

    def test_combined_report_merges_runs(self) -> None:
        service = self._service()
        empty = service.combined_report()
        assert empty.sequence == 1
        assert empty.suites == ()
        service.run_suite("unit.smoke")
        service.register_suite(
            SuiteSpec(id="unit.extra", name="Extra", cases=(CaseSpec(name="ok", target="math.ok"),))
        )
        service.run_suite("unit.extra")
        combined = service.combined_report()
        assert combined.sequence == 2
        assert tuple(suite.id for suite in combined.suites) == ("unit.smoke", "unit.extra")
        assert combined.ok

    def test_render_formats(self) -> None:
        service = self._service()
        service.run_suite("unit.smoke")
        assert "RESULT: PASS" in service.render()
        assert service.render("json").startswith("{")
        assert service.render(ReportFormat.MARKDOWN).startswith("# Harness report")

    def test_coverage(self) -> None:
        service = self._service()
        budget = CoverageBudget(
            total_budget=20,
            modules=(ModuleLines(module="harness.types", total=10, covered=9),),
        )
        payload = service.coverage(budget)
        assert payload["covered"] == 9
        assert payload["shares"][0]["module"] == "harness.types"
        with pytest.raises(HarnessError, match="requires a CoverageBudget"):
            service.coverage({"total_budget": 1})  # type: ignore[arg-type]

    def test_validate_and_health(self) -> None:
        service = self._service()
        assert service.validate().ok
        assert service.issues() == ()
        health = service.health_report()
        assert health["status"] == "ok"
        assert health["version"]
        assert health["seed"] == 3
        assert health["fixtures"] == 1
        assert health["properties"] == 2
        assert health["suites"] == 1
        assert health["runs"] == 0
        assert health["latest"] is None
        assert health["issues"] == []
        service.run_suite("unit.smoke")
        health = service.health_report()
        assert health["runs"] == 1
        latest = health["latest"]
        assert isinstance(latest, dict)
        assert latest["suite"] == "unit.smoke"
        assert latest["status"] == "passed"

    def test_seed_validation(self) -> None:
        assert HarnessService(seed=0).seed == 0
        with pytest.raises(HarnessError, match="Seed must be an integer"):
            HarnessService(seed=True)  # type: ignore[arg-type]
        with pytest.raises(HarnessError, match="Seed must be between"):
            HarnessService(seed=-1)

    def test_run_suite_rejects_non_suite(self) -> None:
        service = self._service()
        with pytest.raises(UnknownSuiteError, match="Unknown suite"):
            service.run_suite("missing")

    def test_shared_stores(self) -> None:
        content = ContentStore()
        runs = RunStore()
        service = HarnessService(
            golden=GoldenFileManager(content), snapshots=SnapshotAsserter(content), runs=runs
        )
        service.register_target("math.ok", lambda: True)
        service.register_suite(
            SuiteSpec(id="a.b", name="AB", cases=(CaseSpec(name="ok", target="math.ok"),))
        )
        service.run_suite("a.b")
        assert runs.sequence == 1
        assert service.latest() is runs.latest()


class TestDemoService:
    def test_demo_targets(self) -> None:
        targets = demo_targets()
        assert targets["demo.sum"](left=2, right=3) == 5
        assert targets["demo.sum_commutes"](left=2, right=3) is True
        assert targets["demo.sum_bounded"](left=6, right=6) is False
        registry = targets["demo.registry"]()
        assert registry["version"]
        record = FixtureSpec(name="demo.entities").ids()
        assert record

    def test_demo_smoke_suite_passes(self) -> None:
        service = build_demo_service()
        run = service.run_suite("demo.smoke")
        assert run.ok
        assert run.report is not None
        statuses = tuple(record.status for record in run.records)
        assert statuses == (
            CaseStatus.PASSED,
            CaseStatus.PASSED,
            CaseStatus.PASSED,
            CaseStatus.SKIPPED,
        )
        assert service.validate().ok
        assert service.health_report()["status"] == "ok"

    def test_demo_bounded_property_fails_with_counterexample(self) -> None:
        service = build_demo_service()
        outcome = service.properties.run("sum.bounded")
        assert not outcome.ok
        counterexample = outcome.counterexample
        assert counterexample is not None
        left = int(counterexample.params["left"])
        right = int(counterexample.params["right"])
        assert left + right > 8
        assert 0 <= left <= 12
        assert 0 <= right <= 12

    def test_demo_entities_fixture(self) -> None:
        service = build_demo_service()
        fixture_set = service.fixtures.build("demo.entities")
        assert len(fixture_set.records) == 3
        assert fixture_set.records[0].value("revision") == 2
        assert fixture_set.records[0].value("tags") == ["demo"]


class TestServiceHelpers:
    def test_property_summary(self) -> None:
        runner = PropertyRunner()
        runner.register_target("always", lambda value: True)
        spec = PropertySpec(
            name="always",
            target="always",
            generators=(("value", IntRange(0, 1)),),
            max_examples=2,
        )
        assert "passed=2" in property_summary(runner.run(spec))

    def test_golden_and_snapshot_summaries(self) -> None:
        manager = GoldenFileManager()
        result = manager.check("a.txt", {"x": 1})
        summary = golden_summary(result)
        assert summary.startswith("a.txt: missing")
        assert "+1" in summary
        asserter = SnapshotAsserter()
        assert snapshot_summary(asserter.assert_value("a.txt", 1)).startswith("a.txt: missing")

    def test_empty_diff(self) -> None:
        diff = empty_diff("./a//b.txt")
        assert diff.path == "a/b.txt"
        assert diff.empty

    def test_merge_sequences(self) -> None:
        assert merge_sequences((3, 1), (2, 3), ()) == (1, 2, 3)

    def test_example_count(self) -> None:
        assert example_count() == DEFAULT_EXAMPLES
        specs = (
            PropertySpec(name="a", target="t", generators=(("x", IntRange()),), max_examples=3),
            PropertySpec(name="b", target="t", generators=(("x", IntRange()),), max_examples=5),
        )
        assert example_count(specs) == 8

    def test_store_payloads_round_trip(self) -> None:
        content = ContentStore()
        content.receive("a.txt", "one")
        content.approve("a.txt")
        runs = RunStore()
        runs.record(seed=1, suite="unit", records=())
        payload = store_payloads(content, runs)
        restored_content = ContentStore()
        restored_runs = RunStore()
        restore_payloads(payload, restored_content, restored_runs)
        assert restored_content.approved_mapping() == content.approved_mapping()
        assert restored_runs.sequence == runs.sequence

    def test_restore_payloads_rejects(self) -> None:
        with pytest.raises(StoreError, match="must be a mapping"):
            restore_payloads([], ContentStore(), RunStore())  # type: ignore[arg-type]
        with pytest.raises(StoreError, match="sections must be mappings"):
            restore_payloads({"content": 1, "runs": {}}, ContentStore(), RunStore())

    def test_mapping_choice_generator_is_usable(self) -> None:
        from redscribe.v6.harness.types import MappingGen, PrngState

        spec = MappingGen(
            fields=(
                ("choice", ChoiceGen(("a", "b"))),
                ("constant", ConstantGen("k")),
            )
        )
        _, value = spec.generate(PrngState(seed=1))
        assert value["choice"] in {"a", "b"}
        assert value["constant"] == "k"

    def test_discard_error_is_an_exception(self) -> None:
        with pytest.raises(DiscardExampleError):
            raise DiscardExampleError()

    def test_run_record_mapping(self) -> None:
        record = RunRecord(sequence=1, suite="unit", case="a", status=CaseStatus.PASSED)
        assert isinstance(record.as_dict(), Mapping)
