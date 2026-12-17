"""Tests for release notes, links and markdown rendering."""

from __future__ import annotations

import pytest

from redscribe.v6.release.notes import (
    DEFAULT_NOTES,
    ReleaseEntry,
    ReleaseLink,
    ReleaseNotes,
    SectionNotes,
    compare_versions,
    format_counts,
    group_entries_by_ticket,
    parse_version,
    render_release_notes,
    require_entries,
    section_label,
    section_titles,
    sort_releases,
    validate_release_notes,
    version_sort_key,
)
from redscribe.v6.release.types import ReleaseSection


def make_link(label: str = "Docs", url: str = "https://example.invalid/docs") -> ReleaseLink:
    return ReleaseLink(label=label, url=url)


def make_entry(summary: str = "Something new", **kwargs: object) -> ReleaseEntry:
    return ReleaseEntry(summary=summary, **kwargs)  # type: ignore[arg-type]


def make_notes(version: str = "6.1.0") -> ReleaseNotes:
    return ReleaseNotes(
        version=version,
        sections=(
            SectionNotes(section="fixed", entries=(make_entry("Fixed a crash"),)),
            SectionNotes(section="added", entries=(make_entry("Added polish"),)),
        ),
    )


class TestReleaseLink:
    def test_construction(self) -> None:
        link = make_link()
        assert link.host == "example.invalid"
        assert link.label == "Docs"

    @pytest.mark.parametrize(
        ("label", "url", "match"),
        [
            ("", "https://example.invalid", "label"),
            ("Docs", "http://example.invalid", "https"),
            ("Docs", "javascript:alert(1)", "https"),
            ("Docs", "https://", "https"),
            ("Docs", "https://example.invalid/a b", "whitespace"),
        ],
    )
    def test_invalid(self, label: str, url: str, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            ReleaseLink(label=label, url=url)

    def test_round_trip(self) -> None:
        link = make_link()
        assert ReleaseLink.from_dict(link.as_dict()) == link


class TestReleaseEntry:
    def test_construction(self) -> None:
        entry = ReleaseEntry(
            summary="  Fixed the thing  ",
            links=(make_link(), make_link("Issue", "https://example.invalid/issue")),
            ticket="rs-123",
            breaking=True,
        )
        assert entry.summary == "Fixed the thing"
        assert entry.ticket == "RS-123"
        assert entry.breaking
        assert len(entry.links) == 2

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"summary": " "}, "summary"),
            ({"summary": "x" * 281}, "summary"),
            ({"ticket": "not a ticket"}, "ticket"),
            ({"breaking": "yes"}, "boolean"),
        ],
    )
    def test_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {"summary": "Ok"}
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            ReleaseEntry(**values)  # type: ignore[arg-type]

    def test_duplicate_link_urls(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            ReleaseEntry(summary="S", links=(make_link(), make_link("Again")))

    def test_too_many_links(self) -> None:
        links = tuple(
            make_link(f"L{index}", f"https://example.invalid/{index}") for index in range(9)
        )
        with pytest.raises(ValueError, match="at most"):
            ReleaseEntry(summary="S", links=links)

    def test_render_line(self) -> None:
        entry = ReleaseEntry(
            summary="Fixed a bug",
            links=(make_link(),),
            ticket="RS-1",
        )
        assert entry.render_line() == ("- Fixed a bug (RS-1) [Docs](https://example.invalid/docs)")
        breaking = ReleaseEntry(summary="Dropped v5", breaking=True)
        assert breaking.render_line() == "- **Breaking:** Dropped v5"

    def test_round_trip(self) -> None:
        entry = ReleaseEntry(summary="S", links=(make_link(),), ticket="RS-2")
        assert ReleaseEntry.from_dict(entry.as_dict()) == entry
        with pytest.raises(ValueError, match="sequence"):
            ReleaseEntry.from_dict({"summary": "S", "links": "nope"})


class TestSectionNotes:
    def test_construction(self) -> None:
        section = SectionNotes(section="security", entries=(make_entry(),))
        assert section.section is ReleaseSection.SECURITY
        assert section.count == 1

    def test_empty_entries(self) -> None:
        with pytest.raises(ValueError, match="at least one entry"):
            SectionNotes(section="added", entries=())

    def test_wrong_entry_type(self) -> None:
        with pytest.raises(ValueError, match="ReleaseEntry"):
            SectionNotes(section="added", entries=("nope",))  # type: ignore[arg-type]

    def test_round_trip(self) -> None:
        section = SectionNotes(section="added", entries=(make_entry(),))
        assert SectionNotes.from_dict(section.as_dict()) == section


class TestReleaseNotes:
    def test_construction_orders_sections(self) -> None:
        notes = make_notes()
        assert [section.section for section in notes.sections] == [
            ReleaseSection.ADDED,
            ReleaseSection.FIXED,
        ]
        assert notes.title == "Release 6.1.0"
        assert notes.entry_count == 2

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"version": "6.1"}, "semantic version"),
            ({"sections": ()}, "at least one section"),
            ({"title": " "}, "title"),
        ],
    )
    def test_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {
            "version": "6.1.0",
            "sections": (SectionNotes(section="added", entries=(make_entry(),)),),
        }
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            ReleaseNotes(**values)  # type: ignore[arg-type]

    def test_duplicate_sections(self) -> None:
        section = SectionNotes(section="added", entries=(make_entry(),))
        with pytest.raises(ValueError, match="unique"):
            ReleaseNotes(version="6.1.0", sections=(section, section))

    def test_accessors(self) -> None:
        notes = make_notes()
        assert notes.section("added") is not None
        assert notes.section("security") is None
        assert len(notes.entries("fixed")) == 1
        assert notes.entries("security") == ()
        assert notes.counts() == {"added": 1, "fixed": 1}

    def test_breaking_and_links(self) -> None:
        notes = ReleaseNotes(
            version="6.1.0",
            sections=(
                SectionNotes(
                    section="security",
                    entries=(
                        ReleaseEntry(
                            summary="Rotate keys",
                            links=(make_link(),),
                            breaking=True,
                            ticket="RS-9",
                        ),
                    ),
                ),
            ),
        )
        assert notes.breaking_count == 1
        assert [entry.ticket for entry in notes.breaking_entries()] == ["RS-9"]
        assert [link.url for link in notes.links()] == ["https://example.invalid/docs"]
        assert notes.tickets() == ("RS-9",)

    def test_duplicate_links_across_entries_are_collapsed(self) -> None:
        shared = make_link()
        notes = ReleaseNotes(
            version="6.1.0",
            sections=(
                SectionNotes(
                    section="added",
                    entries=(
                        ReleaseEntry(summary="One", links=(shared,)),
                        ReleaseEntry(summary="Two", links=(shared,)),
                    ),
                ),
            ),
        )
        assert len(notes.links()) == 1

    def test_render_markdown(self) -> None:
        notes = ReleaseNotes(
            version="6.1.0",
            title="RedScribe 6.1",
            summary="A polish release.",
            sections=(
                SectionNotes(
                    section="fixed",
                    entries=(ReleaseEntry(summary="Fixed a crash"),),
                ),
                SectionNotes(
                    section="added",
                    entries=(
                        ReleaseEntry(
                            summary="Added polish",
                            links=(make_link(),),
                            ticket="RS-1",
                        ),
                    ),
                ),
            ),
        )
        markdown = notes.render_markdown()
        assert markdown == (
            "# RedScribe 6.1\n"
            "\n"
            "A polish release.\n"
            "\n"
            "## 6.1.0\n"
            "\n"
            "### Added\n"
            "\n"
            "- Added polish (RS-1) [Docs](https://example.invalid/docs)\n"
            "\n"
            "### Fixed\n"
            "\n"
            "- Fixed a crash\n"
        )
        assert render_release_notes(notes) == markdown
        assert markdown.endswith("\n")
        assert not markdown.endswith("\n\n")

    def test_round_trip(self) -> None:
        notes = make_notes()
        assert ReleaseNotes.from_dict(notes.as_dict()) == notes
        with pytest.raises(ValueError, match="sequence"):
            ReleaseNotes.from_dict({"version": "6.1.0", "sections": "nope"})

    def test_default_notes_are_valid(self) -> None:
        assert DEFAULT_NOTES.version == "6.0.0"
        assert validate_release_notes(DEFAULT_NOTES) == ()
        assert set(DEFAULT_NOTES.render_markdown()) & {"#", "-"}


class TestValidation:
    def test_duplicate_entry_detected(self) -> None:
        notes = ReleaseNotes(
            version="6.1.0",
            sections=(
                SectionNotes(
                    section="added",
                    entries=(make_entry("Same"), make_entry("same")),
                ),
            ),
        )
        codes = [issue.code for issue in validate_release_notes(notes)]
        assert codes == ["release.notes.duplicate_entry"]

    def test_missing_added(self) -> None:
        notes = ReleaseNotes(
            version="6.1.0",
            sections=(SectionNotes(section="fixed", entries=(make_entry(),)),),
        )
        assert [issue.code for issue in validate_release_notes(notes)] == [
            "release.notes.missing_added"
        ]


class TestVersionHelpers:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("6.0.0", (6, 0, 0, "")),
            ("6.1.2-rc.1", (6, 1, 2, "rc.1")),
        ],
    )
    def test_parse(self, raw: str, expected: tuple[int, int, int, str]) -> None:
        assert parse_version(raw) == expected

    @pytest.mark.parametrize("raw", ["6", "6.0", "v6.0.0", "6.0.0.0", ""])
    def test_parse_invalid(self, raw: str) -> None:
        with pytest.raises(ValueError, match="semantic version"):
            parse_version(raw)

    @pytest.mark.parametrize(
        ("left", "right", "expected"),
        [
            ("6.0.0", "6.0.0", 0),
            ("6.1.0", "6.0.0", 1),
            ("6.0.0", "6.1.0", -1),
            ("6.0.0", "6.0.1", -1),
            ("6.0.0", "6.0.0-rc.1", 1),
            ("6.0.0-rc.1", "6.0.0-rc.2", -1),
            ("6.0.0-beta", "6.0.0-alpha", 1),
        ],
    )
    def test_compare(self, left: str, right: str, expected: int) -> None:
        assert compare_versions(left, right) == expected

    def test_sort_releases(self) -> None:
        releases = [
            ReleaseNotes(
                version=version,
                sections=(SectionNotes(section="added", entries=(make_entry(),)),),
            )
            for version in ("6.0.0", "6.1.0", "6.0.1-rc.1", "5.9.9")
        ]
        newest = sort_releases(releases)
        assert [notes.version for notes in newest] == [
            "6.1.0",
            "6.0.1-rc.1",
            "6.0.0",
            "5.9.9",
        ]
        oldest = sort_releases(releases, newest_first=False)
        assert oldest[0].version == "5.9.9"
        assert version_sort_key(newest[0]) > version_sort_key(newest[-1])

    def test_section_helpers(self) -> None:
        notes = make_notes()
        assert section_titles(notes) == ("Added", "Fixed")
        assert section_label("security") == "Security"
        assert format_counts(notes) == "Added: 1, Fixed: 1"

    def test_require_entries(self) -> None:
        assert len(require_entries([make_entry()])) == 1
        with pytest.raises(ValueError):
            require_entries([])

    def test_group_entries_by_ticket(self) -> None:
        notes = ReleaseNotes(
            version="6.1.0",
            sections=(
                SectionNotes(
                    section="added",
                    entries=(
                        ReleaseEntry(summary="A", ticket="RS-1"),
                        ReleaseEntry(summary="B"),
                        ReleaseEntry(summary="C", ticket="RS-1"),
                    ),
                ),
            ),
        )
        grouped = group_entries_by_ticket(notes)
        assert [entry.summary for entry in grouped["RS-1"]] == ["A", "C"]
        assert grouped[""][0].summary == "B"
