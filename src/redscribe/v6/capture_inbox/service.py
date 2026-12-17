"""The capture inbox service that orchestrates parsing, storage and triage.

The service is the only place that knows the full pipeline: classify raw text,
fingerprint each candidate, ingest it (or record a duplicate), apply triage
transitions from the state machine, expand templates into note drafts and keep
the audit trail honest. It is deterministic -- repeated calls with the same
input produce the same items, ids and audit sequences.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from redscribe.v6.capture_inbox.classifier import classify_capture, classify_text
from redscribe.v6.capture_inbox.fingerprints import fingerprint_text
from redscribe.v6.capture_inbox.storage import InboxStore, InboxStoreError
from redscribe.v6.capture_inbox.templates import TemplateRegistry, expand
from redscribe.v6.capture_inbox.triage import resolve
from redscribe.v6.capture_inbox.types import (
    API_VERSION,
    DEFAULT_PAGE_SIZE,
    MAX_BATCH,
    MAX_PAGE_SIZE,
    AuditEntry,
    BatchTriageResult,
    Candidate,
    CaptureItem,
    CaptureKind,
    CaptureResult,
    Classification,
    ConversionResult,
    DuplicateRecord,
    ExpansionResult,
    InboxStats,
    ItemPage,
    NoteDraft,
    NoteTemplate,
    TemplateSection,
    TriageAction,
    TriageOutcome,
    TriageState,
    ValidationIssue,
    count_by,
    normalize_tags,
)
from redscribe.v6.capture_inbox.validation import (
    ValidationReport,
    validate_batch_ids,
    validate_capture_text,
    validate_reason_value,
    validate_tags,
)

SORT_ORDERS: tuple[str, ...] = ("recent", "oldest", "kind", "state")
_STATE_ORDER: Mapping[TriageState, int] = {state: index for index, state in enumerate(TriageState)}


class CaptureInboxError(RuntimeError):
    """Raised for invalid inbox operations.

    ``code`` mirrors the API error code so the adapter can map it to a status
    without inspecting the message.
    """

    def __init__(self, message: str, *, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.code = code


def _message(report: ValidationReport) -> str:
    """Return the first issue message of a report."""
    first = report.first()
    return first.message if first is not None else "Validation failed"


def _sort_items(items: Sequence[CaptureItem], sort: str) -> tuple[CaptureItem, ...]:
    """Order items by one of the supported sort keys."""
    if sort == "recent":
        return tuple(sorted(items, key=lambda item: -item.sequence))
    if sort == "oldest":
        return tuple(sorted(items, key=lambda item: item.sequence))
    if sort == "kind":
        return tuple(sorted(items, key=lambda item: (item.kind.priority, -item.sequence)))
    if sort == "state":
        return tuple(sorted(items, key=lambda item: (_STATE_ORDER[item.state], -item.sequence)))
    raise CaptureInboxError(f"Unknown sort order: {sort}")


class CaptureInboxService:
    """Facade coordinating the capture pipeline, triage and templates."""

    def __init__(
        self,
        *,
        store: InboxStore | None = None,
        templates: TemplateRegistry | None = None,
        source: str = "manual",
    ) -> None:
        self.store = InboxStore() if store is None else store
        self.registry = TemplateRegistry.builtin() if templates is None else templates
        if not isinstance(self.registry, TemplateRegistry):
            raise CaptureInboxError("templates must be a TemplateRegistry")
        self.source = source

    def capture(
        self,
        text: str,
        *,
        source: str = "",
        tags: Iterable[str] = (),
    ) -> CaptureResult:
        """Classify raw text, store new items and record duplicates."""
        report = validate_capture_text(text)
        if not report.ok:
            raise CaptureInboxError(_message(report))
        tag_values = tuple(tags)
        tag_report = validate_tags(tag_values)
        if not tag_report.ok:
            raise CaptureInboxError(_message(tag_report))
        normalized_tags = normalize_tags(tag_values)
        entries = []
        for candidate in classify_capture(text):
            fingerprint = fingerprint_text(candidate.kind, candidate.text)
            entries.append(
                self.store.ingest(
                    candidate.kind,
                    candidate.text,
                    fingerprint,
                    score=candidate.score,
                    metadata=candidate.metadata,
                    evidence=candidate.evidence,
                    source=source or self.source,
                    tags=normalized_tags,
                )
            )
        return CaptureResult(tuple(entries))

    def capture_many(
        self,
        texts: Iterable[str],
        *,
        source: str = "",
        tags: Iterable[str] = (),
    ) -> tuple[CaptureResult, ...]:
        """Capture several texts in order."""
        values = tuple(texts)
        if len(values) > MAX_BATCH:
            raise CaptureInboxError(f"At most {MAX_BATCH} captures per batch")
        return tuple(self.capture(text, source=source, tags=tags) for text in values)

    def preview(self, text: str) -> tuple[Candidate, ...]:
        """Classify raw text without storing anything."""
        report = validate_capture_text(text)
        if not report.ok:
            raise CaptureInboxError(_message(report))
        return classify_capture(text)

    def classify(self, text: str) -> Classification:
        """Classify one piece of text into its most likely kind."""
        if not isinstance(text, str):
            raise CaptureInboxError("Text must be a string")
        return classify_text(text)

    def get(self, item_id: str) -> CaptureItem | None:
        """Return an item by id."""
        return self.store.get(item_id)

    def require(self, item_id: str) -> CaptureItem:
        """Return an item by id, raising a domain error when missing."""
        item = self.store.get(item_id)
        if item is None:
            raise CaptureInboxError(f"Unknown item: {item_id}", code="not_found")
        return item

    def items(
        self,
        *,
        state: TriageState | str | None = None,
        kind: CaptureKind | str | None = None,
        page: int = 1,
        per_page: int = DEFAULT_PAGE_SIZE,
        sort: str = "recent",
    ) -> ItemPage:
        """Return a filtered, sorted page of items."""
        if not isinstance(page, int) or isinstance(page, bool) or page < 1:
            raise CaptureInboxError("page must be a positive integer")
        if (
            not isinstance(per_page, int)
            or isinstance(per_page, bool)
            or not 1 <= per_page <= MAX_PAGE_SIZE
        ):
            raise CaptureInboxError(f"per_page must be between 1 and {MAX_PAGE_SIZE}")
        if sort not in SORT_ORDERS:
            raise CaptureInboxError(f"Unknown sort order: {sort}")
        resolved_state = None if state is None else TriageState.parse(state)
        resolved_kind = None if kind is None else CaptureKind.parse(kind)
        records = [
            item
            for item in self.store.list()
            if (resolved_state is None or item.state is resolved_state)
            and (resolved_kind is None or item.kind is resolved_kind)
        ]
        ordered = _sort_items(records, sort)
        total = len(ordered)
        start = (page - 1) * per_page
        return ItemPage(
            items=ordered[start : start + per_page],
            page=page,
            per_page=per_page,
            total=total,
        )

    def triage(
        self,
        item_id: str,
        action: TriageAction | str,
        *,
        reason: str = "",
        template_id: str = "",
        include_secret: bool = False,
    ) -> TriageOutcome:
        """Apply one triage action, expanding a template on conversion."""
        if not isinstance(item_id, str) or not item_id.strip():
            raise CaptureInboxError("Item id cannot be blank")
        reason_report = validate_reason_value(reason)
        if not reason_report.ok:
            raise CaptureInboxError(_message(reason_report))
        item = self.store.get(item_id)
        if item is None:
            resolved = TriageAction.parse(action)
            return TriageOutcome(
                item_id=item_id,
                action=resolved,
                from_state=TriageState.NEW,
                to_state=TriageState.NEW,
                ok=False,
                code="unknown_item",
                message=f"Unknown item: {item_id}",
            )
        outcome = resolve(item.state, action, reason=reason, item_id=item.id)
        if not outcome.ok:
            return outcome
        draft: NoteDraft | None = None
        if outcome.action is TriageAction.CONVERT:
            if template_id:
                template = self.registry.get(template_id)
                if template is None:
                    return outcome.with_code("unknown_template", f"Unknown template: {template_id}")
            else:
                template = self.registry.default_for(item.kind)
            if template is None:
                return outcome.with_code(
                    "template_required", f"No template for kind: {item.kind.value}"
                )
            expansion = expand(template, item, include_secret=include_secret)
            if not expansion.ok or expansion.draft is None:
                message = (
                    expansion.issues[0].message if expansion.issues else "Template expansion failed"
                )
                return outcome.with_code("expansion_failed", message)
            draft = expansion.draft
        detail = {"action": outcome.action.value}
        if draft is not None:
            detail["template"] = draft.template_id
        updated, audit = self.store.set_state(
            item.id,
            outcome.to_state,
            action=outcome.action,
            reason=outcome.reason,
            detail=detail,
        )
        return TriageOutcome(
            item_id=item.id,
            action=outcome.action,
            from_state=outcome.from_state,
            to_state=updated.state,
            ok=True,
            code=outcome.code,
            reason=outcome.reason,
            draft=draft,
            audit=audit,
        )

    def accept(self, item_id: str) -> TriageOutcome:
        """Accept an item."""
        return self.triage(item_id, TriageAction.ACCEPT)

    def reject(self, item_id: str, reason: str) -> TriageOutcome:
        """Reject an item, recording a required reason."""
        return self.triage(item_id, TriageAction.REJECT, reason=reason)

    def snooze(self, item_id: str, reason: str = "") -> TriageOutcome:
        """Snooze an item."""
        return self.triage(item_id, TriageAction.SNOOZE, reason=reason)

    def wake(self, item_id: str) -> TriageOutcome:
        """Wake a snoozed item."""
        return self.triage(item_id, TriageAction.WAKE)

    def reopen(self, item_id: str, reason: str = "") -> TriageOutcome:
        """Reopen a rejected item."""
        return self.triage(item_id, TriageAction.REOPEN, reason=reason)

    def convert(
        self,
        item_id: str,
        template_id: str = "",
        *,
        include_secret: bool = False,
    ) -> ConversionResult:
        """Convert an accepted item into a note draft."""
        outcome = self.triage(
            item_id,
            TriageAction.CONVERT,
            template_id=template_id,
            include_secret=include_secret,
        )
        if not outcome.ok or outcome.draft is None or outcome.audit is None:
            code = "not_found" if outcome.code == "unknown_item" else "invalid_request"
            raise CaptureInboxError(outcome.message or outcome.code, code=code)
        return ConversionResult(
            item=self.require(item_id),
            draft=outcome.draft,
            audit=outcome.audit,
        )

    def expand(
        self,
        item_id: str,
        template_id: str = "",
        *,
        include_secret: bool = False,
    ) -> ExpansionResult:
        """Preview a template expansion without changing state."""
        item = self.store.get(item_id)
        if item is None:
            return ExpansionResult(
                issues=(
                    ValidationIssue(
                        code="unknown_item",
                        message=f"Unknown item: {item_id}",
                        path="id",
                    ),
                )
            )
        if template_id:
            template = self.registry.get(template_id)
            if template is None:
                return ExpansionResult(
                    issues=(
                        ValidationIssue(
                            code="unknown_template",
                            message=f"Unknown template: {template_id}",
                            path="template",
                        ),
                    )
                )
        else:
            template = self.registry.default_for(item.kind)
        if template is None:
            return ExpansionResult(
                issues=(
                    ValidationIssue(
                        code="template_required",
                        message=f"No template for kind: {item.kind.value}",
                        path="template",
                    ),
                )
            )
        return expand(template, item, include_secret=include_secret)

    def batch_triage(
        self,
        item_ids: Iterable[str],
        action: TriageAction | str,
        *,
        reason: str = "",
    ) -> BatchTriageResult:
        """Apply one action to many items and audit the aggregate."""
        resolved_action = TriageAction.parse(action)
        ids = tuple(item_ids)
        report = validate_batch_ids(ids)
        if not report.ok:
            return BatchTriageResult(action=resolved_action, issues=report.issues)
        outcomes = tuple(self.triage(item_id, resolved_action, reason=reason) for item_id in ids)
        result = BatchTriageResult(action=resolved_action, outcomes=outcomes)
        self.store.record_batch(
            resolved_action,
            requested=len(ids),
            applied=len(result.applied),
            skipped=len(result.skipped),
        )
        return result

    def templates(self) -> tuple[NoteTemplate, ...]:
        """Return every registered template."""
        return self.registry.all()

    def template(self, template_id: str) -> NoteTemplate | None:
        """Return a template by id."""
        return self.registry.get(template_id)

    def register_template(
        self,
        template: NoteTemplate,
        *,
        replace: bool = False,
    ) -> NoteTemplate:
        """Register a template after validating its placeholders and tags."""
        if not isinstance(template, NoteTemplate):
            raise CaptureInboxError("Template must be a NoteTemplate")
        probe = TemplateRegistry((*self.registry.all(), template))
        issues = probe.validate()
        if issues:
            raise CaptureInboxError(issues[0].message)
        existed = self.registry.get(template.id) is not None
        try:
            stored = self.registry.register(template, replace=replace)
        except ValueError as error:
            raise CaptureInboxError(str(error), code="conflict") from error
        self.store.record_template(stored.id, replaced=existed and replace)
        return stored

    def duplicates(self, item_id: str = "") -> tuple[DuplicateRecord, ...]:
        """Return duplicate records, optionally for one item."""
        if item_id and self.store.get(item_id) is None:
            raise CaptureInboxError(f"Unknown item: {item_id}", code="not_found")
        return self.store.duplicates(item_id)

    def duplicate_counts(self) -> dict[str, int]:
        """Count duplicates per original item id."""
        return self.store.duplicate_counts()

    def audit_entries(
        self,
        *,
        since: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
        item_id: str = "",
    ) -> tuple[AuditEntry, ...]:
        """Return a page of audit entries."""
        if not isinstance(since, int) or isinstance(since, bool) or since < 0:
            raise CaptureInboxError("since must be a non-negative integer")
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise CaptureInboxError("limit must be a positive integer")
        return self.store.audit.entries(since=since, limit=limit, item_id=item_id)

    def stats(self) -> InboxStats:
        """Return deterministic inbox counters."""
        items = self.store.list()
        by_state = count_by(item.state.value for item in items)
        by_kind = count_by(item.kind.value for item in items)
        pending = sum(
            by_state.get(state.value, 0)
            for state in (TriageState.NEW, TriageState.ACCEPTED, TriageState.SNOOZED)
        )
        return InboxStats(
            total=len(items),
            by_state=by_state,
            by_kind=by_kind,
            duplicates=len(self.store.duplicates()),
            audit_head=self.store.audit.sequence,
            fingerprints=self.store.fingerprint_count,
            pending=pending,
            converted=by_state.get(TriageState.CONVERTED.value, 0),
        )

    def validate(self) -> ValidationReport:
        """Validate the store and every registered template."""
        report = ValidationReport()
        report.extend(self.store.validate())
        report.extend(self.registry.validate())
        return report

    def health_report(self) -> dict[str, object]:
        """Return a deterministic health summary."""
        report = self.validate()
        stats = self.stats()
        return {
            "status": "ok" if report.ok else "degraded",
            "version": API_VERSION,
            "items": stats.total,
            "pending": stats.pending,
            "converted": stats.converted,
            "duplicates": stats.duplicates,
            "fingerprints": stats.fingerprints,
            "audit_head": stats.audit_head,
            "templates": len(self.registry),
            "by_state": dict(stats.by_state),
            "by_kind": dict(stats.by_kind),
            "issues": [issue.as_dict() for issue in report.issues],
        }

    def snapshot(self) -> dict[str, object]:
        """Return a complete, serializable service snapshot."""
        return {
            "version": API_VERSION,
            "store": self.store.snapshot(),
            "templates": list(self.registry.snapshot()),
        }

    def restore(self, snapshot: Mapping[str, Any]) -> None:
        """Validate and restore a service snapshot."""
        if not isinstance(snapshot, Mapping):
            raise CaptureInboxError("Snapshot must be a mapping")
        store_payload = snapshot.get("store")
        if not isinstance(store_payload, Mapping):
            raise CaptureInboxError("Snapshot requires a store section")
        try:
            self.store.restore(store_payload)
        except InboxStoreError as error:
            raise CaptureInboxError(str(error)) from error
        templates = snapshot.get("templates")
        if templates is not None:
            if isinstance(templates, (str, bytes)) or not isinstance(templates, Sequence):
                raise CaptureInboxError("Snapshot templates must be a sequence")
            for entry in templates:
                if not isinstance(entry, Mapping):
                    raise CaptureInboxError("Template entries must be mappings")
            self.registry.restore(templates)

    def reset(self) -> None:
        """Clear items and restore the built-in template catalog."""
        self.store.clear()
        self.registry = TemplateRegistry.builtin()


def create_service(source: str = "manual") -> CaptureInboxService:
    """Build a service with the built-in templates."""
    return CaptureInboxService(source=source)


def template_section(label: str, field: str, required: bool = False) -> TemplateSection:
    """Build a template section, validating its label and field."""
    return TemplateSection(label=label, field=field, required=required)
