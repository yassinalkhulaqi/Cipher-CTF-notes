"""The release polish service that coordinates every product-quality system.

The service owns the error catalog, budget suite, onboarding tours, empty
states, skeleton library, release notes and feature flags. Every mutation
bumps one monotonic revision counter and appends a sequenced
:class:`ServiceEvent`, so snapshots and health reports are reproducible and
never depend on the wall clock.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.release.budgets import (
    BudgetBaseline,
    BudgetEvaluation,
    BudgetSuite,
    Measurement,
    PerformanceBudget,
    RegressionReport,
    compare_to_baseline,
    default_budget_suite,
    evaluate,
    summarize,
)
from redscribe.v6.release.flags import (
    FlagDefinition,
    FlagEvaluation,
    FlagSet,
    default_flag_set,
)
from redscribe.v6.release.notes import (
    DEFAULT_NOTES,
    ReleaseNotes,
    sort_releases,
    validate_release_notes,
)
from redscribe.v6.release.onboarding import (
    DEFAULT_TOURS,
    Tour,
    TourProgress,
    TourSummary,
    validate_tour,
)
from redscribe.v6.release.onboarding import (
    summarize as summarize_tour,
)
from redscribe.v6.release.storage import ReleaseStore, StorageError
from redscribe.v6.release.surfaces import (
    EmptyState,
    EmptyStateCatalog,
    SkeletonLayout,
    SkeletonLibrary,
    default_empty_catalog,
    default_skeleton_library,
)
from redscribe.v6.release.taxonomy import (
    AppError,
    ErrorCatalog,
    TaxonomyError,
    default_error_catalog,
    domain_of_code,
)
from redscribe.v6.release.types import (
    ErrorDomain,
    ErrorSeverity,
    ServiceEvent,
    TourStatus,
    as_int,
    canonical_json,
    require_text,
)
from redscribe.v6.release.validation import (
    validate_budget_suite,
    validate_empty_catalog,
    validate_error_catalog,
    validate_flag_set,
    validate_release_notes_payload,
    validate_skeleton_library,
    validate_tour_payload,
)

MAX_EVENTS = 200
SNAPSHOT_VERSION = "6.0"


class ReleaseError(RuntimeError):
    """Raised for invalid release service operations, carrying a catalogued error."""

    def __init__(
        self,
        error: AppError,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(error.message)
        self.error = error
        self.details: dict[str, Any] = dict(details or {})

    @property
    def code(self) -> str:
        """Return the catalogued error code."""
        return self.error.code

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {**self.error.as_dict(), "details": dict(self.details)}


class ReleaseService:
    """Facade over the release polish catalogs, budgets, tours and flags."""

    def __init__(
        self,
        *,
        catalog: ErrorCatalog | None = None,
        budgets: BudgetSuite | None = None,
        store: ReleaseStore | None = None,
        flags: FlagSet | None = None,
    ) -> None:
        self.catalog = default_error_catalog() if catalog is None else catalog
        self.budgets = default_budget_suite() if budgets is None else budgets
        self.store = ReleaseStore() if store is None else store
        self.flags = default_flag_set() if flags is None else flags
        self.empty: EmptyStateCatalog = default_empty_catalog()
        self.skeletons: SkeletonLibrary = default_skeleton_library()
        self.tours: dict[str, Tour] = {tour.id: tour for tour in DEFAULT_TOURS}
        self.notes: dict[str, ReleaseNotes] = {DEFAULT_NOTES.version: DEFAULT_NOTES}
        self._revision = 0
        self._sequence = 0
        self._measurement_sequence = 0
        self._events: list[ServiceEvent] = []

    @property
    def revision(self) -> int:
        """Return the monotonic revision counter."""
        return self._revision

    @property
    def sequence(self) -> int:
        """Return the monotonic event sequence."""
        return self._sequence

    def events(self) -> tuple[ServiceEvent, ...]:
        """Return the retained event log in order."""
        return tuple(self._events)

    def _record(self, topic: str, **fields: object) -> ServiceEvent:
        """Bump the revision and append one sequenced event."""
        self._revision += 1
        self._sequence += 1
        event = ServiceEvent(
            sequence=self._sequence,
            topic=topic,
            revision=self._revision,
            fields=dict(fields),
        )
        self._events.append(event)
        if len(self._events) > MAX_EVENTS:
            del self._events[: len(self._events) - MAX_EVENTS]
        return event

    def _resolve_error(self, code: str) -> AppError:
        """Return a catalogued error or a deterministic fallback for a code."""
        entry = self.catalog.get(code)
        if entry is not None:
            return entry
        return AppError(
            code=code,
            domain=domain_of_code(code),
            severity=ErrorSeverity.ERROR,
            message="An unexpected error occurred",
            remediation="Retry the action; if it persists, restart RedScribe.",
        )

    # Errors -------------------------------------------------------------

    def register_error(self, error: AppError) -> AppError:
        """Add one error to the catalog, refusing duplicates."""
        try:
            registered = self.catalog.register(error)
        except TaxonomyError as exc:
            raise ReleaseError(
                self._resolve_error("validation.duplicate_code"),
                {"code": error.code},
            ) from exc
        self._record("errors.registered", code=registered.code)
        return registered

    def lookup_error(self, code: str) -> AppError | None:
        """Return an error by code."""
        return self.catalog.get(code)

    def require_error(self, code: str) -> AppError:
        """Return an error by code or raise a catalogued release error."""
        entry = self.catalog.get(code)
        if entry is None:
            raise ReleaseError(
                self._resolve_error("storage.missing"),
                {"code": code},
            )
        return entry

    def explain_exception(self, exception: BaseException) -> AppError:
        """Map an exception onto a catalogued error."""
        return self.catalog.explain(exception)

    def errors_by_domain(self, domain: ErrorDomain | str) -> tuple[AppError, ...]:
        """Return catalogued errors of one domain."""
        return self.catalog.by_domain(domain)

    # Budgets ------------------------------------------------------------

    def add_budget(self, budget: PerformanceBudget) -> PerformanceBudget:
        """Register one performance budget."""
        registered = self.budgets.register(budget)
        self._record("budgets.registered", budget=registered.name)
        return registered

    def budget(self, name: str) -> PerformanceBudget | None:
        """Return a budget by name."""
        return self.budgets.get(name)

    def record_measurement(
        self,
        name: str,
        ticks: int,
        allocations: int,
        *,
        label: str = "",
    ) -> Measurement:
        """Record one measurement for a budget with a monotonic sequence."""
        self.budgets.require(name)
        self._measurement_sequence += 1
        measurement = Measurement(
            budget=name,
            ticks=ticks,
            allocations=allocations,
            sequence=self._measurement_sequence,
            label=label,
        )
        self.store.put(
            "measurements",
            f"{name}-{measurement.sequence:04d}",
            measurement.as_dict(),
            label="measure",
        )
        self._record(
            "budgets.measured",
            budget=name,
            sequence=measurement.sequence,
            ticks=measurement.ticks,
            allocations=measurement.allocations,
        )
        return measurement

    def measurements(self, name: str | None = None) -> tuple[Measurement, ...]:
        """Return recorded measurements in sequence order."""
        entries = self.store.list("measurements")
        values = tuple(Measurement.from_dict(entry.payload) for entry in entries)
        if name is None:
            return values
        normalized = name.strip().casefold()
        return tuple(value for value in values if value.budget == normalized)

    def latest_measurement(self, name: str) -> Measurement | None:
        """Return the most recent measurement for a budget."""
        entries = self.measurements(name)
        return entries[-1] if entries else None

    def evaluate_budget(self, name: str) -> BudgetEvaluation:
        """Evaluate the latest measurement of a budget."""
        budget = self.budgets.require(name)
        measurement = self.latest_measurement(name)
        if measurement is None:
            raise ReleaseError(
                self._resolve_error("storage.missing"),
                {"budget": name},
            )
        return evaluate(budget, measurement)

    def evaluate_all(self) -> tuple[BudgetEvaluation, ...]:
        """Evaluate the latest measurement of every measured budget."""
        return tuple(
            self.evaluate_budget(name)
            for name in self.budgets.names()
            if self.latest_measurement(name) is not None
        )

    def baseline(self, *, label: str = "") -> BudgetBaseline:
        """Build a baseline from the latest measurements."""
        return BudgetBaseline.from_measurements(self.measurements(), label=label)

    def compare_against(
        self,
        baseline: BudgetBaseline,
        *,
        threshold: float = 0.1,
    ) -> RegressionReport:
        """Compare the latest evaluations against a baseline."""
        return compare_to_baseline(baseline, self.evaluate_all(), threshold=threshold)

    def budget_summary(self) -> dict[str, int]:
        """Count the latest evaluations per outcome."""
        return summarize(self.evaluate_all())

    # Onboarding ---------------------------------------------------------

    def put_tour(self, tour: Tour) -> Tour:
        """Register or replace an onboarding tour."""
        issues = validate_tour(tour)
        if issues:
            raise ReleaseError(
                self._resolve_error("onboarding.invalid_tour"),
                {"issues": [issue.as_dict() for issue in issues]},
            )
        self.tours[tour.id] = tour
        self._record("tours.registered", tour=tour.id, steps=tour.step_count)
        return tour

    def tour(self, tour_id: str) -> Tour | None:
        """Return a tour by identifier."""
        return self.tours.get(tour_id)

    def require_tour(self, tour_id: str) -> Tour:
        """Return a tour or raise a catalogued release error."""
        tour = self.tour(tour_id)
        if tour is None:
            raise ReleaseError(
                self._resolve_error("storage.missing"),
                {"tour": tour_id},
            )
        return tour

    def tour_ids(self) -> tuple[str, ...]:
        """Return tour identifiers in stable order."""
        return tuple(sorted(self.tours))

    def tour_summaries(self) -> tuple[TourSummary, ...]:
        """Summarize every tour with the current progress."""
        return tuple(
            summarize_tour(self.tours[tour_id], self.progress(tour_id))
            for tour_id in self.tour_ids()
        )

    def progress(self, tour_id: str) -> TourProgress | None:
        """Return stored progress for a tour."""
        entry = self.store.get("progress", tour_id)
        if entry is None:
            return None
        return TourProgress.from_dict(entry.payload)

    def _save_progress(self, progress: TourProgress) -> TourProgress:
        """Persist progress and record an event."""
        self.store.put("progress", progress.tour_id, progress.as_dict(), label="progress")
        self._record(
            "tours.progress",
            tour=progress.tour_id,
            completed=len(progress.completed),
            skipped=progress.skipped,
        )
        return progress

    def start_tour(self, tour_id: str) -> TourProgress:
        """Start a tour, keeping any existing progress."""
        tour = self.require_tour(tour_id)
        existing = self.progress(tour_id)
        if existing is not None:
            return existing
        return self._save_progress(TourProgress.start(tour))

    def complete_step(
        self,
        tour_id: str,
        step_id: str,
        *,
        interacted: bool = False,
    ) -> TourProgress:
        """Complete one tour step, enforcing its completion rule."""
        tour = self.require_tour(tour_id)
        current = self.progress(tour_id) or TourProgress.start(tour)
        try:
            updated = current.complete(tour, step_id, interacted=interacted)
        except KeyError as exc:
            raise ReleaseError(
                self._resolve_error("onboarding.step_missing"),
                {"tour": tour_id, "step": step_id},
            ) from exc
        except ValueError as exc:
            raise ReleaseError(
                self._resolve_error("onboarding.invalid_tour"),
                {"tour": tour_id, "step": step_id, "reason": str(exc)},
            ) from exc
        return self._save_progress(updated)

    def skip_tour(self, tour_id: str) -> TourProgress:
        """Skip the remainder of a tour."""
        self.require_tour(tour_id)
        current = self.progress(tour_id) or TourProgress.start(self.tours[tour_id])
        return self._save_progress(current.skip())

    def resume_tour(self, tour_id: str) -> TourProgress:
        """Resume a skipped tour."""
        self.require_tour(tour_id)
        current = self.progress(tour_id) or TourProgress.start(self.tours[tour_id])
        return self._save_progress(current.resume())

    def reset_tour(self, tour_id: str) -> TourProgress:
        """Reset a tour to its initial state."""
        tour = self.require_tour(tour_id)
        return self._save_progress(TourProgress.start(tour))

    def tour_status(self, tour_id: str) -> TourStatus:
        """Return the status of a tour for the current user."""
        tour = self.require_tour(tour_id)
        current = self.progress(tour_id) or TourProgress.start(tour)
        return current.status(tour)

    def next_step(self, tour_id: str) -> str:
        """Return the next incomplete step id, or an empty string."""
        tour = self.require_tour(tour_id)
        current = self.progress(tour_id) or TourProgress.start(tour)
        step = current.next_step(tour)
        return "" if step is None else step.id

    # Surfaces -----------------------------------------------------------

    def put_empty_state(self, state: EmptyState, *, replace: bool = True) -> EmptyState:
        """Register or replace a contextual empty state."""
        stored = self.empty.register(state, replace=replace)
        self._record("surfaces.empty", surface=stored.surface.value)
        return stored

    def empty_state(self, surface: str) -> EmptyState | None:
        """Return the empty state for a surface."""
        return self.empty.get(surface)

    def put_skeleton(self, layout: SkeletonLayout, *, replace: bool = True) -> SkeletonLayout:
        """Register or replace a skeleton layout."""
        stored = self.skeletons.register(layout, replace=replace)
        self._record("surfaces.skeleton", skeleton=stored.name)
        return stored

    def skeleton(self, name: str) -> SkeletonLayout | None:
        """Return a skeleton layout by name."""
        return self.skeletons.get(name)

    # Release notes ------------------------------------------------------

    def publish_notes(self, notes: ReleaseNotes) -> ReleaseNotes:
        """Publish release notes after content validation."""
        issues = validate_release_notes(notes)
        blocking = [issue for issue in issues if not issue.code.endswith("missing_added")]
        if blocking:
            code = (
                "notes.insecure_link"
                if any(issue.code.endswith("insecure_link") for issue in blocking)
                else "notes.invalid_version"
            )
            raise ReleaseError(
                self._resolve_error(code),
                {"issues": [issue.as_dict() for issue in blocking]},
            )
        self.notes[notes.version] = notes
        self.store.put(
            "notes",
            f"v{notes.version.replace('.', '_')}",
            notes.as_dict(),
            label="notes",
        )
        self._record("notes.published", version=notes.version, entries=notes.entry_count)
        return notes

    def notes_for(self, version: str) -> ReleaseNotes | None:
        """Return notes by version."""
        return self.notes.get(version)

    def release_list(self) -> tuple[ReleaseNotes, ...]:
        """Return all releases, newest first."""
        return sort_releases(self.notes.values(), newest_first=True)

    def latest_notes(self) -> ReleaseNotes | None:
        """Return the newest release notes."""
        releases = self.release_list()
        return releases[0] if releases else None

    def render_notes(self, version: str) -> str:
        """Render notes for a version as markdown."""
        notes = self.notes_for(version)
        if notes is None:
            raise ReleaseError(
                self._resolve_error("storage.missing"),
                {"version": version},
            )
        return notes.render_markdown()

    # Feature flags ------------------------------------------------------

    def define_flag(self, definition: FlagDefinition) -> FlagDefinition:
        """Define or replace a feature flag."""
        self.flags = self.flags.with_definition(definition)
        self._record("flags.defined", flag=definition.key, rollout=definition.rollout)
        return definition

    def flag(self, key: str) -> FlagDefinition | None:
        """Return a flag definition by key."""
        return self.flags.get(key)

    def evaluate_flag(self, key: str, subject: str) -> FlagEvaluation:
        """Evaluate one flag for a subject."""
        try:
            evaluation = self.flags.evaluate(key, subject)
        except KeyError as exc:
            raise ReleaseError(
                self._resolve_error("flags.unknown_flag"),
                {"flag": key},
            ) from exc
        self._record(
            "flags.evaluated",
            flag=evaluation.key,
            enabled=evaluation.enabled,
            reason=evaluation.reason.value,
        )
        return evaluation

    def evaluate_flags(self, subject: str) -> tuple[FlagEvaluation, ...]:
        """Evaluate every flag for a subject without recording events."""
        return self.flags.evaluate_all(subject)

    # Diagnostics --------------------------------------------------------

    def validate(self) -> ValidationReport:
        """Validate every subsystem and merge their issues."""
        report = ValidationReport()
        report.merge(validate_error_catalog(self.catalog))
        report.merge(validate_budget_suite(self.budgets))
        report.merge(validate_empty_catalog(self.empty))
        report.merge(validate_skeleton_library(self.skeletons))
        report.merge(validate_flag_set(self.flags))
        for tour_id in self.tour_ids():
            report.merge(validate_tour_payload(self.tours[tour_id].as_dict(), f"tours.{tour_id}"))
        for version, notes in sorted(self.notes.items()):
            report.merge(validate_release_notes_payload(notes.as_dict(), f"notes.{version}"))
        for issue in self.store.integrity_check():
            report.add(issue)
        return report

    def health_report(self) -> dict[str, object]:
        """Return a deterministic health summary."""
        report = self.validate()
        return {
            "status": "ok" if report.ok else "degraded",
            "version": SNAPSHOT_VERSION,
            "revision": self._revision,
            "sequence": self._sequence,
            "counts": {
                "errors": len(self.catalog),
                "budgets": len(self.budgets),
                "tours": len(self.tours),
                "notes": len(self.notes),
                "flags": len(self.flags),
                "empty_states": len(self.empty),
                "skeletons": len(self.skeletons),
                "documents": len(self.store),
                "events": len(self._events),
            },
            "domains": [domain.value for domain in self.catalog.domains()],
            "budget_outcomes": self.budget_summary(),
            "validation": report.as_dict(),
        }

    def snapshot(self) -> dict[str, object]:
        """Return a complete, serializable service snapshot."""
        return {
            "version": SNAPSHOT_VERSION,
            "revision": self._revision,
            "sequence": self._sequence,
            "measurement_sequence": self._measurement_sequence,
            "errors": [entry.as_dict() for entry in self.catalog],
            "budgets": [budget.as_dict() for budget in self.budgets.ordered()],
            "tours": [self.tours[tour_id].as_dict() for tour_id in self.tour_ids()],
            "notes": [notes.as_dict() for notes in sort_releases(self.notes.values())],
            "flags": self.flags.as_dict(),
            "empty": self.empty.as_dict(),
            "skeletons": self.skeletons.as_dict(),
            "store": self.store.snapshot(),
            "events": [event.as_dict() for event in self._events],
        }

    def restore(self, snapshot: Mapping[str, Any]) -> None:
        """Validate and restore a service snapshot."""
        if not isinstance(snapshot, Mapping):
            raise ReleaseError(self._resolve_error("validation.invalid_type"))
        required = (
            "version",
            "errors",
            "budgets",
            "tours",
            "notes",
            "flags",
            "empty",
            "skeletons",
            "store",
        )
        missing = [name for name in required if name not in snapshot]
        if missing:
            raise ReleaseError(
                self._resolve_error("validation.missing_field"),
                {"missing": missing},
            )
        try:
            catalog = ErrorCatalog.from_entries(_sequence_of(snapshot["errors"]))
            budgets = BudgetSuite(
                PerformanceBudget.from_dict(entry) for entry in _sequence_of(snapshot["budgets"])
            )
            tours = tuple(Tour.from_dict(entry) for entry in _sequence_of(snapshot["tours"]))
            notes = tuple(
                ReleaseNotes.from_dict(entry) for entry in _sequence_of(snapshot["notes"])
            )
            flags = FlagSet.from_dict(_mapping_of(snapshot["flags"]))
            empty = EmptyStateCatalog.from_dict(_mapping_of(snapshot["empty"]))
            skeletons = SkeletonLibrary.from_dict(_mapping_of(snapshot["skeletons"]))
            isolation = ReleaseStore()
            isolation.restore(_mapping_of(snapshot["store"]))
        except (ValueError, TypeError, KeyError) as exc:
            raise ReleaseError(
                self._resolve_error("validation.invalid_value"),
                {"reason": str(exc)},
            ) from exc
        self.catalog = catalog
        self.budgets = budgets
        self.tours = {tour.id: tour for tour in tours}
        self.notes = {entry.version: entry for entry in notes}
        self.flags = flags
        self.empty = empty
        self.skeletons = skeletons
        self.store = isolation
        self._revision = as_int(snapshot.get("revision"), 0)
        self._sequence = as_int(snapshot.get("sequence"), 0)
        self._measurement_sequence = as_int(snapshot.get("measurement_sequence"), 0)
        self._events = []
        for raw in _sequence_of(snapshot.get("events", ())):
            fields = raw.get("fields", {})
            self._events.append(
                ServiceEvent(
                    sequence=as_int(raw.get("sequence"), 0),
                    topic=str(raw.get("topic", "")),
                    revision=as_int(raw.get("revision"), 0),
                    fields=fields if isinstance(fields, Mapping) else {},
                )
            )


def _sequence_of(value: object) -> tuple[Mapping[str, Any], ...]:
    """Return a tuple of mappings from a decoded sequence."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise ValueError("Expected a sequence of mappings")
    entries = tuple(value)
    for entry in entries:
        if not isinstance(entry, Mapping):
            raise ValueError("Expected a sequence of mappings")
    return tuple(entry for entry in entries if isinstance(entry, Mapping))


def _mapping_of(value: object) -> Mapping[str, Any]:
    """Return a mapping from a decoded payload."""
    if not isinstance(value, Mapping):
        raise ValueError("Expected a mapping")
    return value


def create_service() -> ReleaseService:
    """Build a release service with shipped defaults."""
    return ReleaseService()


def service_signature(service: ReleaseService) -> str:
    """Return a deterministic checksum of a service snapshot."""
    return canonical_json(service.snapshot())


def issue_codes(issues: Iterable[ValidationIssue]) -> tuple[str, ...]:
    """Return issue codes in first-seen order."""
    seen: dict[str, None] = {}
    for issue in issues:
        seen.setdefault(issue.code, None)
    return tuple(seen)


def describe_service(service: ReleaseService) -> str:
    """Render a compact service description."""
    health = service.health_report()
    counts = health["counts"]
    if not isinstance(counts, Mapping):
        return "release service"
    parts = ", ".join(f"{name}={value}" for name, value in sorted(counts.items()))
    return f"release {health['status']} ({parts})"


def explain_storage_error(error: StorageError) -> str:
    """Return a user-facing message for a storage failure."""
    return require_text(str(error), "storage error", 512)
