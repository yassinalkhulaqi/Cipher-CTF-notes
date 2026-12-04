from __future__ import annotations

import pytest

from redscribe.v6.vault.index import (
    DocumentIndex,
    DocumentIndexError,
    Facet,
    IndexPage,
    IndexQuery,
    build_index,
    index_page_ids,
    query_index,
)
from redscribe.v6.vault.types import Document, DocumentId, DocumentKind


def make_doc(
    value: str,
    *,
    kind: DocumentKind = DocumentKind.NOTE,
    title: str | None = None,
    body: str = "body",
    revision: int = 1,
    size: int = 10,
    created: int = 1,
    updated: int | None = None,
    tags: tuple[str, ...] = (),
) -> Document:
    return Document(
        id=DocumentId(kind=kind, value=value),
        kind=kind,
        title=title if title is not None else f"Title {value}",
        body=body,
        revision=revision,
        checksum="aa",
        size=size,
        created_tick=created,
        updated_tick=created if updated is None else updated,
        tags=tags,
    )


def sample_documents() -> list[Document]:
    return [
        make_doc(
            "a",
            kind=DocumentKind.NOTE,
            title="Alpha notes",
            body="first body",
            revision=1,
            size=10,
            created=1,
            updated=5,
            tags=("alpha", "shared"),
        ),
        make_doc(
            "b",
            kind=DocumentKind.FINDING,
            title="Beta finding",
            body="second body",
            revision=3,
            size=30,
            created=2,
            updated=4,
            tags=("beta", "shared"),
        ),
        make_doc(
            "c",
            kind=DocumentKind.NOTE,
            title="Gamma notes",
            body="third body",
            revision=2,
            size=20,
            created=3,
            updated=3,
            tags=("gamma",),
        ),
    ]


def test_index_query_matching_and_normalization() -> None:
    query = IndexQuery(kinds=("note",), tags=(" ALPHA ",), text="FIRST")
    assert query.kinds == (DocumentKind.NOTE,)
    assert query.tags == ("alpha",)
    assert query.text == "first"
    documents = sample_documents()
    assert query.matches(documents[0])
    assert not query.matches(documents[1])
    assert not query.matches(documents[2])

    all_tags = IndexQuery(tags=("alpha", "shared"), match_all_tags=True)
    assert all_tags.matches(documents[0])
    assert not all_tags.matches(documents[1])

    any_tags = IndexQuery(tags=("alpha", "beta"))
    assert any_tags.matches(documents[0])
    assert any_tags.matches(documents[1])
    assert not any_tags.matches(documents[2])

    assert IndexQuery(title="gamma").matches(documents[2])
    assert IndexQuery(body="second").matches(documents[1])
    assert IndexQuery(min_revision=2, max_revision=3).matches(documents[1])
    assert not IndexQuery(min_revision=2).matches(documents[0])
    assert IndexQuery(min_size=20, max_size=30).matches(documents[1])
    assert not IndexQuery(max_size=15).matches(documents[2])
    assert IndexQuery(min_created=2, max_created=3).matches(documents[2])
    assert IndexQuery(min_updated=3, max_updated=4).matches(documents[1])
    assert not IndexQuery(min_updated=4).matches(documents[2])
    assert not IndexQuery(max_updated=2).matches(documents[2])


def test_index_query_validation_errors() -> None:
    with pytest.raises(DocumentIndexError):
        IndexQuery(sort_by="unknown")
    with pytest.raises(ValueError):
        IndexQuery(offset=-1)
    with pytest.raises(ValueError):
        IndexQuery(limit=-1)
    with pytest.raises(ValueError):
        IndexQuery(min_size=-1)
    with pytest.raises(DocumentIndexError):
        IndexQuery(min_size=10, max_size=5)
    with pytest.raises(DocumentIndexError):
        IndexQuery(min_revision=2, max_revision=1)
    with pytest.raises(ValueError):
        IndexQuery(kinds=("unknown",))
    with pytest.raises(ValueError):
        IndexQuery(tags=("bad tag",))


def test_index_query_serialization() -> None:
    query = IndexQuery(
        kinds=(DocumentKind.NOTE,),
        tags=("alpha",),
        text=" First ",
        title="Alpha",
        body="body",
        min_revision=1,
        max_revision=5,
        min_size=1,
        max_size=100,
        min_created=0,
        max_created=10,
        min_updated=0,
        max_updated=10,
        sort_by="size",
        descending=False,
        offset=2,
        limit=3,
    )
    payload = query.as_dict()
    assert payload["kinds"] == ["note"]
    assert payload["tags"] == ["alpha"]
    assert payload["text"] == "first"
    restored = IndexQuery.from_dict(payload)
    assert restored == query
    assert query.with_pagination(offset=1, limit=2).offset == 1
    assert query.sort_field == "size"

    with pytest.raises(DocumentIndexError):
        IndexQuery.from_dict({"kinds": ["note"], "tags": [1]})
    with pytest.raises(DocumentIndexError):
        IndexQuery.from_dict({"kinds": "note"})
    with pytest.raises(DocumentIndexError):
        IndexQuery.from_dict({"kinds": ["note"], "tags": [], "text": 3})
    with pytest.raises(DocumentIndexError):
        IndexQuery.from_dict({"kinds": ["note"], "tags": [], "min_size": "x"})


def test_index_page_properties() -> None:
    documents = sample_documents()[:2]
    page = IndexPage(documents=tuple(documents), total=5, offset=1, limit=2)
    assert page.count == 2
    assert page.has_more
    assert page.next_offset == 3
    assert page.ids == ("note:a", "finding:b")
    assert page.as_dict()["count"] == 2

    final = IndexPage(documents=tuple(documents), total=3, offset=1, limit=5)
    assert not final.has_more
    assert final.next_offset is None

    with pytest.raises(DocumentIndexError):
        IndexPage(documents=(), total=1, offset=2, limit=1)
    with pytest.raises(ValueError):
        IndexPage(documents=(), total=1, offset=0, limit=-1)


def test_facet_and_index_stats() -> None:
    facet = Facet(value=" note ", count=2)
    assert facet.value == "note"
    assert facet.as_dict() == {"value": "note", "count": 2}
    with pytest.raises(DocumentIndexError):
        Facet(value=" ", count=1)
    with pytest.raises(ValueError):
        Facet(value="note", count=-1)

    index = DocumentIndex(sample_documents())
    facets = index.facets()
    assert facets.kind_counts == {"finding": 1, "note": 2}
    assert facets.tag_counts == {"shared": 2, "alpha": 1, "beta": 1, "gamma": 1}
    assert facets.as_dict()["kinds"][0]["value"] == "finding"

    stats = index.stats()
    assert stats.documents == 3
    assert stats.kinds == 2
    assert stats.tags == 4
    assert stats.total_bytes == 60
    assert stats.average_bytes == 20.0
    assert stats.as_dict()["average_bytes"] == 20.0

    empty = DocumentIndex().stats()
    assert empty.average_bytes == 0.0


def test_index_add_replace_remove_and_lookup() -> None:
    index = DocumentIndex()
    original = make_doc("a", tags=("alpha",))
    assert index.add_many([original]) == 1
    assert len(index) == 1
    assert "note:a" in index
    assert DocumentId(DocumentKind.NOTE, "a") in index
    assert "missing" not in index
    assert 42 not in index
    assert index.get("note:a") == original
    assert index.get(DocumentId(DocumentKind.NOTE, "a")) == original
    assert index.get("note:missing") is None
    assert index.require("note:a") == original
    with pytest.raises(DocumentIndexError):
        index.require("note:missing")

    replacement = make_doc("a", revision=2, tags=("beta",))
    index.add(replacement)
    assert index.get("note:a") == replacement
    assert index.ids_for_tag("alpha") == ()
    assert index.ids_for_tag("beta") == ("note:a",)

    removed = index.remove("note:a")
    assert removed == replacement
    assert index.remove("note:a") is None
    assert len(index) == 0
    assert index.documents() == []
    assert index.document_ids() == []
    assert index.kinds() == ()
    assert index.tags() == ()
    assert index.validate() == []


def test_index_query_ordering_and_pagination() -> None:
    index = DocumentIndex(sample_documents())
    page = index.query(IndexQuery())
    assert page.total == 3
    assert page.ids == ("note:a", "finding:b", "note:c")

    by_size = index.query(IndexQuery(sort_by="size", descending=False))
    assert by_size.ids == ("note:a", "note:c", "finding:b")
    by_title = index.query(IndexQuery(sort_by="title", descending=False))
    assert by_title.ids == ("note:a", "finding:b", "note:c")
    by_id = index.query(IndexQuery(sort_by="id", descending=True))
    assert by_id.ids == ("note:c", "note:a", "finding:b")
    by_created = index.query(IndexQuery(sort_by="created", descending=True))
    assert by_created.ids == ("note:c", "finding:b", "note:a")
    by_revision = index.query(IndexQuery(sort_by="revision", descending=True))
    assert by_revision.ids == ("finding:b", "note:c", "note:a")

    first = index.query(IndexQuery(limit=2))
    assert first.count == 2
    assert first.has_more
    second = index.query(IndexQuery(offset=first.next_offset or 0, limit=2))
    assert second.ids == ("note:c",)
    assert not second.has_more

    empty = index.query(IndexQuery(offset=99))
    assert empty.count == 0
    assert empty.offset == 3


def test_index_filtered_queries() -> None:
    index = DocumentIndex(sample_documents())
    notes = index.query(IndexQuery(kinds=(DocumentKind.NOTE,)))
    assert notes.ids == ("note:a", "note:c")

    tagged = index.query(IndexQuery(tags=("shared",)))
    assert tagged.ids == ("note:a", "finding:b")

    text = index.query(IndexQuery(text="body"))
    assert text.total == 3

    title = index.query(IndexQuery(title="notes"))
    assert title.ids == ("note:a", "note:c")

    sized = index.query(IndexQuery(min_size=20, sort_by="size", descending=False))
    assert sized.ids == ("note:c", "finding:b")

    indexed = index.query(IndexQuery(min_revision=2))
    assert indexed.ids == ("finding:b", "note:c")

    with pytest.raises(DocumentIndexError):
        index.query(IndexQuery(sort_by="bogus"))


def test_index_facets_with_query() -> None:
    index = DocumentIndex(sample_documents())
    facets = index.facets(IndexQuery(kinds=(DocumentKind.NOTE,)))
    assert facets.kind_counts == {"note": 2}
    assert facets.tag_counts == {"alpha": 1, "gamma": 1, "shared": 1}


def test_index_validate_detects_corruption() -> None:
    index = DocumentIndex(sample_documents())
    assert index.validate() == []
    index._by_kind.setdefault(DocumentKind.REPORT, set()).add("note:missing")
    index._by_tag.setdefault("phantom", set()).add("note:a")
    problems = index.validate()
    assert any("missing document" in problem for problem in problems)
    assert any("missing tag bucket" in problem for problem in problems)


def test_index_serialization_and_files(tmp_path) -> None:
    index = DocumentIndex(sample_documents())
    payload = index.to_dict()
    assert payload["schema_version"] >= 1
    assert len(payload["documents"]) == 3
    restored = DocumentIndex.from_dict(payload)
    assert restored.document_ids() == index.document_ids()
    assert restored.get("note:a") == index.get("note:a")

    path = tmp_path / "index.json"
    saved = index.save(path)
    assert saved == path
    loaded = DocumentIndex.load(path)
    assert loaded.document_ids() == index.document_ids()

    with pytest.raises(DocumentIndexError):
        DocumentIndex.from_dict({"schema_version": -1, "documents": []})
    with pytest.raises(DocumentIndexError):
        DocumentIndex.from_dict({"documents": "nope"})
    with pytest.raises(DocumentIndexError):
        DocumentIndex.from_dict({"documents": [1]})
    with pytest.raises(DocumentIndexError):
        DocumentIndex.load(tmp_path / "missing.json")


def test_convenience_builders() -> None:
    index = build_index(sample_documents())
    assert len(index) == 3
    page = query_index(
        index,
        kinds=("note",),
        tags=("shared",),
        text="alpha",
        limit=1,
    )
    assert page.ids == ("note:a",)
    assert index_page_ids(page) == ("note:a",)

    rebuilt = index.build([])
    assert rebuilt is index
    assert len(index) == 0
    index.clear()
    assert index.stats().documents == 0
