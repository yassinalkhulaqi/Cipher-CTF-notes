"""Tests for deterministic capture classification and tie-breaking."""

from __future__ import annotations

import pytest

from redscribe.v6.capture_inbox.classifier import (
    TIE_BREAK_ORDER,
    break_tie,
    classify_capture,
    classify_text,
    compare_shapes,
    is_ambiguous,
    ranked_kinds,
)
from redscribe.v6.capture_inbox.types import CaptureKind, ShapeScore


class TestClassifyText:
    @pytest.mark.parametrize(
        ("text", "kind"),
        [
            ("https://example.com/path", CaptureKind.URL),
            ("flag{hello_world}", CaptureKind.FLAG),
            ("d41d8cd98f00b204e9800998ecf8427e", CaptureKind.HASH),
            ("10.0.0.1", CaptureKind.IP),
            ("admin:hunter2", CaptureKind.CREDENTIAL),
            ("def solve():", CaptureKind.CODE),
            ("just an ordinary sentence", CaptureKind.NOTE),
        ],
    )
    def test_primary_shape(self, text: str, kind: CaptureKind) -> None:
        classification = classify_text(text)
        assert classification.kind is kind
        assert classification.score > 0
        assert classification.confidence == round(classification.score / 100, 2)

    def test_flag_wins_over_code_shape(self) -> None:
        classification = classify_text("flag{hello}")
        assert classification.kind is CaptureKind.FLAG
        alternative_kinds = [entry.kind for entry in classification.alternatives]
        assert CaptureKind.CODE in alternative_kinds
        assert CaptureKind.NOTE not in alternative_kinds

    def test_empty_text(self) -> None:
        classification = classify_text("   ")
        assert classification.kind is CaptureKind.NOTE
        assert classification.score == 0
        assert classification.evidence == ("empty",)

    def test_non_string_rejected(self) -> None:
        with pytest.raises(ValueError):
            classify_text(42)  # type: ignore[arg-type]


class TestTieBreaking:
    def test_higher_score_wins(self) -> None:
        left = ShapeScore(CaptureKind.NOTE, 90)
        right = ShapeScore(CaptureKind.FLAG, 40)
        assert compare_shapes(left, right) < 0
        assert compare_shapes(right, left) > 0

    def test_priority_breaks_score_ties(self) -> None:
        flag = ShapeScore(CaptureKind.FLAG, 80)
        url = ShapeScore(CaptureKind.URL, 80)
        assert compare_shapes(flag, url) < 0
        winner = break_tie((url, flag))
        assert winner is not None
        assert winner.kind is CaptureKind.FLAG

    def test_identical_shapes_compare_equal(self) -> None:
        shape = ShapeScore(CaptureKind.HASH, 84)
        assert compare_shapes(shape, shape) == 0

    def test_break_tie_empty(self) -> None:
        assert break_tie(()) is None

    def test_tie_break_order_matches_priority(self) -> None:
        priorities = [kind.priority for kind in TIE_BREAK_ORDER]
        assert priorities == sorted(priorities)
        assert TIE_BREAK_ORDER[0] is CaptureKind.FLAG
        assert TIE_BREAK_ORDER[-1] is CaptureKind.NOTE

    def test_ranked_kinds(self) -> None:
        kinds = ranked_kinds("flag{hello}")
        assert kinds[0] is CaptureKind.FLAG
        assert CaptureKind.CODE in kinds

    def test_is_ambiguous(self) -> None:
        assert is_ambiguous("flag{hello}") is True
        assert is_ambiguous("https://example.com") is False
        assert is_ambiguous("plain note") is False


class TestClassifyCapture:
    def test_candidates_are_enriched_with_alternatives(self) -> None:
        candidates = classify_capture("flag{hello}\nhttps://example.com")
        assert [candidate.kind for candidate in candidates] == [
            CaptureKind.FLAG,
            CaptureKind.URL,
        ]
        url = candidates[1]
        assert url.classification.alternatives == ()
        flag = candidates[0]
        assert [entry.kind for entry in flag.classification.alternatives] == [CaptureKind.CODE]

    def test_blank_capture(self) -> None:
        assert classify_capture("") == ()
