"""Deterministic classification of captured text.

The classifier consumes the candidate extractor from :mod:`.parsers` and
enriches every candidate with the alternative shapes its text could have
matched. A single piece of text is classified with :func:`classify_text`, which
applies the documented tie-break order:

1. highest score wins;
2. on equal scores, the lower :attr:`CaptureKind.priority` wins;
3. on equal priority, the lexicographic kind value wins.

This makes ``flag{...}`` beat a URL that happens to appear in its body, and a
SHA-256 digest beat a 64-character note, without depending on dict order.
"""

from __future__ import annotations

from redscribe.v6.capture_inbox.parsers import (
    extract_candidates,
    rank_shapes,
    shape_scores,
)
from redscribe.v6.capture_inbox.types import (
    Candidate,
    CaptureKind,
    Classification,
    ShapeScore,
)

TIE_BREAK_ORDER: tuple[CaptureKind, ...] = tuple(
    sorted(CaptureKind, key=lambda kind: (kind.priority, kind.value))
)


def compare_shapes(left: ShapeScore, right: ShapeScore) -> int:
    """Compare two shape scores with the documented tie-break order.

    Returns a negative number when ``left`` ranks first, positive when
    ``right`` ranks first, and zero when both are identical.
    """
    if left.score != right.score:
        return -1 if left.score > right.score else 1
    if left.kind.priority != right.kind.priority:
        return -1 if left.kind.priority < right.kind.priority else 1
    if left.kind.value != right.kind.value:
        return -1 if left.kind.value < right.kind.value else 1
    return 0


def break_tie(shapes: tuple[ShapeScore, ...]) -> ShapeScore | None:
    """Return the winning shape, applying :func:`compare_shapes`."""
    if not shapes:
        return None
    winner = shapes[0]
    for candidate in shapes[1:]:
        if compare_shapes(candidate, winner) < 0:
            winner = candidate
    return winner


def classify_text(text: str) -> Classification:
    """Classify one piece of text into its most likely capture kind.

    Blank text yields a zero-confidence note so callers always receive a
    classification instead of an exception.
    """
    if not isinstance(text, str):
        raise ValueError("Text must be a string")
    shapes = shape_scores(text)
    winner = break_tie(shapes)
    if winner is None:
        return Classification(kind=CaptureKind.NOTE, score=0, evidence=("empty",))
    alternatives = tuple(shape for shape in shapes if shape.kind is not winner.kind)
    return Classification(
        kind=winner.kind,
        score=winner.score,
        evidence=winner.evidence,
        alternatives=alternatives,
    )


def classify_capture(text: str) -> tuple[Candidate, ...]:
    """Extract every candidate from text and attach ranked alternatives."""
    enriched: list[Candidate] = []
    for candidate in extract_candidates(text):
        alternatives = tuple(
            shape
            for shape in shape_scores(candidate.text)
            if shape.kind is not candidate.kind and shape.kind is not CaptureKind.NOTE
        )
        enriched.append(
            Candidate(
                span=candidate.span,
                text=candidate.text,
                classification=Classification(
                    kind=candidate.kind,
                    score=candidate.score,
                    evidence=candidate.evidence,
                    alternatives=alternatives,
                ),
                metadata=dict(candidate.metadata),
            )
        )
    return tuple(enriched)


def ranked_kinds(text: str) -> tuple[CaptureKind, ...]:
    """Return every matching kind for text in tie-break order."""
    return tuple(shape.kind for shape in rank_shapes(shape_scores(text)))


def is_ambiguous(text: str) -> bool:
    """Return whether text matches more than one structured shape."""
    shapes = [shape for shape in shape_scores(text) if shape.kind is not CaptureKind.NOTE]
    return len(shapes) > 1
