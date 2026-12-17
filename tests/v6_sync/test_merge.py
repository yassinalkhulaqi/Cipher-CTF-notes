"""Tests for the pure merge algebra."""

from __future__ import annotations

import itertools

import pytest

from redscribe.v6.sync.merge import (
    MISSING,
    changed_fields,
    common_ancestor,
    conflict_id_for,
    conflict_kind,
    field_merge,
    heads_of,
    overlapping_fields,
    renamed_entity_id,
    resolve_entity,
    three_way_merge,
)
from redscribe.v6.sync.types import (
    ChangeEntry,
    ChangeKind,
    ConflictKind,
    ConflictStatus,
    ReplicaId,
    ResolutionStrategy,
    VersionVector,
)


def change(
    replica: str = "alpha",
    sequence: int = 1,
    entity: str = "note-1",
    lamport: int = 1,
    revision: dict[str, int] | None = None,
    payload: dict[str, object] | None = None,
    kind: str = "put",
) -> ChangeEntry:
    return ChangeEntry(
        replica=ReplicaId.parse(replica),
        sequence=sequence,
        entity_id=entity,
        revision=VersionVector.of(revision or {replica: sequence}),
        lamport=lamport,
        kind=ChangeKind.parse(kind),
        payload={} if payload is None else payload,
    )


class TestHeads:
    def test_linear_chain(self) -> None:
        first = change(sequence=1, revision={"alpha": 1}, lamport=1)
        second = change(sequence=2, revision={"alpha": 2}, lamport=2)
        third = change(sequence=3, revision={"alpha": 3}, lamport=3)
        assert heads_of([first, second, third]) == (third,)
        assert heads_of([third, first, second]) == (third,)

    def test_concurrent_heads(self) -> None:
        left = change(replica="alpha", revision={"alpha": 1}, lamport=1)
        right = change(replica="beta", revision={"beta": 1}, lamport=2)
        assert heads_of([left, right]) == (left, right)

    def test_equal_revisions_tie_break_on_sort_key(self) -> None:
        low = change(replica="alpha", revision={"alpha": 1, "beta": 1}, lamport=1)
        high = change(replica="beta", revision={"alpha": 1, "beta": 1}, lamport=1)
        assert heads_of([low, high]) == (high,)

    def test_duplicates_collapse(self) -> None:
        entry = change()
        assert heads_of([entry, entry, entry]) == (entry,)

    def test_empty(self) -> None:
        assert heads_of([]) == ()


class TestCommonAncestor:
    def test_chain(self) -> None:
        first = change(sequence=1, revision={"alpha": 1}, lamport=1)
        second = change(sequence=2, revision={"alpha": 2}, lamport=2)
        third = change(sequence=3, revision={"alpha": 3}, lamport=3)
        assert common_ancestor([first, second, third]) == second

    def test_fork_finds_base(self) -> None:
        base = change(replica="alpha", sequence=1, revision={"alpha": 1}, lamport=1)
        left = change(replica="beta", revision={"alpha": 1, "beta": 1}, lamport=2)
        right = change(replica="gamma", revision={"alpha": 1, "gamma": 1}, lamport=2)
        assert common_ancestor([base, left, right]) == base

    def test_no_ancestor(self) -> None:
        left = change(replica="alpha", revision={"alpha": 1})
        right = change(replica="beta", revision={"beta": 1})
        assert common_ancestor([left, right]) is None
        assert common_ancestor([]) is None

    def test_explicit_heads(self) -> None:
        base = change(replica="alpha", sequence=1, revision={"alpha": 1}, lamport=1)
        left = change(replica="beta", revision={"alpha": 1, "beta": 1}, lamport=2)
        right = change(replica="gamma", revision={"alpha": 1, "gamma": 1}, lamport=2)
        assert common_ancestor([base, left, right], heads=(left, right)) == base


class TestConflictClassification:
    def test_put_put(self) -> None:
        heads = [change(replica="alpha"), change(replica="beta")]
        assert conflict_kind(heads) is ConflictKind.UPDATE_UPDATE

    def test_put_delete(self) -> None:
        heads = [change(replica="alpha"), change(replica="beta", kind="delete")]
        assert conflict_kind(heads) is ConflictKind.UPDATE_DELETE

    def test_delete_delete(self) -> None:
        heads = [
            change(replica="alpha", kind="delete"),
            change(replica="beta", kind="delete"),
        ]
        assert conflict_kind(heads) is ConflictKind.DELETE_DELETE


class TestChangedFields:
    def test_changes_relative_to_base(self) -> None:
        head = change(payload={"title": "new", "body": "same"})
        result = changed_fields({"title": "old", "body": "same"}, [head])
        assert [name for name, _ in result] == ["title"]

    def test_delete_head_changes_every_base_field(self) -> None:
        head = change(kind="delete")
        result = changed_fields({"a": 1, "b": 2}, [head])
        assert [name for name, _ in result] == ["a", "b"]
        assert all(value is MISSING for _, entries in result for _, value in entries)

    def test_overlaps(self) -> None:
        left = change(replica="alpha", payload={"title": "L", "body": "same"})
        right = change(replica="beta", payload={"title": "R", "body": "same"})
        base = {"title": "base", "body": "same"}
        assert overlapping_fields(base, [left, right]) == ("title",)
        agreeing = [left, change(replica="gamma", payload={"title": "L"})]
        assert overlapping_fields(base, agreeing) == ()


class TestFieldMerge:
    def test_non_overlapping(self) -> None:
        left = change(replica="alpha", payload={"title": "L", "body": "b"})
        right = change(replica="beta", payload={"title": "t", "body": "R"})
        result = field_merge({"title": "t", "body": "b"}, [left, right])
        assert result.payload == {"title": "L", "body": "R"}
        assert result.clean
        assert result.resolved_fields == ("body", "title")

    def test_overlapping_uses_lamport_winner(self) -> None:
        left = change(replica="alpha", lamport=2, payload={"title": "L"})
        right = change(replica="beta", lamport=5, payload={"title": "R"})
        result = field_merge({"title": "t"}, [left, right])
        assert result.payload == {"title": "R"}
        assert result.conflicting_fields == ("title",)
        assert result.winners == {"title": "beta@1"}

    def test_unchanged_fields_survive(self) -> None:
        left = change(replica="alpha", payload={"title": "L", "keep": 1})
        result = field_merge({"title": "t", "keep": 1}, [left])
        assert result.payload == {"title": "L", "keep": 1}

    def test_removed_field_is_not_restored(self) -> None:
        left = change(replica="alpha", payload={})
        result = field_merge({"gone": 1}, [left])
        assert "gone" not in result.payload
        assert result.resolved_fields == ("gone",)

    def test_as_dict(self) -> None:
        left = change(replica="alpha", payload={"a": 1})
        result = field_merge({}, [left])
        assert result.as_dict()["payload"] == {"a": 1}


class TestThreeWayMerge:
    def test_clean_merge(self) -> None:
        base = {"title": "t", "body": "b", "old": 1}
        left = {"title": "left", "body": "b", "old": 1, "added": 2}
        right = {"title": "t", "body": "right", "old": 1}
        result = three_way_merge(base, left, right)
        assert result.payload == {"title": "left", "body": "right", "old": 1, "added": 2}
        assert result.added == ("added",)
        assert result.updated == ("body", "title")
        assert result.removed == ()
        assert result.clean

    def test_removal(self) -> None:
        result = three_way_merge({"a": 1, "b": 2}, {"a": 1}, {"a": 1, "b": 2})
        assert result.payload == {"a": 1}
        assert result.removed == ("b",)

    def test_conflict_keeps_left(self) -> None:
        result = three_way_merge({"a": 1}, {"a": 2}, {"a": 3})
        assert result.payload == {"a": 2}
        assert result.conflicting == ("a",)
        assert not result.clean
        assert result.as_dict()["conflicting"] == ["a"]

    def test_both_added_same(self) -> None:
        result = three_way_merge({}, {"a": 1}, {"a": 1})
        assert result.payload == {"a": 1}
        assert result.added == ("a",)

    def test_both_added_different(self) -> None:
        result = three_way_merge({}, {"a": 1}, {"a": 2})
        assert result.conflicting == ("a",)


class TestRenamedIds:
    def test_suffix(self) -> None:
        assert renamed_entity_id("note-1", "alpha") == "note-1--alpha"

    def test_collision_counter(self) -> None:
        assert renamed_entity_id("note-1", "alpha", {"note-1--alpha"}) == "note-1--alpha-2"
        assert (
            renamed_entity_id(
                "note-1",
                "alpha",
                {"note-1--alpha", "note-1--alpha-2"},
            )
            == "note-1--alpha-3"
        )

    def test_truncation_respects_max_length(self) -> None:
        long_id = "n" * 128
        renamed = renamed_entity_id(long_id, "alpha")
        assert len(renamed) <= 128
        assert renamed.endswith("--alpha")

    def test_conflict_id_is_stable(self) -> None:
        heads = [change(replica="beta"), change(replica="alpha")]
        first = conflict_id_for("note-1", heads)
        assert first == conflict_id_for("note-1", list(reversed(heads)))
        assert first.startswith("conflict-")
        assert first != conflict_id_for("note-2", heads)


class TestResolveEntity:
    def test_no_changes(self) -> None:
        result = resolve_entity("note-1", [])
        assert result.entities == ()
        assert result.conflicts == ()
        assert result.primary is None

    def test_single_put(self) -> None:
        entry = change(payload={"title": "t"})
        result = resolve_entity("note-1", [entry])
        assert result.conflicts == ()
        assert result.resolved
        assert result.primary is not None
        assert result.primary.payload == {"title": "t"}
        assert result.primary.heads == ("alpha@1",)
        assert result.primary_ids == ("note-1",)

    def test_single_delete_is_tombstone(self) -> None:
        result = resolve_entity("note-1", [change(kind="delete")])
        assert result.primary is not None
        assert result.primary.is_tombstone
        assert result.primary.payload == {}

    def test_last_writer_wins(self) -> None:
        left = change(replica="alpha", lamport=1, payload={"title": "L"})
        right = change(replica="beta", lamport=9, payload={"title": "R"})
        result = resolve_entity("note-1", [left, right], "lamport_last_writer")
        assert result.primary is not None
        assert result.primary.payload == {"title": "R"}
        conflict = result.conflicts[0]
        assert conflict.strategy is ResolutionStrategy.LAMPORT_LAST_WRITER
        assert conflict.is_open
        assert conflict.winner == "beta@1"
        assert conflict.discarded == ("alpha@1",)

    def test_last_writer_delete_wins(self) -> None:
        put = change(replica="alpha", lamport=1, payload={"title": "L"})
        delete = change(replica="beta", lamport=9, kind="delete")
        result = resolve_entity("note-1", [put, delete], "lamport_last_writer")
        assert result.primary is not None
        assert result.primary.is_tombstone

    def test_keep_both(self) -> None:
        left = change(replica="alpha", lamport=1, payload={"title": "L"})
        right = change(replica="beta", lamport=2, payload={"title": "R"})
        result = resolve_entity("note-1", [left, right], "keep_both")
        ids = [entity.entity_id for entity in result.entities]
        assert ids == ["note-1", "note-1--alpha"]
        assert result.entities[0].payload == {"title": "R"}
        assert result.entities[1].payload == {"title": "L"}
        assert result.conflicts[0].is_open

    def test_keep_both_respects_taken_ids(self) -> None:
        left = change(replica="alpha", lamport=1, payload={"title": "L"})
        right = change(replica="beta", lamport=2, payload={"title": "R"})
        result = resolve_entity(
            "note-1",
            [left, right],
            "keep_both",
            taken={"note-1", "note-1--alpha"},
        )
        assert [entity.entity_id for entity in result.entities] == [
            "note-1",
            "note-1--alpha-2",
        ]

    def test_keep_both_with_delete(self) -> None:
        put = change(replica="alpha", lamport=1, payload={"title": "L"})
        delete = change(replica="beta", lamport=2, kind="delete")
        result = resolve_entity("note-1", [put, delete], "keep_both")
        assert [entity.entity_id for entity in result.entities] == ["note-1"]
        assert result.entities[0].is_tombstone is False
        assert result.entities[0].payload == {"title": "L"}
        assert result.conflicts[0].kind is ConflictKind.UPDATE_DELETE
        assert result.conflicts[0].discarded == ("beta@1",)

    def test_keep_both_all_deletes(self) -> None:
        left = change(replica="alpha", lamport=1, kind="delete")
        right = change(replica="beta", lamport=2, kind="delete")
        result = resolve_entity("note-1", [left, right], "keep_both")
        assert len(result.entities) == 1
        assert result.entities[0].is_tombstone

    def test_field_merge_clean(self) -> None:
        base = change(
            replica="alpha", sequence=1, revision={"alpha": 1}, payload={"title": "t", "body": "b"}
        )
        left = change(
            replica="alpha", sequence=2, revision={"alpha": 2}, payload={"title": "L", "body": "b"}
        )
        right = change(
            replica="beta", revision={"alpha": 1, "beta": 1}, payload={"title": "t", "body": "R"}
        )
        result = resolve_entity(
            "note-1",
            [base, left, right],
            "field_merge",
            confirmed=True,
        )
        assert result.primary is not None
        assert result.primary.payload == {"title": "L", "body": "R"}
        assert result.conflicts[0].resolved
        assert result.conflicts[0].overlapping_fields == ()

    def test_field_merge_overlap_stays_open(self) -> None:
        left = change(replica="alpha", lamport=1, payload={"title": "L"})
        right = change(replica="beta", lamport=2, payload={"title": "R"})
        result = resolve_entity("note-1", [left, right], "field_merge")
        assert result.primary is not None
        assert result.primary.payload == {"title": "R"}
        conflict = result.conflicts[0]
        assert conflict.status is ConflictStatus.OPEN
        assert conflict.unresolved_fields == ("title",)
        assert not result.resolved

    def test_manual_stays_open(self) -> None:
        left = change(replica="alpha", lamport=1, payload={"title": "L"})
        right = change(replica="beta", lamport=2, payload={"title": "R"})
        result = resolve_entity("note-1", [left, right], "manual")
        assert result.conflicts[0].status is ConflictStatus.OPEN
        assert result.conflicts[0].strategy is ResolutionStrategy.MANUAL
        assert result.primary is not None
        assert result.primary.heads == ("alpha@1", "beta@1")

    def test_merge_metadata(self) -> None:
        left = change(replica="alpha", lamport=1, revision={"alpha": 1})
        right = change(replica="beta", lamport=4, revision={"alpha": 1, "beta": 1})
        result = resolve_entity("note-1", [left, right], "field_merge")
        assert result.primary is not None
        assert result.primary.revision.as_dict() == {"alpha": 1, "beta": 1}
        assert result.primary.lamport == 4

    def test_rejects_foreign_change(self) -> None:
        with pytest.raises(ValueError, match="belongs to"):
            resolve_entity("note-1", [change(entity="note-2")])

    def test_deterministic_under_permutation(self) -> None:
        changes = [
            change(replica="alpha", lamport=3, payload={"title": "A", "body": "x"}),
            change(replica="beta", lamport=2, payload={"title": "B"}),
            change(replica="gamma", lamport=5, payload={"body": "y"}),
        ]
        for strategy in ("lamport_last_writer", "keep_both", "field_merge", "manual"):
            rendered = {
                result.as_dict().__repr__()
                for result in (
                    resolve_entity("note-1", list(order), strategy)
                    for order in itertools.permutations(changes)
                )
            }
            assert len(rendered) == 1, strategy
