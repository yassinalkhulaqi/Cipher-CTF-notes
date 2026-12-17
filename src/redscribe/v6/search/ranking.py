"""Ranking formulas for the v6 search index.

Two scoring families are supported and share the same plumbing:

- BM25 (``k1``/``b`` tunable) with an IDF that stays positive for every
  document frequency.
- Classic TF-IDF with a logarithmic term-frequency and the same IDF.

Field boosts are multiplicative and additive-by-component: the score of a hit
is the plain body score plus the extra title, tag and custom-field evidence, so
a UI can show exactly where a score came from via :class:`ScoreBreakdown`.
All functions are pure and deterministic; ties are broken by document id.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from redscribe.v6.search.types import (
    FIELD_BODY,
    FIELD_TAGS,
    FIELD_TITLE,
    RankingConfig,
    RankingMode,
    ScoreBreakdown,
)

SCORE_DIGITS = 9


@dataclass(frozen=True, slots=True)
class ScoredTerm:
    """A query term together with the field scope and weight it contributes."""

    term: str
    field_name: str | None = None
    weight: float = 1.0

    def __post_init__(self) -> None:
        if not isinstance(self.term, str) or not self.term:
            raise ValueError("Scored term cannot be blank")
        if self.field_name is not None and (
            not isinstance(self.field_name, str) or not self.field_name
        ):
            raise ValueError("Scored term field must be a non-empty string or None")
        if not isinstance(self.weight, (int, float)) or isinstance(self.weight, bool):
            raise ValueError("Scored term weight must be numeric")
        if not math.isfinite(float(self.weight)) or float(self.weight) < 0:
            raise ValueError("Scored term weight must be finite and non-negative")
        object.__setattr__(self, "weight", float(self.weight))

    def scoped(self, field_name: str | None) -> ScoredTerm:
        """Return the term restricted to a field."""
        return ScoredTerm(term=self.term, field_name=field_name, weight=self.weight)

    def key(self) -> tuple[str, str]:
        """Return the deduplication key."""
        return (self.term, self.field_name or "")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "term": self.term,
            "field": self.field_name,
            "weight": self.weight,
        }


@dataclass(frozen=True, slots=True)
class RankedCandidate:
    """A scored document awaiting final ordering."""

    doc_id: str
    score: float
    breakdown: ScoreBreakdown
    matched_terms: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.doc_id, str) or not self.doc_id:
            raise ValueError("Ranked candidate id cannot be blank")
        if not isinstance(self.score, (int, float)) or isinstance(self.score, bool):
            raise ValueError("Ranked candidate score must be numeric")
        object.__setattr__(self, "score", float(self.score))
        object.__setattr__(self, "matched_terms", tuple(self.matched_terms))

    @property
    def sort_key(self) -> tuple[float, str]:
        """Return the deterministic ordering key: rounded score then id."""
        return (-round(self.score, SCORE_DIGITS), self.doc_id)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "doc_id": self.doc_id,
            "score": self.score,
            "breakdown": self.breakdown.as_dict(),
            "matched_terms": list(self.matched_terms),
        }


def bm25_idf(document_count: int, document_frequency: int) -> float:
    """Return the BM25 inverse document frequency for a term.

    The ``log(1 + ...)`` form is used so the value is positive even for a term
    that appears in every document.
    """
    if document_count <= 0 or document_frequency <= 0:
        return 0.0
    frequency = min(document_frequency, document_count)
    return math.log(1.0 + (document_count - frequency + 0.5) / (frequency + 0.5))


def tfidf_idf(document_count: int, document_frequency: int) -> float:
    """Return the smoothed inverse document frequency for TF-IDF scoring."""
    if document_count <= 0 or document_frequency <= 0:
        return 0.0
    frequency = min(document_frequency, document_count)
    return math.log((1.0 + document_count) / (1.0 + frequency)) + 1.0


def length_normalization(document_length: int, average_length: float, b: float) -> float:
    """Return the BM25 length normalization factor."""
    if average_length <= 0:
        return 1.0
    ratio = max(0.0, float(document_length)) / average_length
    return 1.0 - b + b * ratio


def bm25_term_score(
    term_frequency: int,
    document_length: int,
    average_length: float,
    *,
    k1: float = 1.2,
    b: float = 0.75,
) -> float:
    """Return the BM25 term-frequency saturation component."""
    if term_frequency <= 0:
        return 0.0
    normalization = length_normalization(document_length, average_length, b)
    denominator = term_frequency + k1 * normalization
    if denominator <= 0:
        return 0.0
    return (term_frequency * (k1 + 1.0)) / denominator


def tfidf_term_score(term_frequency: int, idf: float) -> float:
    """Return the TF-IDF term component using a logarithmic TF."""
    if term_frequency <= 0 or idf <= 0:
        return 0.0
    return (1.0 + math.log(term_frequency)) * idf


def term_score(
    mode: RankingMode,
    term_frequency: int,
    idf: float,
    document_length: int,
    average_length: float,
    *,
    k1: float = 1.2,
    b: float = 0.75,
) -> float:
    """Dispatch to the configured scoring family."""
    if mode is RankingMode.BM25:
        return (
            bm25_term_score(
                term_frequency,
                document_length,
                average_length,
                k1=k1,
                b=b,
            )
            * idf
        )
    return tfidf_term_score(term_frequency, idf)


def field_boost(field_name: str, config: RankingConfig) -> float:
    """Return the configured boost for a field name."""
    return config.boost_for(field_name)


def score_components(
    config: RankingConfig,
    *,
    base: float,
    title: float = 0.0,
    tag: float = 0.0,
    field: float = 0.0,
) -> ScoreBreakdown:
    """Assemble a breakdown, scaling each component by its configured boost."""
    return ScoreBreakdown(
        bm25=base,
        title=title * max(0.0, config.title_boost - 1.0),
        tag=tag * max(0.0, config.tag_boost - 1.0),
        field=field * max(0.0, config.field_boost - 1.0),
    )


def normalize_scored_terms(terms: Iterable[ScoredTerm]) -> tuple[ScoredTerm, ...]:
    """Merge duplicate term/field pairs, summing their weights, in stable order."""
    merged: dict[tuple[str, str], ScoredTerm] = {}
    order: list[tuple[str, str]] = []
    for term in terms:
        key = term.key()
        existing = merged.get(key)
        if existing is None:
            merged[key] = term
            order.append(key)
        else:
            merged[key] = ScoredTerm(
                term=existing.term,
                field_name=existing.field_name,
                weight=existing.weight + term.weight,
            )
    return tuple(merged[key] for key in order)


def rank_candidates(
    candidates: Iterable[RankedCandidate],
    *,
    limit: int | None = None,
) -> tuple[RankedCandidate, ...]:
    """Sort candidates deterministically and optionally truncate."""
    ordered = sorted(candidates, key=lambda candidate: candidate.sort_key)
    if limit is not None:
        return tuple(ordered[: max(0, limit)])
    return tuple(ordered)


def idf_table(
    document_count: int,
    document_frequencies: Mapping[str, int],
    *,
    mode: RankingMode = RankingMode.BM25,
) -> dict[str, float]:
    """Return IDF values for a mapping of term frequencies."""
    if mode is RankingMode.BM25:
        return {
            term: bm25_idf(document_count, frequency)
            for term, frequency in sorted(document_frequencies.items())
        }
    return {
        term: tfidf_idf(document_count, frequency)
        for term, frequency in sorted(document_frequencies.items())
    }


def boosted_field_names(config: RankingConfig) -> tuple[str, ...]:
    """Return the field names that carry a non-trivial boost."""
    names = [FIELD_TITLE, FIELD_TAGS]
    if config.field_boost != 1.0:
        names.append(FIELD_BODY)
    return tuple(names)
