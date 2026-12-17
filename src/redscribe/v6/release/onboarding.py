"""Onboarding tours: multi-step models, progress tracking and summaries.

A tour is an ordered set of steps anchored to interface elements. Progress is
an immutable value: completing, skipping and resuming each return a new
progress object, so the frontend can keep a history or persist it verbatim.
Steps declare a completion rule, and interaction-gated steps refuse completion
without evidence of interaction.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.release.types import (
    MAX_BODY_LENGTH,
    MAX_STEPS,
    MAX_TITLE_LENGTH,
    CompletionRule,
    Placement,
    TourStatus,
    as_int,
    ratio,
    require_int,
    require_key,
    require_text,
)

MAX_ANCHOR_LENGTH = 120


def _require_anchor(value: object) -> str:
    """Return a trimmed anchor selector without surrounding whitespace."""
    anchor = require_text(value, "step anchor", MAX_ANCHOR_LENGTH)
    if anchor != anchor.strip() or any(ch.isspace() for ch in anchor):
        raise ValueError("step anchor cannot contain whitespace")
    return anchor


@dataclass(frozen=True, slots=True)
class TourStep:
    """One callout of an onboarding tour."""

    id: str
    anchor: str
    title: str
    body: str
    placement: Placement = Placement.AUTO
    completion: CompletionRule = CompletionRule.ACKNOWLEDGE
    optional: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", require_key(self.id, "step id"))
        object.__setattr__(self, "anchor", _require_anchor(self.anchor))
        object.__setattr__(
            self,
            "title",
            require_text(self.title, "step title", MAX_TITLE_LENGTH),
        )
        object.__setattr__(
            self,
            "body",
            require_text(self.body, "step body", MAX_BODY_LENGTH),
        )
        object.__setattr__(self, "placement", Placement.parse(self.placement))
        object.__setattr__(self, "completion", CompletionRule.parse(self.completion))
        if not isinstance(self.optional, bool):
            raise ValueError("step optional must be a boolean")

    @property
    def requires_interaction(self) -> bool:
        """Return whether the step is gated on interaction."""
        return self.completion.requires_interaction

    def with_placement(self, placement: Placement | str) -> TourStep:
        """Return a copy with a different placement."""
        return replace(self, placement=Placement.parse(placement))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "anchor": self.anchor,
            "title": self.title,
            "body": self.body,
            "placement": self.placement.value,
            "completion": self.completion.value,
            "optional": self.optional,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TourStep:
        """Build a step from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Tour step payload must be a mapping")
        return cls(
            id=str(raw.get("id", "")),
            anchor=str(raw.get("anchor", "")),
            title=str(raw.get("title", "")),
            body=str(raw.get("body", "")),
            placement=Placement.parse(str(raw.get("placement", Placement.AUTO.value))),
            completion=CompletionRule.parse(
                str(raw.get("completion", CompletionRule.ACKNOWLEDGE.value))
            ),
            optional=bool(raw.get("optional", False)),
        )


@dataclass(frozen=True, slots=True)
class Tour:
    """An ordered onboarding walkthrough."""

    id: str
    title: str
    steps: tuple[TourStep, ...]
    description: str = ""
    version: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", require_key(self.id, "tour id"))
        object.__setattr__(
            self,
            "title",
            require_text(self.title, "tour title", MAX_TITLE_LENGTH),
        )
        if self.description:
            object.__setattr__(
                self,
                "description",
                require_text(self.description, "tour description", MAX_BODY_LENGTH),
            )
        steps = tuple(self.steps)
        if not steps:
            raise ValueError("A tour needs at least one step")
        if len(steps) > MAX_STEPS:
            raise ValueError(f"A tour supports at most {MAX_STEPS} steps")
        for step in steps:
            if not isinstance(step, TourStep):
                raise ValueError("Tour steps must be TourStep values")
        ids = [step.id for step in steps]
        if len(ids) != len(set(ids)):
            raise ValueError("Tour step ids must be unique")
        anchors = [step.anchor for step in steps]
        if len(anchors) != len(set(anchors)):
            raise ValueError("Tour step anchors must be unique")
        object.__setattr__(self, "steps", steps)
        object.__setattr__(self, "version", require_int(self.version, "tour version", minimum=1))

    @property
    def step_count(self) -> int:
        """Return the number of steps."""
        return len(self.steps)

    @property
    def required_steps(self) -> tuple[TourStep, ...]:
        """Return the steps that are not optional."""
        return tuple(step for step in self.steps if not step.optional)

    def step(self, step_id: str) -> TourStep | None:
        """Return a step by identifier."""
        return next((step for step in self.steps if step.id == step_id), None)

    def require_step(self, step_id: str) -> TourStep:
        """Return a step by identifier or raise ``KeyError``."""
        step = self.step(step_id)
        if step is None:
            raise KeyError(f"Unknown tour step: {step_id}")
        return step

    def step_at(self, index: int) -> TourStep | None:
        """Return a step by position, if in range."""
        return self.steps[index] if 0 <= index < len(self.steps) else None

    def index_of(self, step_id: str) -> int:
        """Return a step's position, or -1 when absent."""
        return next((index for index, step in enumerate(self.steps) if step.id == step_id), -1)

    def anchors(self) -> tuple[str, ...]:
        """Return the anchors in step order."""
        return tuple(step.anchor for step in self.steps)

    def with_step(self, step: TourStep, *, position: int | None = None) -> Tour:
        """Return a copy with a step appended or inserted."""
        steps = list(self.steps)
        if position is None:
            steps.append(step)
        else:
            steps.insert(position, step)
        return replace(self, steps=tuple(steps))

    def without_step(self, step_id: str) -> Tour:
        """Return a copy without a step."""
        remaining = tuple(step for step in self.steps if step.id != step_id)
        if len(remaining) == len(self.steps):
            raise KeyError(f"Unknown tour step: {step_id}")
        return replace(self, steps=remaining)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "version": self.version,
            "steps": [step.as_dict() for step in self.steps],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Tour:
        """Build a tour from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Tour payload must be a mapping")
        steps = raw.get("steps", ())
        if isinstance(steps, (str, bytes)) or not isinstance(steps, Iterable):
            raise ValueError("Tour steps must be a sequence")
        return cls(
            id=str(raw.get("id", "")),
            title=str(raw.get("title", "")),
            description=str(raw.get("description", "")),
            version=as_int(raw.get("version"), 1),
            steps=tuple(TourStep.from_dict(entry) for entry in steps if isinstance(entry, Mapping)),
        )


@dataclass(frozen=True, slots=True)
class TourProgress:
    """Immutable completion state of one tour for one user."""

    tour_id: str
    completed: tuple[str, ...] = ()
    skipped: bool = False
    last_step: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "tour_id", require_key(self.tour_id, "progress tour"))
        completed = tuple(require_key(step, "completed step") for step in self.completed)
        if len(completed) != len(set(completed)):
            raise ValueError("Completed steps must be unique")
        object.__setattr__(self, "completed", completed)
        if not isinstance(self.skipped, bool):
            raise ValueError("progress skipped must be a boolean")
        if self.last_step:
            object.__setattr__(self, "last_step", require_key(self.last_step, "last step"))

    @classmethod
    def start(cls, tour: Tour) -> TourProgress:
        """Begin a tour with no completed steps."""
        return cls(tour_id=tour.id)

    def status(self, tour: Tour) -> TourStatus:
        """Classify the progress for a tour."""
        if self.tour_id != tour.id:
            raise ValueError(f"Progress for {self.tour_id} does not match tour {tour.id}")
        if self.is_complete(tour):
            return TourStatus.COMPLETED
        if self.skipped:
            return TourStatus.SKIPPED
        if self.completed or self.last_step:
            return TourStatus.IN_PROGRESS
        return TourStatus.NOT_STARTED

    def is_complete(self, tour: Tour) -> bool:
        """Return whether every required step is complete."""
        done = set(self.completed)
        return all(step.id in done for step in tour.required_steps)

    def progress_ratio(self, tour: Tour) -> float:
        """Return completed steps as a fraction of all steps."""
        if not tour.steps:
            return 0.0
        return ratio(len(self.completed), len(tour.steps))

    def next_step(self, tour: Tour) -> TourStep | None:
        """Return the first incomplete step, or ``None`` when finished."""
        done = set(self.completed)
        return next((step for step in tour.steps if step.id not in done), None)

    def complete(
        self,
        tour: Tour,
        step_id: str,
        *,
        interacted: bool = False,
    ) -> TourProgress:
        """Mark a step complete, enforcing its completion rule."""
        step = tour.require_step(step_id)
        if step.requires_interaction and not interacted:
            raise ValueError(f"Step {step_id} requires interaction before completion")
        if step_id in self.completed:
            return self
        return replace(
            self,
            completed=(*self.completed, step_id),
            last_step=step_id,
            skipped=False,
        )

    def skip(self) -> TourProgress:
        """Skip the remainder of the tour."""
        return replace(self, skipped=True)

    def resume(self) -> TourProgress:
        """Resume a skipped tour."""
        return replace(self, skipped=False)

    def reset(self) -> TourProgress:
        """Return to the initial state."""
        return TourProgress(tour_id=self.tour_id)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "tour_id": self.tour_id,
            "completed": list(self.completed),
            "skipped": self.skipped,
            "last_step": self.last_step,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TourProgress:
        """Build progress from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Tour progress payload must be a mapping")
        completed = raw.get("completed", ())
        if isinstance(completed, (str, bytes)) or not isinstance(completed, Iterable):
            raise ValueError("Completed steps must be a sequence")
        return cls(
            tour_id=str(raw.get("tour_id", "")),
            completed=tuple(str(step) for step in completed),
            skipped=bool(raw.get("skipped", False)),
            last_step=str(raw.get("last_step", "")),
        )


@dataclass(frozen=True, slots=True)
class TourSummary:
    """A compact description of a tour and the user's progress."""

    id: str
    title: str
    step_count: int
    status: TourStatus
    progress: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "status", TourStatus.parse(self.status))
        if not 0.0 <= self.progress <= 1.0:
            raise ValueError("progress must be between 0 and 1")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "step_count": self.step_count,
            "status": self.status.value,
            "progress": self.progress,
        }


def summarize(tour: Tour, progress: TourProgress | None = None) -> TourSummary:
    """Summarize a tour and an optional progress record."""
    current = progress if progress is not None else TourProgress(tour_id=tour.id)
    return TourSummary(
        id=tour.id,
        title=tour.title,
        step_count=tour.step_count,
        status=current.status(tour),
        progress=current.progress_ratio(tour),
    )


def validate_tour(tour: Tour) -> tuple[ValidationIssue, ...]:
    """Check content-level tour invariants beyond construction."""
    issues: list[ValidationIssue] = []
    for position, step in enumerate(tour.steps):
        path = f"steps[{position}]"
        if len(step.body) > MAX_BODY_LENGTH:
            issues.append(
                ValidationIssue(
                    code="release.tour.body_too_long",
                    message=f"Step body exceeds {MAX_BODY_LENGTH} characters",
                    path=path,
                )
            )
        if step.anchor.startswith("#") and len(step.anchor) == 1:
            issues.append(
                ValidationIssue(
                    code="release.tour.invalid_anchor",
                    message="Anchor selector is empty",
                    path=f"{path}.anchor",
                )
            )
    if not tour.required_steps:
        issues.append(
            ValidationIssue(
                code="release.tour.no_required_steps",
                message="A tour needs at least one non-optional step",
                path="steps",
            )
        )
    return tuple(issues)


DEFAULT_TOURS: tuple[Tour, ...] = (
    Tour(
        id="first-run",
        title="Welcome to RedScribe",
        description="A short tour of the notebook, vault and command palette.",
        steps=(
            TourStep(
                id="welcome",
                anchor="#v6-shell",
                title="Your research desk",
                body="RedScribe keeps every note, finding and artifact in one local vault.",
                placement=Placement.CENTER,
            ),
            TourStep(
                id="notes",
                anchor="#surface-notes",
                title="Write notes",
                body="Capture CTF notes, pentest observations and payloads as markdown.",
                placement=Placement.RIGHT,
            ),
            TourStep(
                id="vault",
                anchor="#surface-vault",
                title="Lock secrets away",
                body="The vault stores checksummed documents with full revision history.",
                placement=Placement.RIGHT,
                completion=CompletionRule.INTERACT,
            ),
            TourStep(
                id="palette",
                anchor="#command-palette",
                title="Jump anywhere",
                body="Press Ctrl+K to open the command palette from any screen.",
                placement=Placement.BOTTOM,
                optional=True,
            ),
        ),
    ),
    Tour(
        id="power-user",
        title="Power user shortcuts",
        description="Advanced moves once the basics feel natural.",
        steps=(
            TourStep(
                id="graph",
                anchor="#surface-graph",
                title="Trace the graph",
                body="Link findings to evidence and walk the attack path visually.",
                placement=Placement.LEFT,
            ),
            TourStep(
                id="playbooks",
                anchor="#surface-playbooks",
                title="Automate a playbook",
                body="Run a repeatable checklist and let RedScribe record each step.",
                placement=Placement.LEFT,
                completion=CompletionRule.AUTO_ADVANCE,
            ),
            TourStep(
                id="export",
                anchor="#report-export",
                title="Ship the report",
                body="Export a polished report with findings, evidence and severity.",
                placement=Placement.TOP,
            ),
        ),
    ),
)
