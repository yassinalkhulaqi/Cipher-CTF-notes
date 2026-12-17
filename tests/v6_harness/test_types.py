"""Tests for immutable v6 testing-harness contracts."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.harness.types import (
    DEFAULT_SEED,
    MAX_SEED,
    ApprovalStatus,
    CaseKind,
    CaseSpec,
    CaseStatus,
    ChoiceGen,
    ConstantGen,
    Counterexample,
    CoverageBudget,
    CoverageShare,
    DiffLine,
    FixtureKind,
    FixtureRecord,
    FixtureSet,
    FixtureSpec,
    GeneratorKind,
    GoldenDiff,
    GoldenEntry,
    GoldenResult,
    GoldenStatus,
    HarnessRun,
    IntRange,
    ListGen,
    MappingGen,
    ModuleLines,
    PrngState,
    PropertyOutcome,
    PropertySpec,
    PropertyStats,
    ReportFormat,
    ReportSummary,
    RunRecord,
    ShrinkStep,
    SnapshotApproval,
    SuiteReport,
    SuiteSpec,
    TextGen,
    describe_generator,
    diff_lines,
    generate,
    generator_depth,
    generator_from_mapping,
    normalize_relative_path,
    sequence_id,
    shrink_candidates,
    stable_checksum,
    text_checksum,
    worst_status,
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


class TestEnums:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("int_range", GeneratorKind.INT_RANGE),
            ("TEXT", GeneratorKind.TEXT),
            (" list ", GeneratorKind.LIST),
            ("choice", GeneratorKind.CHOICE),
            ("MAPPING", GeneratorKind.MAPPING),
            ("constant", GeneratorKind.CONSTANT),
        ],
    )
    def test_generator_kind_parse(self, raw: str, expected: GeneratorKind) -> None:
        assert GeneratorKind.parse(raw) is expected
        assert GeneratorKind.parse(expected) is expected
        assert expected.as_dict() == expected.value

    @pytest.mark.parametrize("raw", ["", "tuple", "ints"])
    def test_generator_kind_rejects_unknown(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Unknown generator kind"):
            GeneratorKind.parse(raw)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("entity", FixtureKind.ENTITY),
            ("EVENT", FixtureKind.EVENT),
            (" document ", FixtureKind.DOCUMENT),
            ("command", FixtureKind.COMMAND),
            ("Finding", FixtureKind.FINDING),
        ],
    )
    def test_fixture_kind_parse(self, raw: str, expected: FixtureKind) -> None:
        assert FixtureKind.parse(raw) is expected

    @pytest.mark.parametrize("raw", ["", "note", "vault"])
    def test_fixture_kind_rejects_unknown(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Unknown fixture kind"):
            FixtureKind.parse(raw)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("passed", CaseStatus.PASSED),
            ("FAILED", CaseStatus.FAILED),
            (" skipped ", CaseStatus.SKIPPED),
            ("error", CaseStatus.ERROR),
        ],
    )
    def test_case_status_parse(self, raw: str, expected: CaseStatus) -> None:
        assert CaseStatus.parse(raw) is expected
        assert expected.as_dict() == expected.value

    @pytest.mark.parametrize("raw", ["", "ok", "pending"])
    def test_case_status_rejects_unknown(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Unknown case status"):
            CaseStatus.parse(raw)

    def test_case_status_rank_and_worst(self) -> None:
        assert CaseStatus.PASSED.rank < CaseStatus.SKIPPED.rank
        assert CaseStatus.SKIPPED.rank < CaseStatus.FAILED.rank
        assert CaseStatus.FAILED.rank < CaseStatus.ERROR.rank
        assert CaseStatus.PASSED.worst("failed") is CaseStatus.FAILED
        assert CaseStatus.ERROR.worst(CaseStatus.PASSED) is CaseStatus.ERROR
        assert worst_status(["passed", "skipped", "failed"]) is CaseStatus.FAILED
        assert worst_status([]) is CaseStatus.PASSED

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("assertion", CaseKind.ASSERTION),
            ("FIXTURE", CaseKind.FIXTURE),
            (" property ", CaseKind.PROPERTY),
        ],
    )
    def test_case_kind_parse(self, raw: str, expected: CaseKind) -> None:
        assert CaseKind.parse(raw) is expected

    @pytest.mark.parametrize("raw", ["", "golden", "snapshot"])
    def test_case_kind_rejects_unknown(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Unknown case kind"):
            CaseKind.parse(raw)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("match", GoldenStatus.MATCH),
            ("MISMATCH", GoldenStatus.MISMATCH),
            (" missing ", GoldenStatus.MISSING),
            ("stale", GoldenStatus.STALE),
            ("updated", GoldenStatus.UPDATED),
        ],
    )
    def test_golden_status_parse(self, raw: str, expected: GoldenStatus) -> None:
        assert GoldenStatus.parse(raw) is expected

    def test_golden_status_ok(self) -> None:
        assert GoldenStatus.MATCH.ok
        assert GoldenStatus.UPDATED.ok
        assert not GoldenStatus.MISMATCH.ok
        assert not GoldenStatus.MISSING.ok
        assert not GoldenStatus.STALE.ok

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("approved", ApprovalStatus.APPROVED),
            ("RECEIVED", ApprovalStatus.RECEIVED),
            (" missing ", ApprovalStatus.MISSING),
            ("stale", ApprovalStatus.STALE),
        ],
    )
    def test_approval_status_parse(self, raw: str, expected: ApprovalStatus) -> None:
        assert ApprovalStatus.parse(raw) is expected

    def test_approval_status_ok(self) -> None:
        assert ApprovalStatus.APPROVED.ok
        assert not ApprovalStatus.RECEIVED.ok
        assert not ApprovalStatus.MISSING.ok
        assert not ApprovalStatus.STALE.ok

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("text", ReportFormat.TEXT),
            ("JSON", ReportFormat.JSON),
            (" markdown ", ReportFormat.MARKDOWN),
        ],
    )
    def test_report_format_parse(self, raw: str, expected: ReportFormat) -> None:
        assert ReportFormat.parse(raw) is expected
        assert expected.as_dict() == expected.value

    @pytest.mark.parametrize("raw", ["", "yaml", "html"])
    def test_report_format_rejects_unknown(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Unknown report format"):
            ReportFormat.parse(raw)


class TestPrng:
    def test_same_seed_replays_the_same_sequence(self) -> None:
        first = PrngState(seed=7)
        second = PrngState(seed=7)
        for _ in range(20):
            first, left = first.next_u64()
            second, right = second.next_u64()
            assert left == right
        assert first == second

    def test_different_seeds_diverge(self) -> None:
        left = PrngState(seed=1).next_u64()[1]
        right = PrngState(seed=2).next_u64()[1]
        assert left != right

    def test_counter_advances_and_is_recorded(self) -> None:
        state = PrngState(seed=3)
        advanced, _ = state.next_u64()
        assert state.counter == 0
        assert advanced.counter == 1
        again, _ = advanced.next_u64()
        assert again.counter == 2

    def test_next_below_is_bounded(self) -> None:
        state = PrngState(seed=11)
        seen: set[int] = set()
        for _ in range(50):
            state, value = state.next_below(4)
            assert 0 <= value < 4
            seen.add(value)
        assert seen == {0, 1, 2, 3}

    def test_next_int_is_inclusive(self) -> None:
        state = PrngState(seed=5)
        low, high = 3, 5
        seen: set[int] = set()
        for _ in range(60):
            state, value = state.next_int(low, high)
            assert low <= value <= high
            seen.add(value)
        assert seen == {3, 4, 5}

    def test_choice_and_shuffle_are_deterministic(self) -> None:
        options = ("a", "b", "c", "d")
        state, chosen = PrngState(seed=9).choice(options)
        assert chosen in options
        shuffled_state, shuffled = state.shuffle(options)
        replay = PrngState(seed=9).choice(options)[0].shuffle(options)
        assert replay == (shuffled_state, shuffled)
        assert sorted(shuffled) == sorted(options)

    def test_shuffle_keeps_empty_and_single_sequences(self) -> None:
        state, empty = PrngState(seed=1).shuffle(())
        assert empty == ()
        assert state == PrngState(seed=1)
        state, single = state.shuffle(["only"])
        assert single == ("only",)

    def test_fork_derives_independent_streams(self) -> None:
        base = PrngState(seed=42)
        left = base.fork(0)
        right = base.fork(1)
        assert left != right
        assert left != base
        assert left.counter == 0
        assert left.next_u64()[1] != right.next_u64()[1]

    def test_as_dict(self) -> None:
        assert PrngState(seed=1, counter=2).as_dict() == {"seed": 1, "counter": 2}

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"seed": -1}, "seed must be between"),
            ({"seed": MAX_SEED + 1}, "seed must be between"),
            ({"seed": True}, "seed must be an integer"),
            ({"counter": -1}, "counter cannot be negative"),
            ({"counter": 1.5}, "counter must be an integer"),
        ],
    )
    def test_invalid_states(self, kwargs: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            PrngState(**kwargs)  # type: ignore[arg-type]

    def test_invalid_bounds(self) -> None:
        with pytest.raises(ValueError, match="Bound must be a positive integer"):
            PrngState().next_below(0)
        with pytest.raises(ValueError, match="Minimum cannot exceed maximum"):
            PrngState().next_int(5, 4)
        with pytest.raises(ValueError, match="Cannot choose from an empty sequence"):
            PrngState().choice(())
        with pytest.raises(ValueError, match="Stream must be a non-negative integer"):
            PrngState().fork(-1)


class TestGenerators:
    def test_int_range_generates_and_shrinks(self) -> None:
        spec = IntRange(2, 20)
        state, value = spec.generate(PrngState(seed=1))
        assert state.counter == 1
        assert 2 <= value <= 20
        candidates = spec.shrink(value)
        assert candidates
        assert candidates[0] == 2
        assert all(2 <= candidate < value for candidate in candidates)
        assert spec.span == 19
        assert spec.describe() == "int[2..20]"
        assert spec.as_dict() == {"kind": "int_range", "minimum": 2, "maximum": 20}
        assert spec.kind is GeneratorKind.INT_RANGE

    def test_int_range_rejects_bad_bounds(self) -> None:
        with pytest.raises(ValueError, match="minimum cannot exceed maximum"):
            IntRange(5, 1)
        with pytest.raises(ValueError, match="bounds must be integers"):
            IntRange(0.0, 1)  # type: ignore[arg-type]

    def test_int_range_shrink_out_of_range(self) -> None:
        assert IntRange(0, 5).shrink(9) == ()

    def test_text_generates_from_alphabet(self) -> None:
        spec = TextGen(alphabet="ab", min_length=2, max_length=4)
        state, value = spec.generate(PrngState(seed=3))
        assert state.counter > 0
        assert 2 <= len(value) <= 4
        assert set(value) <= {"a", "b"}
        assert spec.describe() == "text[2..4] of 2 chars"
        assert spec.kind is GeneratorKind.TEXT
        assert spec.as_dict()["alphabet"] == "ab"

    def test_text_shrinks_to_shorter_and_simpler(self) -> None:
        spec = TextGen(alphabet="ab", min_length=1, max_length=10)
        candidates = spec.shrink("bbbb")
        assert "b" in candidates
        assert any("a" in candidate for candidate in candidates)
        assert all(len(candidate) < 4 or "a" in candidate for candidate in candidates)

    def test_text_rejects_bad_alphabet(self) -> None:
        with pytest.raises(ValueError, match="printable ASCII"):
            TextGen(alphabet="")
        with pytest.raises(ValueError, match="unique"):
            TextGen(alphabet="aa")
        with pytest.raises(ValueError, match="minimum length cannot exceed"):
            TextGen(min_length=4, max_length=2)
        with pytest.raises(ValueError, match="non-negative"):
            TextGen(min_length=-1)

    def test_choice_generates_and_shrinks(self) -> None:
        spec = ChoiceGen(("one", "two", "three"))
        _, value = spec.generate(PrngState(seed=2))
        assert value in {"one", "two", "three"}
        assert spec.shrink("three") == ("one", "two")
        assert spec.shrink("unknown") == ()
        assert spec.describe() == "choice[3]"
        assert spec.kind is GeneratorKind.CHOICE

    def test_choice_rejects_bad_options(self) -> None:
        with pytest.raises(ValueError, match="at least one option"):
            ChoiceGen(())
        with pytest.raises(ValueError, match="unique"):
            ChoiceGen(("a", "a"))
        with pytest.raises(ValueError, match="non-empty strings"):
            ChoiceGen(("a", ""))

    def test_constant_never_advances(self) -> None:
        spec = ConstantGen("fixed")
        state, value = spec.generate(PrngState(seed=4, counter=3))
        assert value == "fixed"
        assert state == PrngState(seed=4, counter=3)
        assert spec.shrink("fixed") == ()
        assert spec.describe() == "const('fixed')"
        assert spec.as_dict() == {"kind": "constant", "value": "fixed"}

    def test_list_generates_and_shrinks(self) -> None:
        spec = ListGen(element=IntRange(0, 4), min_size=1, max_size=3)
        _, value = spec.generate(PrngState(seed=5))
        assert 1 <= len(value) <= 3
        assert all(0 <= item <= 4 for item in value)
        candidates = spec.shrink([3, 4, 2])
        assert candidates
        assert all(len(candidate) <= 3 for candidate in candidates)
        assert any(len(candidate) < 3 for candidate in candidates)
        assert spec.describe() == "list[1..3] of int[0..4]"
        assert spec.kind is GeneratorKind.LIST
        assert spec.as_dict()["element"] == IntRange(0, 4).as_dict()

    def test_list_rejects_bad_configuration(self) -> None:
        with pytest.raises(ValueError, match="element must be a generator"):
            ListGen(element="nope")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="minimum size cannot exceed"):
            ListGen(element=IntRange(), min_size=3, max_size=1)

    def test_list_shrinks_element_when_size_is_minimal(self) -> None:
        spec = ListGen(element=IntRange(0, 9), min_size=1, max_size=1)
        candidates = spec.shrink([8])
        assert candidates
        assert candidates[0][0] < 8

    def test_mapping_generates_and_shrinks(self) -> None:
        spec = MappingGen(
            fields=(
                ("alpha", IntRange(0, 9)),
                ("beta", TextGen(alphabet="ab", max_length=3)),
            )
        )
        _, value = spec.generate(PrngState(seed=6))
        assert set(value) == {"alpha", "beta"}
        assert isinstance(value["alpha"], int)
        assert isinstance(value["beta"], str)
        candidates = spec.shrink({"alpha": 8, "beta": "bb"})
        assert candidates
        assert candidates[0]["alpha"] < 8
        assert spec.describe() == "mapping{alpha,beta}"
        assert spec.kind is GeneratorKind.MAPPING
        assert set(spec.as_dict()["fields"]) == {"alpha", "beta"}

    def test_mapping_rejects_bad_configuration(self) -> None:
        with pytest.raises(ValueError, match="at least one field"):
            MappingGen(())
        with pytest.raises(ValueError, match="unique"):
            MappingGen(fields=(("a", IntRange()), ("a", IntRange())))
        with pytest.raises(ValueError, match="must hold a generator"):
            MappingGen(fields=(("a", "nope"),))  # type: ignore[arg-type]

    def test_generate_and_shrink_dispatch(self) -> None:
        rng = PrngState(seed=8)
        for spec in (
            IntRange(0, 3),
            TextGen(max_length=3),
            ListGen(element=IntRange(0, 2), max_size=2),
            ChoiceGen(("x", "y")),
            MappingGen(fields=(("a", IntRange(0, 2)),)),
            ConstantGen("k"),
        ):
            state, value = generate(spec, rng)
            assert isinstance(state, PrngState)
            shrink_candidates(spec, value)
        assert shrink_candidates(IntRange(0, 3), "text") == ()
        assert shrink_candidates(ConstantGen("k"), "k") == ()

    def test_generator_depth(self) -> None:
        assert generator_depth(IntRange()) == 1
        nested = ListGen(element=MappingGen(fields=(("a", ListGen(element=IntRange())),)))
        assert generator_depth(nested) == 4

    def test_describe(self) -> None:
        assert describe_generator(ChoiceGen(("a",))) == "choice[1]"

    def test_from_mapping_round_trip(self) -> None:
        specs = (
            IntRange(1, 4),
            TextGen(alphabet="abc", min_length=1, max_length=3),
            ChoiceGen(("a", "b")),
            ConstantGen("v"),
            ListGen(element=IntRange(0, 2), min_size=1, max_size=2),
            MappingGen(fields=(("alpha", IntRange(0, 2)), ("beta", ChoiceGen(("x",))))),
        )
        for spec in specs:
            rebuilt = generator_from_mapping(spec.as_dict())
            assert rebuilt == spec

    @pytest.mark.parametrize(
        ("raw", "match"),
        [
            ({}, "Unknown generator kind"),
            ({"kind": "text", "alphabet": 5}, "alphabet must be text"),
            ({"kind": "int_range", "minimum": "low"}, "minimum must be an integer"),
            ({"kind": "choice", "options": "abc"}, "options must be a sequence"),
            ({"kind": "list"}, "requires an element"),
            ({"kind": "mapping", "fields": {}}, "requires a fields mapping"),
            ({"kind": "mapping", "fields": {"a": 1}}, "must be a generator mapping"),
        ],
    )
    def test_from_mapping_rejects(self, raw: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            generator_from_mapping(raw)


class TestPathHelpers:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("reports/summary.txt", "reports/summary.txt"),
            ("./reports//summary.txt", "reports/summary.txt"),
            ("reports\\summary.txt", "reports/summary.txt"),
            ("  a/b.json  ", "a/b.json"),
        ],
    )
    def test_normalize_accepts(self, raw: str, expected: str) -> None:
        assert normalize_relative_path(raw) == expected

    @pytest.mark.parametrize(
        ("raw", "match"),
        [
            ("", "cannot be blank"),
            ("/etc/passwd", "must be relative"),
            ("C:/secrets.txt", "must be relative"),
            ("../escape.txt", "cannot contain"),
            ("a/../../b", "cannot contain"),
            (".", "must name a file"),
            ("a/$bad", "Invalid path segment"),
        ],
    )
    def test_normalize_rejects(self, raw: str, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            normalize_relative_path(raw)

    def test_checksums_are_deterministic(self) -> None:
        value = {"b": 2, "a": [1, 2]}
        assert stable_checksum(value) == stable_checksum({"a": [1, 2], "b": 2})
        assert len(stable_checksum(value)) == 64
        assert text_checksum("abc") == text_checksum("abc")
        assert text_checksum("abc") != text_checksum("abd")
        with pytest.raises(ValueError, match="must be text"):
            text_checksum(5)  # type: ignore[arg-type]

    def test_sequence_id(self) -> None:
        assert sequence_id("entity", 7) == "entity-0007"
        assert sequence_id("req", 0, width=6) == "req-000000"
        with pytest.raises(ValueError, match="prefix cannot be blank"):
            sequence_id("", 1)
        with pytest.raises(ValueError, match="non-negative"):
            sequence_id("x", -1)


class TestFixtureModels:
    def test_spec_defaults_and_ids(self) -> None:
        spec = FixtureSpec(name="notes")
        assert spec.kind is FixtureKind.ENTITY
        assert spec.count == 1
        assert spec.start == 1
        assert spec.end == 1
        assert spec.ids() == ("entity-0001",)

    def test_spec_merges_overrides(self) -> None:
        spec = FixtureSpec(
            name="notes",
            count=3,
            start=2,
            template={"title": "template", "tags": ["t"]},
            overrides={"title": "shared"},
            pinned=((3, {"title": "pinned"}),),
        )
        assert spec.end == 4
        assert spec.overrides_for(2) == {"title": "shared", "tags": ["t"]}
        assert spec.overrides_for(3) == {"title": "pinned", "tags": ["t"]}
        assert spec.ids() == ("entity-0002", "entity-0003", "entity-0004")

    def test_spec_with_override(self) -> None:
        spec = FixtureSpec(name="notes")
        updated = spec.with_override("status", "open")
        assert updated.overrides == {"status": "open"}
        assert spec.overrides == {}
        assert updated is not spec

    def test_spec_round_trip(self) -> None:
        spec = FixtureSpec(
            name="events",
            kind=FixtureKind.EVENT,
            count=2,
            start=5,
            template={"severity": "warning"},
            overrides={"topic": "harness.demo"},
            pinned=((5, {"severity": "error"}),),
        )
        assert FixtureSpec.from_dict(spec.as_dict()) == spec

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"name": "Bad Name"}, "Invalid fixture name"),
            ({"name": "notes", "count": 0}, "count must be between"),
            ({"name": "notes", "count": 1000}, "count must be between"),
            ({"name": "notes", "start": 0}, "start must be a positive"),
            ({"name": "notes", "template": []}, "template must be a mapping"),
            ({"name": "notes", "pinned": ((0, {}),)}, "out of range"),
            ({"name": "notes", "count": 2, "pinned": ((1, {}), (1, {}))}, "Duplicate pinned"),
            ({"name": "notes", "pinned": ((1, []),)}, "Pinned override must be a mapping"),
        ],
    )
    def test_spec_rejects(self, kwargs: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            FixtureSpec(**kwargs)  # type: ignore[arg-type]

    def test_spec_from_dict_rejects(self) -> None:
        with pytest.raises(ValueError, match="requires a name"):
            FixtureSpec.from_dict({})
        with pytest.raises(ValueError, match="pinned overrides must be a sequence"):
            FixtureSpec.from_dict({"name": "notes", "pinned": "nope"})
        with pytest.raises(ValueError, match="requires an integer index"):
            FixtureSpec.from_dict({"name": "notes", "pinned": [{"index": "x"}]})

    def test_record(self) -> None:
        record = FixtureRecord(
            id="entity-0001",
            sequence=1,
            kind=FixtureKind.ENTITY,
            fields={"title": "Note", "tags": ["a"]},
        )
        assert record.value("title") == "Note"
        assert record.value("missing", "fallback") == "fallback"
        updated = record.with_field("title", "Renamed")
        assert updated.value("title") == "Renamed"
        assert record.value("title") == "Note"
        assert updated.as_dict()["kind"] == "entity"
        with pytest.raises(FrozenInstanceError):
            record.id = "other"  # type: ignore[misc]

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"id": "", "sequence": 1}, "Invalid fixture record id"),
            ({"id": "entity-1", "sequence": 0}, "sequence must be positive"),
            ({"id": "entity-1", "sequence": 1, "fields": []}, "fields must be a mapping"),
        ],
    )
    def test_record_rejects(self, kwargs: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            FixtureRecord(kind=FixtureKind.ENTITY, **kwargs)  # type: ignore[arg-type]

    def test_set_lookups_and_checksum(self) -> None:
        spec = FixtureSpec(name="notes", count=2, overrides={"title": "x"})
        records = (
            FixtureRecord(id="entity-0001", sequence=1, kind=FixtureKind.ENTITY),
            FixtureRecord(id="entity-0002", sequence=2, kind=FixtureKind.ENTITY),
        )
        fixture_set = FixtureSet(spec=spec, records=records)
        assert fixture_set.ids() == ("entity-0001", "entity-0002")
        assert fixture_set.by_id("entity-0002") == records[1]
        assert fixture_set.by_id("missing") is None
        assert fixture_set.by_kind("ENTITY") == records
        assert fixture_set.by_kind(FixtureKind.EVENT) == ()
        assert len(fixture_set.checksum()) == 64
        payload = fixture_set.as_dict()
        assert payload["checksum"] == fixture_set.checksum()
        assert len(payload["records"]) == 2

    def test_set_rejects(self) -> None:
        spec = FixtureSpec(name="notes")
        duplicate = (
            FixtureRecord(id="entity-0001", sequence=1, kind=FixtureKind.ENTITY),
            FixtureRecord(id="entity-0001", sequence=2, kind=FixtureKind.ENTITY),
        )
        with pytest.raises(ValueError, match="unique ids"):
            FixtureSet(spec=spec, records=duplicate)
        with pytest.raises(ValueError, match="kind must match"):
            FixtureSet(
                spec=spec,
                records=(FixtureRecord(id="event-0001", sequence=1, kind=FixtureKind.EVENT),),
            )
        with pytest.raises(ValueError, match="requires a FixtureSpec"):
            FixtureSet(spec="notes")  # type: ignore[arg-type]


class TestGoldenModels:
    def test_entry(self) -> None:
        entry = GoldenEntry.of("reports/a.json", {"b": 1, "a": 2})
        assert entry.content == '{"a":2,"b":1}'
        assert entry.value() == {"a": 2, "b": 1}
        assert entry.matches(entry.content)
        assert not entry.matches("{}")
        assert entry.checksum == text_checksum(entry.content)
        assert entry.as_dict()["path"] == "reports/a.json"

    def test_entry_normalizes_path_and_rejects_bad_checksum(self) -> None:
        entry = GoldenEntry(path="./a//b.txt", content="hello")
        assert entry.path == "a/b.txt"
        with pytest.raises(ValueError, match="checksum mismatch"):
            GoldenEntry(path="a.txt", content="hello", checksum="0" * 64)
        with pytest.raises(ValueError, match="content must be text"):
            GoldenEntry(path="a.txt", content=5)  # type: ignore[arg-type]

    def test_diff_line(self) -> None:
        for change, kind in ((" ", "context"), ("-", "removed"), ("+", "added"), ("@", "header")):
            line = DiffLine(change=change, text="x")
            assert line.kind == kind
            assert line.as_dict() == {"change": change, "text": "x"}
        with pytest.raises(ValueError, match="Invalid diff marker"):
            DiffLine(change="!", text="x")

    def test_diff_lines_changes(self) -> None:
        diff = diff_lines("reports/a.txt", "one\ntwo\nthree", "one\nTWO\nthree\nfour")
        assert diff.path == "reports/a.txt"
        assert diff.added == 2
        assert diff.removed == 1
        assert not diff.empty
        rendered = diff.render()
        assert rendered.startswith("@@ reports/a.txt @@")
        assert "-two" in rendered
        assert "+TWO" in rendered
        assert "+four" in rendered
        assert " one" in rendered
        assert diff.as_dict()["added"] == 2

    def test_diff_lines_empty(self) -> None:
        diff = diff_lines("a.txt", "same", "same")
        assert diff.empty
        assert diff.added == 0
        assert diff.removed == 0
        assert GoldenDiff(path="a.txt").empty

    def test_diff_is_bounded(self) -> None:
        left = "\n".join(f"line {index}" for index in range(400))
        right = "\n".join(f"other {index}" for index in range(400))
        diff = diff_lines("big.txt", left, right)
        assert any(line.text == "… (truncated)" for line in diff.lines)

    def test_result(self) -> None:
        result = GoldenResult(
            path="./reports/a.txt",
            status="match",
            received="x",
            expected="x",
        )
        assert result.ok
        assert result.status is GoldenStatus.MATCH
        assert result.path == "reports/a.txt"
        assert result.as_dict()["ok"] is True
        missing = GoldenResult(path="a.txt", status=GoldenStatus.MISSING, received="x")
        assert not missing.ok
        assert missing.as_dict()["diff"] is None

    def test_snapshot_approval(self) -> None:
        approval = SnapshotApproval(
            path="snapshots/a.json",
            received="{}",
            status="approved",
            approved="{}",
        )
        assert approval.ok
        assert approval.as_dict()["approved"] == "{}"
        pending = SnapshotApproval(path="snapshots/b.json", received="{}", status="missing")
        assert not pending.ok


class ReportModels:
    def test_failure(self) -> None:
        failure = Failure(
            message="boom",
            expected="4",
            actual="5",
            path="cases[0]",
        )
        assert failure.as_dict()["message"] == "boom"
        assert Failure.from_dict(failure.as_dict()) == failure
        with pytest.raises(ValueError, match="cannot be blank"):
            Failure(message=" ")
        with pytest.raises(ValueError, match="must be a mapping"):
            Failure.from_dict([])  # type: ignore[arg-type]

    def _case(self, name: str = "adds", **overrides: object) -> CaseResult:
        values: dict[str, object] = {
            "id": f"unit.{name}",
            "suite": "unit",
            "name": name,
            "status": CaseStatus.PASSED,
            "ticks": 2,
        }
        values.update(overrides)
        return CaseResult(**values)  # type: ignore[arg-type]

    def test_case_result(self) -> None:
        case = self._case()
        assert case.passed
        assert not case.failed
        assert not case.skipped
        assert not case.errored
        assert case.as_dict()["status"] == "passed"
        assert CaseResult.from_dict(case.as_dict()) == case
        failed = self._case(
            status=CaseStatus.FAILED,
            failure=Failure(message="boom"),
        )
        assert failed.failed
        assert not failed.passed
        skipped = self._case(status="skipped")
        assert skipped.skipped
        errored = self._case(status="error")
        assert errored.errored

    @pytest.mark.parametrize(
        ("overrides", "match"),
        [
            ({"id": ""}, "Invalid case id"),
            ({"suite": ""}, "suite cannot be blank"),
            ({"name": ""}, "name cannot be blank"),
            ({"ticks": -1}, "ticks must be a non-negative"),
            ({"status": "passed", "failure": Failure(message="x")}, "cannot carry a failure"),
        ],
    )
    def test_case_result_rejects(self, overrides: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            self._case(**overrides)

    def test_suite_report(self) -> None:
        cases = (
            self._case("a"),
            self._case("b", status=CaseStatus.FAILED, failure=Failure(message="x")),
            self._case("c", status=CaseStatus.SKIPPED, ticks=0),
            self._case("d", status=CaseStatus.ERROR, failure=Failure(message="y")),
        )
        suite = SuiteReport(id="unit", name="Unit", cases=cases)
        assert suite.ticks == 6
        assert suite.passed == 1
        assert suite.failed == 1
        assert suite.skipped == 1
        assert suite.errors == 1
        assert not suite.ok
        assert suite.status is CaseStatus.ERROR
        assert suite.case("unit.a") == cases[0]
        assert suite.case("missing") is None
        assert SuiteReport.from_dict(suite.as_dict()) == suite
        assert SuiteReport(id="unit", name="Unit").status is CaseStatus.PASSED

    def test_suite_report_rejects_foreign_case(self) -> None:
        with pytest.raises(ValueError, match="does not belong"):
            SuiteReport(id="other", name="Other", cases=(self._case(),))
        with pytest.raises(ValueError, match="id cannot be blank"):
            SuiteReport(id="", name="X")
        with pytest.raises(ValueError, match="cases must be a sequence"):
            SuiteReport.from_dict({"id": "unit", "name": "Unit", "cases": "nope"})

    def test_summary(self) -> None:
        summary = ReportSummary(suites=1, cases=4, passed=3, failed=1, ticks=9)
        assert not summary.ok
        assert summary.pass_ratio == 0.75
        assert summary.as_dict()["ok"] is False
        assert ReportSummary().ok
        assert ReportSummary().pass_ratio == 1.0
        with pytest.raises(ValueError, match="non-negative"):
            ReportSummary(cases=-1)

    def test_report(self) -> None:
        cases = (
            self._case("a"),
            self._case("b", status=CaseStatus.FAILED, failure=Failure(message="x")),
        )
        suite = SuiteReport(id="unit", name="Unit", cases=cases)
        report = Report(sequence=2, seed=7, suites=(suite,))
        summary = report.summary
        assert summary.suites == 1
        assert summary.cases == 2
        assert summary.passed == 1
        assert summary.failed == 1
        assert not report.ok
        assert report.suite("unit") == suite
        assert report.suite("missing") is None
        assert report.case("unit.b") == cases[1]
        assert report.case("missing") is None
        assert report.failures() == (cases[1],)
        assert Report.from_dict(report.as_dict()) == report
        assert Report(sequence=1, suites=(suite,)).ok is False

    def test_report_rejects(self) -> None:
        suite = SuiteReport(id="unit", name="Unit")
        with pytest.raises(ValueError, match="sequence must be positive"):
            Report(sequence=0)
        with pytest.raises(ValueError, match="seed must be between"):
            Report(sequence=1, seed=-1)
        with pytest.raises(ValueError, match="suites must be unique"):
            Report(sequence=1, suites=(suite, suite))
        with pytest.raises(ValueError, match="suites must be a sequence"):
            Report.from_dict({"sequence": 1, "suites": "nope"})

    def test_report_merged(self) -> None:
        first = Report(
            sequence=1,
            seed=1,
            suites=(SuiteReport(id="a", name="A", cases=(self._case(),)),),
        )
        second = Report(
            sequence=3,
            seed=2,
            suites=(
                SuiteReport(id="a", name="A", cases=(self._case("z"),)),
                SuiteReport(id="b", name="B"),
            ),
        )
        merged = first.merged(second)
        assert merged.sequence == 3
        assert merged.seed == 2
        assert tuple(suite.id for suite in merged.suites) == ("a", "b")
        assert merged.suite("a") == first.suites[0]


class TestCoverageModels:
    def test_module_lines(self) -> None:
        module = ModuleLines(module="core.engine", total=10, covered=7)
        assert module.uncovered == 3
        assert module.ratio == 0.7
        assert module.as_dict()["ratio"] == 0.7
        assert ModuleLines(module="empty", total=0, covered=0).ratio == 1.0

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"module": "Bad Name", "total": 1, "covered": 0}, "Invalid module name"),
            ({"module": "a", "total": -1, "covered": 0}, "non-negative"),
            ({"module": "a", "total": 1, "covered": 2}, "cannot exceed total"),
        ],
    )
    def test_module_lines_rejects(self, kwargs: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            ModuleLines(**kwargs)  # type: ignore[arg-type]

    def test_share(self) -> None:
        share = CoverageShare(
            module="a",
            total=10,
            covered=5,
            share=0.5,
            ratio=0.5,
            within_floor=False,
        )
        assert share.as_dict()["within_floor"] is False

    def _budget(self) -> CoverageBudget:
        return CoverageBudget(
            total_budget=12,
            minimum_ratio=0.6,
            modules=(
                ModuleLines(module="alpha", total=10, covered=8),
                ModuleLines(module="beta", total=10, covered=2),
                ModuleLines(module="gamma", total=5, covered=5),
            ),
        )

    def test_budget_metrics(self) -> None:
        budget = self._budget()
        assert budget.total == 25
        assert budget.covered == 15
        assert budget.uncovered == 10
        assert budget.ratio == 0.6
        assert budget.remaining == 0
        assert budget.over_budget
        assert budget.meets_floor

    def test_budget_shares_are_sorted(self) -> None:
        shares = self._budget().shares()
        assert [entry.module for entry in shares] == ["alpha", "gamma", "beta"]
        assert shares[0].share == 0.5333
        assert shares[0].within_floor
        assert not shares[-1].within_floor

    def test_budget_violations(self) -> None:
        messages = self._budget().violations()
        assert any("exceed budget" in message for message in messages)
        assert any("module beta" in message for message in messages)
        strict = CoverageBudget(total_budget=100, minimum_ratio=0.9, modules=self._budget().modules)
        assert any("below the floor" in message for message in strict.violations())

    def test_budget_ranked_and_with_module(self) -> None:
        budget = self._budget()
        assert budget.ranked()[0].module == "beta"
        updated = budget.with_module(ModuleLines(module="beta", total=10, covered=10))
        assert updated.covered == 23
        assert updated.with_module(ModuleLines(module="delta", total=1, covered=1)).total == 26

    def test_budget_round_trip(self) -> None:
        budget = self._budget()
        rebuilt = CoverageBudget.from_dict(budget.as_dict())
        assert rebuilt.total_budget == budget.total_budget
        assert rebuilt.minimum_ratio == budget.minimum_ratio
        assert rebuilt.modules == budget.modules
        payload = budget.as_dict()
        assert payload["over_budget"] is True
        assert len(payload["shares"]) == 3

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"total_budget": -1}, "non-negative"),
            ({"total_budget": 1, "minimum_ratio": 2.0}, "between 0 and 1"),
            ({"total_budget": 1, "minimum_ratio": "high"}, "must be numeric"),
            (
                {
                    "total_budget": 1,
                    "modules": (
                        ModuleLines(module="a", total=1, covered=1),
                        ModuleLines(module="a", total=1, covered=1),
                    ),
                },
                "must be unique",
            ),
        ],
    )
    def test_budget_rejects(self, kwargs: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            CoverageBudget(**kwargs)  # type: ignore[arg-type]

    def test_budget_from_dict_rejects(self) -> None:
        with pytest.raises(ValueError, match="modules must be a sequence"):
            CoverageBudget.from_dict({"total_budget": 1, "modules": "nope"})
        with pytest.raises(ValueError, match="module entries must be mappings"):
            CoverageBudget.from_dict({"total_budget": 1, "modules": [1]})


class TestPropertyModels:
    def test_spec(self) -> None:
        spec = PropertySpec(
            name="math.commutes",
            target="math.add",
            generators=(("left", IntRange(0, 5)), ("right", IntRange(0, 5))),
            max_examples=10,
            tags=("fast", "math"),
        )
        assert spec.parameter_names == ("left", "right")
        assert spec.generator("left") == IntRange(0, 5)
        assert spec.generator("missing") is None
        assert PropertySpec.from_dict(spec.as_dict()) == spec
        assert spec.as_dict()["generators"]["left"]["kind"] == "int_range"

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            (
                {"name": "Bad", "target": "t", "generators": (("a", IntRange()),)},
                "Invalid property name",
            ),
            (
                {"name": "p", "target": "Bad", "generators": (("a", IntRange()),)},
                "Invalid property target",
            ),
            ({"name": "p", "target": "t", "generators": ()}, "at least one generator"),
            (
                {"name": "p", "target": "t", "generators": (("a", IntRange()), ("a", IntRange()))},
                "parameter names must be unique",
            ),
            (
                {"name": "p", "target": "t", "generators": (("a", IntRange()),), "max_examples": 0},
                "examples must be between",
            ),
            (
                {"name": "p", "target": "t", "generators": (("a", IntRange()),), "seed": -1},
                "seed must be between",
            ),
            (
                {
                    "name": "p",
                    "target": "t",
                    "generators": (("a", IntRange()),),
                    "shrink_limit": 1000,
                },
                "Shrink limit",
            ),
            (
                {
                    "name": "p",
                    "target": "t",
                    "generators": (("a", IntRange()),),
                    "tags": tuple(f"t{index}" for index in range(9)),
                },
                "at most",
            ),
        ],
    )
    def test_spec_rejects(self, kwargs: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            PropertySpec(**kwargs)  # type: ignore[arg-type]

    def test_spec_from_dict_rejects(self) -> None:
        with pytest.raises(ValueError, match="generators mapping"):
            PropertySpec.from_dict({"name": "p", "target": "t"})
        with pytest.raises(ValueError, match="must be a mapping"):
            PropertySpec.from_dict(
                {"name": "p", "target": "t", "generators": {"a": 1}},
            )

    def test_shrink_step_and_counterexample(self) -> None:
        step = ShrinkStep(attempt=1, params={"left": 2}, message="boom")
        assert step.as_dict()["attempt"] == 1
        counterexample = Counterexample(
            params={"left": 2, "right": 3},
            example_index=4,
            shrink_steps=(step,),
            message="boom",
        )
        assert counterexample.shrink_count == 1
        assert counterexample.minimal_params == {"left": 2, "right": 3}
        payload = counterexample.as_dict()
        assert payload["shrink_count"] == 1
        assert payload["params"] == {"left": 2, "right": 3}
        with pytest.raises(ValueError, match="index must be positive"):
            Counterexample(params={}, example_index=0)
        with pytest.raises(ValueError, match="steps must be ShrinkStep"):
            Counterexample(params={}, example_index=1, shrink_steps=("x",))  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="attempt must be positive"):
            ShrinkStep(attempt=0, params={})

    def test_stats(self) -> None:
        stats = PropertyStats(
            examples=5, passed=4, failed=1, discarded=2, shrink_attempts=3, ticks=8
        )
        assert not stats.ok
        assert stats.attempts == 7
        assert stats.as_dict()["ok"] is False
        assert PropertyStats().ok
        with pytest.raises(ValueError, match="non-negative"):
            PropertyStats(examples=-1)

    def test_outcome(self) -> None:
        spec = PropertySpec(
            name="p",
            target="t",
            generators=(("a", IntRange()),),
        )
        outcome = PropertyOutcome(
            spec=spec,
            status=CaseStatus.FAILED,
            stats=PropertyStats(examples=1, failed=1),
            counterexample=Counterexample(params={"a": 0}, example_index=1),
            trace=({"a": 0},),
        )
        assert not outcome.ok
        payload = outcome.as_dict()
        assert payload["status"] == "failed"
        assert payload["trace"] == [{"a": 0}]
        passed = PropertyOutcome(spec=spec, status="passed", stats=PropertyStats())
        assert passed.ok
        with pytest.raises(ValueError, match="cannot carry a counterexample"):
            PropertyOutcome(
                spec=spec,
                status=CaseStatus.PASSED,
                stats=PropertyStats(),
                counterexample=Counterexample(params={}, example_index=1),
            )


class TestSuiteModels:
    def test_case_spec(self) -> None:
        case = CaseSpec(name="adds", target="math.add")
        assert case.mode is CaseKind.ASSERTION
        assert CaseSpec.from_dict(case.as_dict()) == case
        fixture = CaseSpec(
            name="builds",
            target="fixture.accept",
            mode="fixture",
            fixture="notes",
        )
        assert fixture.mode is CaseKind.FIXTURE
        prop = CaseSpec(
            name="prop",
            target="prop.check",
            mode=CaseKind.PROPERTY,
            property_name="math.commutes",
        )
        assert prop.as_dict()["property"] == "math.commutes"

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"name": "Bad", "target": "t"}, "Invalid case name"),
            ({"name": "a", "target": "Bad"}, "Invalid case target"),
            ({"name": "a", "target": "t", "ticks": 0}, "ticks must be a positive"),
            ({"name": "a", "target": "t", "mode": "fixture"}, "require a fixture name"),
            ({"name": "a", "target": "t", "mode": "property"}, "require a property name"),
            (
                {"name": "a", "target": "t", "fixture": "notes"},
                "cannot name fixtures",
            ),
        ],
    )
    def test_case_spec_rejects(self, kwargs: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            CaseSpec(**kwargs)  # type: ignore[arg-type]

    def test_suite_spec(self) -> None:
        suite = SuiteSpec(
            id="unit.core",
            name="Core unit tests",
            cases=(CaseSpec(name="a", target="t.a"), CaseSpec(name="b", target="t.b", ticks=3)),
            tags=("fast", "fast"),
        )
        assert suite.ticks == 4
        assert suite.case("a") == suite.cases[0]
        assert suite.case("missing") is None
        assert suite.tags == ("fast",)
        assert SuiteSpec.from_dict(suite.as_dict()) == suite
        assert suite.as_dict()["ticks"] == 4

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            (
                {"id": "Bad", "name": "X", "cases": (CaseSpec(name="a", target="t"),)},
                "Invalid suite id",
            ),
            (
                {"id": "a", "name": " ", "cases": (CaseSpec(name="a", target="t"),)},
                "name cannot be blank",
            ),
            ({"id": "a", "name": "X", "cases": ()}, "at least one case"),
            (
                {
                    "id": "a",
                    "name": "X",
                    "cases": (CaseSpec(name="a", target="t"), CaseSpec(name="a", target="u")),
                },
                "case names must be unique",
            ),
            (
                {"id": "a", "name": "X", "cases": (CaseSpec(name="a", target="t"),), "seed": -1},
                "seed must be between",
            ),
        ],
    )
    def test_suite_spec_rejects(self, kwargs: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            SuiteSpec(**kwargs)  # type: ignore[arg-type]

    def test_suite_spec_from_dict_rejects(self) -> None:
        with pytest.raises(ValueError, match="cases must be a sequence"):
            SuiteSpec.from_dict({"id": "a", "name": "X", "cases": "nope"})


class TestRunModels:
    def test_run_record(self) -> None:
        record = RunRecord(sequence=1, suite="unit", case="adds", status="passed", ticks=2)
        assert record.status is CaseStatus.PASSED
        assert RunRecord.from_dict(record.as_dict()) == record
        assert record.as_dict()["status"] == "passed"

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"sequence": 0, "suite": "s", "case": "c"}, "sequence must be positive"),
            ({"sequence": 1, "suite": "", "case": "c"}, "suite cannot be blank"),
            ({"sequence": 1, "suite": "s", "case": ""}, "case cannot be blank"),
            (
                {"sequence": 1, "suite": "s", "case": "c", "ticks": -1},
                "ticks must be a non-negative",
            ),
        ],
    )
    def test_run_record_rejects(self, kwargs: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            RunRecord(status=CaseStatus.PASSED, **kwargs)  # type: ignore[arg-type]

    def _run(self, **overrides: object) -> HarnessRun:
        records = (
            RunRecord(sequence=1, suite="unit", case="a", status=CaseStatus.PASSED, ticks=2),
            RunRecord(sequence=2, suite="unit", case="b", status=CaseStatus.FAILED, ticks=3),
        )
        values: dict[str, object] = {
            "sequence": 1,
            "seed": DEFAULT_SEED,
            "suite": "unit",
            "records": records,
        }
        values.update(overrides)
        return HarnessRun(**values)  # type: ignore[arg-type]

    def test_run(self) -> None:
        run = self._run()
        assert run.status is CaseStatus.FAILED
        assert run.ticks == 5
        assert not run.ok
        assert run.case("b") == run.records[1]
        assert run.case("missing") is None
        assert HarnessRun.from_dict(run.as_dict()) == run
        assert self._run(records=()).ok
        assert self._run(records=()).status is CaseStatus.PASSED

    def test_run_rejects(self) -> None:
        with pytest.raises(ValueError, match="sequence must be positive"):
            self._run(sequence=0)
        with pytest.raises(ValueError, match="seed must be between"):
            self._run(seed=-1)
        with pytest.raises(ValueError, match="suite cannot be blank"):
            self._run(suite="")
        with pytest.raises(ValueError, match="does not belong"):
            self._run(
                records=(RunRecord(sequence=1, suite="other", case="a", status=CaseStatus.PASSED),)
            )

    def test_run_from_dict_rejects(self) -> None:
        with pytest.raises(ValueError, match="records must be a sequence"):
            HarnessRun.from_dict({"sequence": 1, "suite": "unit", "records": "nope"})
