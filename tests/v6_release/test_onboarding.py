"""Tests for onboarding tour models and progress tracking."""

from __future__ import annotations

import pytest

from redscribe.v6.release.onboarding import (
    DEFAULT_TOURS,
    Tour,
    TourProgress,
    TourStep,
    TourSummary,
    summarize,
    validate_tour,
)
from redscribe.v6.release.types import CompletionRule, Placement, TourStatus


def make_step(step_id: str = "welcome", anchor: str = "#shell") -> TourStep:
    return TourStep(
        id=step_id,
        anchor=anchor,
        title=f"Step {step_id}",
        body="Do the thing.",
    )


def make_tour(*steps: TourStep) -> Tour:
    return Tour(
        id="demo",
        title="Demo tour",
        steps=steps or (make_step("a", "#a"), make_step("b", "#b")),
    )


class TestTourStep:
    def test_construction(self) -> None:
        step = TourStep(
            id=" Welcome ",
            anchor="#shell",
            title="Title",
            body="Body",
            placement="bottom",
            completion="interact",
        )
        assert step.id == "welcome"
        assert step.placement is Placement.BOTTOM
        assert step.requires_interaction
        assert not step.optional

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"id": "1bad"}, "step id"),
            ({"anchor": "#a b"}, "whitespace"),
            ({"anchor": "  "}, "anchor"),
            ({"title": ""}, "title"),
            ({"body": ""}, "body"),
            ({"placement": "diagonal"}, "Unknown"),
            ({"optional": "yes"}, "boolean"),
        ],
    )
    def test_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {
            "id": "step",
            "anchor": "#a",
            "title": "T",
            "body": "B",
        }
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            TourStep(**values)  # type: ignore[arg-type]

    def test_with_placement(self) -> None:
        step = make_step().with_placement("right")
        assert step.placement is Placement.RIGHT
        assert make_step().placement is Placement.AUTO

    def test_round_trip(self) -> None:
        step = make_step()
        assert TourStep.from_dict(step.as_dict()) == step
        assert (
            TourStep.from_dict(
                {"id": "x", "anchor": "#x", "title": "T", "body": "B", "optional": 1}
            ).optional
            is True
        )


class TestTour:
    def test_construction(self) -> None:
        tour = make_tour()
        assert tour.step_count == 2
        assert [step.id for step in tour.steps] == ["a", "b"]
        assert tour.anchors() == ("#a", "#b")
        assert tour.version == 1

    def test_default_tours(self) -> None:
        assert len(DEFAULT_TOURS) == 2
        assert DEFAULT_TOURS[0].id == "first-run"
        assert DEFAULT_TOURS[0].step("vault") is not None
        assert DEFAULT_TOURS[1].step_count == 3

    @pytest.mark.parametrize(
        ("steps", "match"),
        [
            ((), "at least one step"),
            ((make_step("a", "#a"), make_step("a", "#b")), "ids must be unique"),
            ((make_step("a", "#a"), make_step("b", "#a")), "anchors must be unique"),
        ],
    )
    def test_invalid(self, steps: tuple[TourStep, ...], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            Tour(id="t", title="T", steps=steps)

    def test_too_many_steps(self) -> None:
        steps = tuple(make_step(f"s{index}", f"#s{index}") for index in range(25))
        with pytest.raises(ValueError, match="at most"):
            Tour(id="t", title="T", steps=steps)

    def test_lookup_helpers(self) -> None:
        tour = make_tour()
        assert tour.step("a") is not None
        assert tour.step("zzz") is None
        assert tour.require_step("b").id == "b"
        with pytest.raises(KeyError):
            tour.require_step("zzz")
        assert tour.step_at(0).id == "a"  # type: ignore[union-attr]
        assert tour.step_at(9) is None
        assert tour.index_of("b") == 1
        assert tour.index_of("zzz") == -1

    def test_with_and_without_step(self) -> None:
        tour = make_tour()
        extended = tour.with_step(make_step("c", "#c"))
        assert extended.step_count == 3
        inserted = tour.with_step(make_step("z", "#z"), position=0)
        assert inserted.steps[0].id == "z"
        trimmed = extended.without_step("c")
        assert trimmed.step_count == 2
        with pytest.raises(KeyError):
            trimmed.without_step("c")

    def test_required_steps(self) -> None:
        tour = Tour(
            id="t",
            title="T",
            steps=(
                make_step("a", "#a"),
                TourStep(id="b", anchor="#b", title="B", body="B", optional=True),
            ),
        )
        assert [step.id for step in tour.required_steps] == ["a"]

    def test_round_trip(self) -> None:
        tour = make_tour()
        assert Tour.from_dict(tour.as_dict()) == tour
        with pytest.raises(ValueError, match="sequence"):
            Tour.from_dict({"id": "t", "title": "T", "steps": "nope"})


class TestTourProgress:
    def test_start(self) -> None:
        tour = make_tour()
        progress = TourProgress.start(tour)
        assert progress.tour_id == "demo"
        assert progress.status(tour) is TourStatus.NOT_STARTED
        assert progress.progress_ratio(tour) == 0.0
        assert progress.next_step(tour).id == "a"  # type: ignore[union-attr]
        assert not progress.is_complete(tour)

    def test_complete_flow(self) -> None:
        tour = make_tour()
        progress = TourProgress.start(tour).complete(tour, "a")
        assert progress.completed == ("a",)
        assert progress.last_step == "a"
        assert progress.status(tour) is TourStatus.IN_PROGRESS
        assert progress.progress_ratio(tour) == 0.5
        assert progress.next_step(tour).id == "b"  # type: ignore[union-attr]
        finished = progress.complete(tour, "b")
        assert finished.is_complete(tour)
        assert finished.status(tour) is TourStatus.COMPLETED
        assert finished.next_step(tour) is None

    def test_complete_is_idempotent(self) -> None:
        tour = make_tour()
        progress = TourProgress.start(tour).complete(tour, "a")
        assert progress.complete(tour, "a") == progress

    def test_unknown_step(self) -> None:
        tour = make_tour()
        with pytest.raises(KeyError):
            TourProgress.start(tour).complete(tour, "zzz")

    def test_interaction_gate(self) -> None:
        step = TourStep(
            id="a",
            anchor="#a",
            title="A",
            body="A",
            completion=CompletionRule.INTERACT,
        )
        tour = Tour(id="t", title="T", steps=(step,))
        progress = TourProgress.start(tour)
        with pytest.raises(ValueError, match="requires interaction"):
            progress.complete(tour, "a")
        assert progress.complete(tour, "a", interacted=True).completed == ("a",)

    def test_skip_and_resume(self) -> None:
        tour = make_tour()
        skipped = TourProgress.start(tour).skip()
        assert skipped.skipped
        assert skipped.status(tour) is TourStatus.SKIPPED
        resumed = skipped.resume()
        assert not resumed.skipped
        assert resumed.status(tour) is TourStatus.NOT_STARTED

    def test_completed_beats_skipped(self) -> None:
        tour = make_tour(make_step("a", "#a"))
        progress = TourProgress.start(tour).complete(tour, "a").skip()
        assert progress.status(tour) is TourStatus.COMPLETED

    def test_reset(self) -> None:
        tour = make_tour()
        progress = TourProgress.start(tour).complete(tour, "a").skip().reset()
        assert progress.completed == ()
        assert not progress.skipped
        assert progress.status(tour) is TourStatus.NOT_STARTED

    def test_mismatched_tour(self) -> None:
        progress = TourProgress(tour_id="other")
        with pytest.raises(ValueError, match="does not match"):
            progress.status(make_tour())

    def test_optional_steps_do_not_block(self) -> None:
        tour = Tour(
            id="t",
            title="T",
            steps=(
                make_step("a", "#a"),
                TourStep(id="b", anchor="#b", title="B", body="B", optional=True),
            ),
        )
        progress = TourProgress.start(tour).complete(tour, "a")
        assert progress.is_complete(tour)

    def test_duplicate_completed_rejected(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            TourProgress(tour_id="t", completed=("a", "a"))

    def test_round_trip(self) -> None:
        tour = make_tour()
        progress = TourProgress.start(tour).complete(tour, "a").skip()
        assert TourProgress.from_dict(progress.as_dict()) == progress
        with pytest.raises(ValueError, match="sequence"):
            TourProgress.from_dict({"tour_id": "t", "completed": "a"})


class TestSummaries:
    def test_summarize(self) -> None:
        tour = make_tour()
        summary = summarize(tour)
        assert summary.status is TourStatus.NOT_STARTED
        assert summary.progress == 0.0
        progressed = summarize(tour, TourProgress.start(tour).complete(tour, "a"))
        assert progressed.status is TourStatus.IN_PROGRESS
        assert progressed.progress == 0.5
        assert progressed.as_dict()["step_count"] == 2

    def test_summary_validation(self) -> None:
        with pytest.raises(ValueError, match="progress"):
            TourSummary(id="t", title="T", step_count=1, status="completed", progress=2.0)

    def test_validate_tour(self) -> None:
        assert validate_tour(make_tour()) == ()
        optional_only = Tour(
            id="t",
            title="T",
            steps=(TourStep(id="a", anchor="#a", title="A", body="A", optional=True),),
        )
        assert [issue.code for issue in validate_tour(optional_only)] == [
            "release.tour.no_required_steps"
        ]
