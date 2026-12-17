"""Tests for the deterministic output formatters."""

from __future__ import annotations

import pytest

from redscribe.v6.automation_cli.formatting import (
    char_width,
    display_width,
    format_csv,
    format_json,
    format_key_values,
    format_markdown,
    format_output,
    format_plain,
    format_table,
    normalize_rows,
    pad,
    render_cell,
    truncate,
)
from redscribe.v6.automation_cli.types import Alignment, OutputFormat

HEADERS = ("id", "title")
ROWS = (("note-0001", "First"), ("note-0002", "Second"))


class TestWidth:
    def test_ascii(self) -> None:
        assert display_width("hello") == 5

    def test_wide_characters(self) -> None:
        assert char_width("\u4f60") == 2
        assert display_width("\u4f60\u597d") == 4

    def test_combining_marks(self) -> None:
        assert char_width("\u0301") == 0
        assert display_width("e\u0301") == 1

    def test_control_characters(self) -> None:
        assert char_width("\x00") == 0
        assert char_width("\t") == 0

    def test_empty(self) -> None:
        assert display_width("") == 0


class TestTruncate:
    def test_short_text_unchanged(self) -> None:
        assert truncate("abc", 5) == "abc"

    def test_exact_width_unchanged(self) -> None:
        assert truncate("abcde", 5) == "abcde"

    def test_truncates_with_ellipsis(self) -> None:
        assert truncate("abcdef", 4) == "abc\u2026"

    def test_zero_width(self) -> None:
        assert truncate("abc", 0) == ""

    def test_width_one_keeps_one_character(self) -> None:
        assert truncate("abc", 1) == "a"

    def test_does_not_split_wide_characters(self) -> None:
        assert truncate("\u4f60\u597d\u4e16", 4) == "\u4f60\u2026"

    def test_custom_ellipsis(self) -> None:
        assert truncate("abcdef", 4, ellipsis="..") == "ab.."


class TestPad:
    def test_left(self) -> None:
        assert pad("ab", 4) == "ab  "

    def test_right(self) -> None:
        assert pad("ab", 4, "right") == "  ab"

    def test_center(self) -> None:
        assert pad("ab", 5, Alignment.CENTER) == " ab  "

    def test_no_padding_when_full(self) -> None:
        assert pad("abcd", 2) == "abcd"

    def test_invalid_alignment(self) -> None:
        with pytest.raises(ValueError):
            pad("a", 2, "justify")


class TestRenderCell:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (None, ""),
            (True, "true"),
            (False, "false"),
            (3, "3"),
            (3.0, "3"),
            (3.5, "3.5"),
            ("text", "text"),
        ],
    )
    def test_scalars(self, value: object, expected: str) -> None:
        assert render_cell(value) == expected


class TestNormalizeRows:
    def test_sequences(self) -> None:
        headers, rows = normalize_rows(HEADERS, ROWS)
        assert headers == HEADERS
        assert rows == ROWS

    def test_mappings(self) -> None:
        _, rows = normalize_rows(HEADERS, ({"title": "T", "id": "1"},))
        assert rows == (("1", "T"),)

    def test_mapping_unknown_column(self) -> None:
        with pytest.raises(ValueError, match="unknown columns"):
            normalize_rows(HEADERS, ({"id": "1", "extra": "x"},))

    def test_no_headers(self) -> None:
        with pytest.raises(ValueError, match="At least one column"):
            normalize_rows((), ())

    def test_duplicate_headers(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            normalize_rows(("a", "a"), ())

    def test_wrong_cell_count(self) -> None:
        with pytest.raises(ValueError, match="cells for"):
            normalize_rows(("a", "b"), (("only",),))

    def test_too_many_columns(self) -> None:
        headers = tuple(f"c{index}" for index in range(25))
        with pytest.raises(ValueError, match="columns"):
            normalize_rows(headers, ())

    def test_too_many_rows(self) -> None:
        headers = ("a",)
        rows = tuple(("x",) for _ in range(1001))
        with pytest.raises(ValueError, match="rows"):
            normalize_rows(headers, rows)


class TestTable:
    def test_aligns_columns(self) -> None:
        text = format_table(HEADERS, ROWS)
        lines = text.splitlines()
        assert lines[0].startswith("id")
        assert lines[1].startswith("--")
        assert len(lines) == 4
        assert lines[2].index("First") == lines[3].index("Second")

    def test_header_only(self) -> None:
        assert format_table(HEADERS, ()) == "id  title"

    def test_alignment(self) -> None:
        text = format_table(("n",), (("1",), ("100",)), align=(Alignment.RIGHT,))
        lines = text.splitlines()
        assert lines[0] == "  n"
        assert lines[2] == "  1"
        assert lines[3] == "100"

    def test_max_width_truncates(self) -> None:
        text = format_table(("t",), (("abcdefgh",),), max_width=4)
        assert "\u2026" in text

    def test_wide_character_alignment(self) -> None:
        text = format_table(("t", "n"), (("\u4f60\u597d", "a"), ("x", "b")))
        lines = text.splitlines()
        first_column = [
            display_width(line[: line.index(mark)])
            for line, mark in ((lines[2], "a"), (lines[3], "b"))
        ]
        assert first_column[0] == first_column[1]

    def test_trailing_whitespace_stripped(self) -> None:
        text = format_table(("a", "b"), (("x", ""),))
        for line in text.splitlines():
            assert line == line.rstrip()


class TestCsv:
    def test_basic(self) -> None:
        assert format_csv(HEADERS, ROWS) == ("id,title\nnote-0001,First\nnote-0002,Second")

    def test_quotes_fields(self) -> None:
        text = format_csv(("a",), (("x,y",), ('say "hi"',), ("line\nbreak",), (" padded ",)))
        lines = text.splitlines()
        assert lines[1] == '"x,y"'
        assert lines[2] == '"say ""hi"""'
        assert '"line' in text
        assert '" padded "' in text

    def test_custom_delimiter(self) -> None:
        assert format_csv(("a", "b"), (("1", "2"),), delimiter=";") == "a;b\n1;2"

    def test_blank_delimiter(self) -> None:
        with pytest.raises(ValueError, match="Delimiter"):
            format_csv(HEADERS, ROWS, delimiter="")


class TestMarkdown:
    def test_basic(self) -> None:
        assert format_markdown(HEADERS, ROWS) == (
            "| id | title |\n| --- | --- |\n| note-0001 | First |\n| note-0002 | Second |"
        )

    def test_escapes_cells(self) -> None:
        text = format_markdown(("a",), (("x|y",), ("back\\slash",), ("multi\nline",)))
        assert r"x\|y" in text
        assert r"back\\slash" in text
        assert "multi<br>line" in text


class TestJson:
    def test_canonical_records(self) -> None:
        assert format_json(HEADERS, ROWS) == (
            '[{"id":"note-0001","title":"First"},{"id":"note-0002","title":"Second"}]'
        )

    def test_empty_rows(self) -> None:
        assert format_json(HEADERS, ()) == "[]"

    def test_sorted_keys(self) -> None:
        text = format_json(("b", "a"), (("2", "1"),))
        assert text == '[{"a":"1","b":"2"}]'


class TestPlain:
    def test_basic(self) -> None:
        assert format_plain(HEADERS, ROWS) == (
            "id=note-0001 title=First\nid=note-0002 title=Second"
        )

    def test_quotes_ambiguous_values(self) -> None:
        text = format_plain(("a",), (("with space",), ("x=y",), ("plain",), ("",)))
        lines = text.splitlines()
        assert lines[0] == 'a="with space"'
        assert lines[1] == 'a="x=y"'
        assert lines[2] == "a=plain"
        assert lines[3] == 'a=""'


class TestDispatch:
    @pytest.mark.parametrize(("output_format"), list(OutputFormat))
    def test_every_format_renders(self, output_format: OutputFormat) -> None:
        text = format_output(HEADERS, ROWS, output_format)
        assert "First" in text

    def test_accepts_text_format(self) -> None:
        assert format_output(HEADERS, ROWS, "json").startswith("[")

    def test_unknown_format(self) -> None:
        with pytest.raises(ValueError):
            format_output(HEADERS, ROWS, "yaml")

    def test_table_options_pass_through(self) -> None:
        text = format_output(
            ("n",),
            (("100",),),
            OutputFormat.TABLE,
            align=(Alignment.RIGHT,),
            max_width=10,
        )
        assert text.splitlines()[2] == "100"

    def test_key_values(self) -> None:
        text = format_key_values({"b": 2, "a": "x"})
        assert text == "a  x\nb  2"
