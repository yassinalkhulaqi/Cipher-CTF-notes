"""Tests for the in-memory finding repository."""

from __future__ import annotations

import pytest

from redscribe.v6.findings.repository import (
    DuplicateIdError,
    FindingRepository,
    InMemoryFindingRepository,
    NotFoundError,
    RepositoryError,
    ensure_found,
)
from redscribe.v6.findings.types import (
    Finding,
    FindingQuery,
    FindingRevision,
    FindingState,
    Severity,
)


def make(
    finding_id: str,
    *,
    updated_at: str = "2026-01-01T00:00:00Z",
    state: str = "open",
    severity: str = "high",
    owner: str = "alice",
    title: str | None = None,
) -> Finding:
    return Finding.from_dict(
        {
            "id": finding_id,
            "title": title or f"Finding {finding_id}",
            "summary": "A sufficiently detailed summary.",
            "updated_at": updated_at,
            "state": state,
            "severity": severity,
            "owner": owner,
        }
    )


def revision(
    revision_id: str,
    *,
    finding_id: str = "f1",
    number: int = 1,
    summary: str = "created",
) -> FindingRevision:
    return FindingRevision(
        revision_id=revision_id,
        finding_id=finding_id,
        revision=number,
        state=FindingState.OPEN,
        actor="alice",
        summary=summary,
        timestamp="2026-01-01T00:00:00Z",
    )


class TestProtocolConformance:
    def test_implements_protocol(self) -> None:
        repo: FindingRepository = InMemoryFindingRepository()
        assert repo.count() == 0


class TestConstructor:
    def test_empty(self) -> None:
        repo = InMemoryFindingRepository()
        assert repo.count() == 0

    def test_saves_initial_findings(self) -> None:
        repo = InMemoryFindingRepository([make("a"), make("b")])
        assert repo.count() == 2
        assert repo.exists("a") is True

    def test_duplicate_ids_last_wins(self) -> None:
        repo = InMemoryFindingRepository([make("a"), make("a", title="Second")])
        assert repo.count() == 1
        stored = repo.get("a")
        assert stored is not None
        assert stored.title == "Second"


class TestGet:
    def test_existing(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        assert repo.get("a") is not None

    def test_missing(self) -> None:
        assert InMemoryFindingRepository().get("missing") is None


class TestList:
    def test_none_sorted_by_updated_then_id(self) -> None:
        repo = InMemoryFindingRepository(
            [
                make("b", updated_at="2026-01-02T00:00:00Z"),
                make("a", updated_at="2026-01-02T00:00:00Z"),
                make("c", updated_at="2026-01-01T00:00:00Z"),
            ]
        )
        assert [item.id for item in repo.list()] == ["c", "a", "b"]

    def test_query_states(self) -> None:
        repo = InMemoryFindingRepository([make("a", state="open"), make("b", state="closed")])
        items = repo.list(FindingQuery(states=(FindingState.CLOSED,)))
        assert [item.id for item in items] == ["b"]

    def test_query_limit(self) -> None:
        repo = InMemoryFindingRepository([make("a", updated_at="2026-01-02T00:00:00Z"), make("b")])
        assert len(repo.list(FindingQuery(limit=1))) == 1

    def test_query_text(self) -> None:
        repo = InMemoryFindingRepository(
            [make("a", title="SQL injection"), make("b", title="Redirect")]
        )
        items = repo.list(FindingQuery(text="injection"))
        assert [item.id for item in items] == ["a"]


class TestSave:
    def test_insert(self) -> None:
        repo = InMemoryFindingRepository()
        saved = repo.save(make("a"))
        assert saved.id == "a"
        assert repo.get("a") == saved

    def test_overwrite(self) -> None:
        repo = InMemoryFindingRepository([make("a", title="Before")])
        repo.save(make("a", title="After"))
        stored = repo.get("a")
        assert stored is not None
        assert stored.title == "After"

    def test_returns_same_object(self) -> None:
        repo = InMemoryFindingRepository()
        finding = make("a")
        assert repo.save(finding) is finding


class TestDelete:
    def test_existing(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        assert repo.delete("a") is True
        assert repo.exists("a") is False

    def test_missing(self) -> None:
        assert InMemoryFindingRepository().delete("missing") is False

    def test_removes_revisions(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        repo.add_revision(revision("r1"))
        repo.delete("a")
        assert repo.list_revisions("a") == []

    def test_delete_then_save_has_no_revisions(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        repo.add_revision(revision("r1"))
        repo.delete("a")
        repo.save(make("a"))
        assert repo.list_revisions("a") == []


class TestRevisions:
    def test_empty(self) -> None:
        assert InMemoryFindingRepository().list_revisions("missing") == []

    def test_add_and_sort(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        repo.add_revision(revision("r2", finding_id="a", number=2))
        repo.add_revision(revision("r1", finding_id="a", number=1))
        assert [item.revision for item in repo.list_revisions("a")] == [1, 2]

    def test_add_returns_revision(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        item = revision("r1")
        assert repo.add_revision(item) is item

    def test_duplicate_revision_id_idempotent(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        repo.add_revision(revision("r1", finding_id="a", summary="first"))
        returned = repo.add_revision(revision("r1", finding_id="a", summary="second"))
        assert returned.summary == "first"
        assert len(repo.list_revisions("a")) == 1

    def test_revisions_for_unknown_finding_allowed(self) -> None:
        repo = InMemoryFindingRepository()
        repo.add_revision(revision("r1", finding_id="ghost"))
        assert len(repo.list_revisions("ghost")) == 1

    def test_list_is_copy(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        repo.add_revision(revision("r1", finding_id="a"))
        items = repo.list_revisions("a")
        items.clear()
        assert len(repo.list_revisions("a")) == 1


class TestCountExists:
    def test_count_all(self) -> None:
        assert InMemoryFindingRepository([make("a"), make("b")]).count() == 2

    def test_count_query(self) -> None:
        repo = InMemoryFindingRepository([make("a", state="open"), make("b", state="closed")])
        assert repo.count(FindingQuery(states=(FindingState.OPEN,))) == 1

    def test_exists(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        assert repo.exists("a") is True
        assert repo.exists("b") is False


class TestUpsertMany:
    def test_inserts(self) -> None:
        repo = InMemoryFindingRepository()
        stored = repo.upsert_many([make("a"), make("b")])
        assert [item.id for item in stored] == ["a", "b"]
        assert repo.count() == 2

    def test_empty(self) -> None:
        assert InMemoryFindingRepository().upsert_many([]) == []

    def test_mixed(self) -> None:
        repo = InMemoryFindingRepository([make("a", title="Before")])
        repo.upsert_many([make("a", title="After"), make("b")])
        stored = repo.get("a")
        assert stored is not None
        assert stored.title == "After"
        assert repo.count() == 2


class TestDigests:
    def test_list_digests(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        digests = repo.list_digests()
        assert [item.id for item in digests] == ["a"]

    def test_list_digests_query(self) -> None:
        repo = InMemoryFindingRepository([make("a", state="open"), make("b", state="closed")])
        digests = repo.list_digests(FindingQuery(states=(FindingState.CLOSED,)))
        assert [item.id for item in digests] == ["b"]

    def test_digest_fields(self) -> None:
        repo = InMemoryFindingRepository([make("a", severity="critical")])
        digest = repo.list_digests()[0]
        assert digest.severity is Severity.CRITICAL
        assert digest.state is FindingState.OPEN


class TestReplace:
    def test_same_id(self) -> None:
        repo = InMemoryFindingRepository([make("a", title="Before")])
        repo.replace("a", make("a", title="After"))
        stored = repo.get("a")
        assert stored is not None
        assert stored.title == "After"

    def test_move_id(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        repo.replace("a", make("b"))
        assert repo.exists("a") is False
        assert repo.exists("b") is True

    def test_move_id_migrates_revisions(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        repo.add_revision(revision("r1", finding_id="a"))
        repo.replace("a", make("b"))
        revisions = repo.list_revisions("b")
        assert len(revisions) == 1
        assert revisions[0].finding_id == "b"
        assert repo.list_revisions("a") == []

    def test_missing_id_just_saves(self) -> None:
        repo = InMemoryFindingRepository()
        repo.replace("a", make("a"))
        assert repo.exists("a") is True

    def test_saves_without_removing_unrelated(self) -> None:
        repo = InMemoryFindingRepository([make("a"), make("b")])
        repo.replace("a", make("c"))
        assert repo.exists("b") is True


class TestSnapshot:
    def test_round_trip(self) -> None:
        repo = InMemoryFindingRepository([make("a"), make("b", state="closed")])
        repo.add_revision(revision("r1", finding_id="a"))
        restored = InMemoryFindingRepository.from_snapshot(repo.snapshot())
        assert restored.count() == 2
        assert restored.get("b") is not None
        assert len(restored.list_revisions("a")) == 1

    def test_snapshot_shape(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        data = repo.snapshot()
        assert isinstance(data["findings"], list)
        assert isinstance(data["revisions"], dict)

    def test_from_empty_snapshot(self) -> None:
        repo = InMemoryFindingRepository.from_snapshot({})
        assert repo.count() == 0

    def test_from_snapshot_ignores_bad_findings(self) -> None:
        repo = InMemoryFindingRepository.from_snapshot(
            {"findings": ["nope", 3, {"id": "a", "title": "ok", "summary": "x"}]}
        )
        assert repo.count() == 1

    def test_from_snapshot_ignores_non_list_findings(self) -> None:
        repo = InMemoryFindingRepository.from_snapshot({"findings": {"a": 1}})
        assert repo.count() == 0

    def test_from_snapshot_ignores_bad_revisions(self) -> None:
        repo = InMemoryFindingRepository.from_snapshot(
            {
                "revisions": {
                    "a": [
                        "nope",
                        {
                            "revision_id": "r1",
                            "finding_id": "a",
                            "revision": 1,
                            "state": "open",
                            "summary": "x",
                            "timestamp": "2026-01-01T00:00:00Z",
                        },
                    ]
                }
            }
        )
        assert len(repo.list_revisions("a")) == 1

    def test_from_snapshot_skips_non_list_revision_group(self) -> None:
        repo = InMemoryFindingRepository.from_snapshot({"revisions": {"a": "nope"}})
        assert repo.list_revisions("a") == []


class TestErrors:
    def test_repository_error_base(self) -> None:
        assert issubclass(RepositoryError, RuntimeError)

    def test_not_found_is_repository_error(self) -> None:
        assert issubclass(NotFoundError, RepositoryError)

    def test_not_found_message(self) -> None:
        error = NotFoundError("abc")
        assert error.finding_id == "abc"
        assert "abc" in str(error)

    def test_duplicate_id_message(self) -> None:
        error = DuplicateIdError("abc")
        assert error.finding_id == "abc"
        assert "already exists" in str(error)


class TestEnsureFound:
    def test_returns_finding(self) -> None:
        repo = InMemoryFindingRepository([make("a")])
        assert ensure_found(repo, "a").id == "a"

    def test_raises(self) -> None:
        repo = InMemoryFindingRepository()
        with pytest.raises(NotFoundError):
            ensure_found(repo, "missing")
