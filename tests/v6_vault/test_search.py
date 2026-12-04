from __future__ import annotations

import pytest

from redscribe.v6.vault.search import (
    AndNode,
    FieldNode,
    NotNode,
    OrNode,
    SearchError,
    TermNode,
    extract_tags,
    filter_documents,
    kinds_in_query,
    parse_query,
    query_fields,
    query_matches,
    search_documents,
)
from redscribe.v6.vault.types import Document, DocumentId, DocumentKind


def make_doc(
    value: str,
    *,
    kind: DocumentKind = DocumentKind.NOTE,
    title: str = "Title",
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
        title=title,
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
            title="Alpha notes",
            body="First body about sqlmap",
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
            body="Second body about nmap",
            revision=3,
            size=30,
            created=2,
            updated=4,
            tags=("beta", "shared"),
        ),
        make_doc(
            "c",
            title="Gamma notes",
            body="Third body about sqlmap and nmap",
            revision=2,
            size=20,
            created=3,
            updated=3,
            tags=("gamma",),
        ),
    ]


def ids(documents: list[Document]) -> list[str]:
    return [document.id.text for document in documents]


def test_parse_terms_and_quoted_phrases() -> None:
    documents = sample_documents()
    assert ids(search_documents(documents, "SQLMAP")) == ["note:a", "note:c"]
    assert ids(search_documents(documents, '"first body"')) == ["note:a"]
    assert ids(search_documents(documents, '"BODY about"')) == [
        "note:a",
        "finding:b",
        "note:c",
    ]
    assert ids(search_documents(documents, "missing")) == []


def test_boolean_operators_and_implicit_and() -> None:
    documents = sample_documents()
    assert ids(search_documents(documents, "sqlmap nmap")) == ["note:c"]
    assert ids(search_documents(documents, "sqlmap AND nmap")) == ["note:c"]
    assert ids(search_documents(documents, "sqlmap OR nmap")) == [
        "note:a",
        "finding:b",
        "note:c",
    ]
    assert ids(search_documents(documents, "NOT sqlmap")) == ["finding:b"]
    assert ids(search_documents(documents, "sqlmap && nmap || missing")) == ["note:c"]
    assert ids(search_documents(documents, "sqlmap OR nmap AND alpha")) == [
        "note:a",
        "note:c",
    ]


def test_parentheses_change_precedence() -> None:
    documents = sample_documents()
    assert ids(search_documents(documents, "(sqlmap OR nmap) AND tag:shared")) == [
        "note:a",
        "finding:b",
    ]
    assert ids(search_documents(documents, "sqlmap AND (nmap OR alpha)")) == [
        "note:a",
        "note:c",
    ]
    assert ids(search_documents(documents, "((sqlmap))")) == ["note:a", "note:c"]


def test_negated_atoms_and_fields() -> None:
    documents = sample_documents()
    assert ids(search_documents(documents, "-tag:alpha")) == ["finding:b", "note:c"]
    assert ids(search_documents(documents, "-sqlmap")) == ["finding:b"]
    assert ids(search_documents(documents, "NOT tag:beta")) == ["note:a", "note:c"]
    assert ids(search_documents(documents, "-tag:alpha -tag:beta")) == ["note:c"]


def test_string_field_predicates() -> None:
    documents = sample_documents()
    assert ids(search_documents(documents, "kind:note")) == ["note:a", "note:c"]
    assert ids(search_documents(documents, "kind=finding")) == ["finding:b"]
    assert ids(search_documents(documents, "kind!=note")) == ["finding:b"]
    assert ids(search_documents(documents, "tag:alpha")) == ["note:a"]
    assert ids(search_documents(documents, "tag!=alpha")) == ["finding:b", "note:c"]
    assert ids(search_documents(documents, "title:alpha")) == ["note:a"]
    assert ids(search_documents(documents, 'title:"alpha notes"')) == ["note:a"]
    assert ids(search_documents(documents, "body:nmap")) == ["finding:b", "note:c"]
    assert ids(search_documents(documents, "text:sqlmap")) == ["note:a", "note:c"]
    assert ids(search_documents(documents, "id:note:a")) == ["note:a"]
    assert ids(search_documents(documents, "id:a")) == ["note:a"]


def test_numeric_field_predicates() -> None:
    documents = sample_documents()
    assert ids(search_documents(documents, "size:20")) == ["note:c"]
    assert ids(search_documents(documents, "size>=20")) == ["finding:b", "note:c"]
    assert ids(search_documents(documents, "size<20")) == ["note:a"]
    assert ids(search_documents(documents, "size!=10")) == ["finding:b", "note:c"]
    assert ids(search_documents(documents, "revision>=2")) == ["finding:b", "note:c"]
    assert ids(search_documents(documents, "rev<=1")) == ["note:a"]
    assert ids(search_documents(documents, "created<=2")) == ["note:a", "finding:b"]
    assert ids(search_documents(documents, "updated>3")) == ["note:a", "finding:b"]
    assert ids(search_documents(documents, "updated<=3")) == ["note:c"]


def test_field_node_validation() -> None:
    assert FieldNode(" KIND ", ":", "NOTE").field == "kind"
    assert FieldNode("kind", ":", "NOTE").value == "note"
    assert FieldNode("tag", ":", " ALPHA ").value == "alpha"
    assert FieldNode("revision", ">=", 2).field == "rev"

    with pytest.raises(SearchError):
        FieldNode("bogus", ":", "x")
    with pytest.raises(SearchError):
        FieldNode("title", "~", "x")
    with pytest.raises(SearchError):
        FieldNode("title", ">", "x")
    with pytest.raises(SearchError):
        FieldNode("title", ":", "")
    with pytest.raises(SearchError):
        FieldNode("title", ":", 5)
    with pytest.raises(SearchError):
        FieldNode("size", ":", "5")
    with pytest.raises(SearchError):
        FieldNode("size", ":", True)
    with pytest.raises(SearchError):
        FieldNode("kind", ":", "unknown")
    with pytest.raises(SearchError):
        FieldNode("tag", ":", "bad tag")


def test_node_evaluation_and_rendering() -> None:
    document = sample_documents()[0]
    term = TermNode("alpha")
    assert term.matches(document)
    assert term.as_dict() == {"type": "term", "value": "alpha"}

    field = FieldNode("size", ">=", 10)
    assert field.matches(document)
    assert field.as_dict()["field"] == "size"

    negated = NotNode(term)
    assert not negated.matches(document)
    assert negated.as_dict()["type"] == "not"

    conjunction = AndNode(term, field)
    assert conjunction.matches(document)
    assert conjunction.as_dict()["type"] == "and"

    disjunction = OrNode(TermNode("missing"), field)
    assert disjunction.matches(document)
    assert disjunction.as_dict()["type"] == "or"


def test_parse_errors() -> None:
    for text in ("", "   ", "(", ")", "(alpha", "alpha AND", "alpha OR", "alpha NOT"):
        with pytest.raises(SearchError):
            parse_query(text)
    with pytest.raises(SearchError):
        parse_query('"unterminated')
    with pytest.raises(SearchError):
        parse_query('title:"unterminated')
    with pytest.raises(SearchError):
        parse_query("size:not-a-number")
    with pytest.raises(SearchError):
        parse_query("kind:unknown")
    with pytest.raises(SearchError):
        parse_query('tag:"bad tag"')


def test_query_methods() -> None:
    documents = sample_documents()
    query = parse_query("kind:note")
    assert query.text == "kind:note"
    assert query.matches(documents[0])
    assert ids(query.filter(documents)) == ["note:a", "note:c"]
    assert query.count(documents) == 2
    assert query.ids(documents) == ["note:a", "note:c"]
    assert query.describe()["query"] == "kind:note"
    assert query.describe()["root"]["type"] == "field"


def test_convenience_functions() -> None:
    documents = sample_documents()
    assert ids(filter_documents(documents, "kind:finding")) == ["finding:b"]
    assert query_matches("size>20", documents[1])
    assert not query_matches("size>20", documents[0])
    assert query_fields("kind:note tag:alpha updated>=2") == frozenset({"kind", "tag", "updated"})
    assert query_fields("sqlmap") == frozenset()
    assert kinds_in_query("kind:note OR (kind:finding AND size>1)") == (
        DocumentKind.FINDING,
        DocumentKind.NOTE,
    )
    assert kinds_in_query("tag:alpha") == ()
    assert extract_tags("tag:alpha OR tag:beta") == ("alpha", "beta")
    assert extract_tags("tag:alpha -tag:beta") == ("alpha",)
    assert extract_tags("sqlmap") == ()
