"""Dry-run dispatcher over a simulated in-memory context.

The dispatcher never touches the operating system. It resolves invocations
against a small simulated notebook (notes and findings), validates every
reference, and records typed results. A dry run executes the handler against a
clone of the context so that a command either fully succeeds or fully fails,
while the real context stays untouched.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from redscribe.v6.automation_cli.formatting import format_output
from redscribe.v6.automation_cli.macros import binding_map, expand_macro
from redscribe.v6.automation_cli.parse import parse_argv, parse_script
from redscribe.v6.automation_cli.registry import CommandRegistry
from redscribe.v6.automation_cli.types import (
    DISPATCH_INVALID_STATE,
    DISPATCH_NOT_FOUND,
    DISPATCH_UNKNOWN_COMMAND,
    MAX_TABLE_ROWS,
    CommandSpec,
    DispatchResult,
    DispatchStatus,
    ExampleSpec,
    FlagSpec,
    FlagType,
    Invocation,
    MacroDefinition,
    OutputFormat,
    PositionalSpec,
    ValidationIssue,
    canonical_json,
    checksum,
)


@dataclass(frozen=True, slots=True)
class Note:
    """A simulated notebook note."""

    id: str
    title: str
    body: str = ""
    tags: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"id": self.id, "title": self.title, "body": self.body, "tags": list(self.tags)}


@dataclass(frozen=True, slots=True)
class Finding:
    """A simulated finding attached to the notebook."""

    id: str
    title: str
    severity: str = "medium"
    note: str = ""

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "severity": self.severity,
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class ContextSnapshot:
    """An immutable view of the simulated context."""

    notes: tuple[Note, ...] = ()
    findings: tuple[Finding, ...] = ()
    next_note: int = 1
    next_finding: int = 1

    @property
    def digest(self) -> str:
        """Return a stable checksum of the snapshot."""
        return checksum(self.as_dict())

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "notes": [note.as_dict() for note in self.notes],
            "findings": [finding.as_dict() for finding in self.findings],
            "next_note": self.next_note,
            "next_finding": self.next_finding,
        }


@dataclass(slots=True)
class _ContextState:
    """Mutable storage behind the simulated context."""

    notes: dict[str, Note] = field(default_factory=dict)
    findings: dict[str, Finding] = field(default_factory=dict)
    next_note: int = 1
    next_finding: int = 1


class SimulatedContext:
    """A small deterministic notebook used to validate dispatched commands."""

    def __init__(self, state: _ContextState | None = None) -> None:
        self._state = _ContextState() if state is None else state

    def clone(self) -> SimulatedContext:
        """Return an independent copy with the same contents."""
        return SimulatedContext(
            _ContextState(
                notes=dict(self._state.notes),
                findings=dict(self._state.findings),
                next_note=self._state.next_note,
                next_finding=self._state.next_finding,
            )
        )

    def snapshot(self) -> ContextSnapshot:
        """Return an immutable view of the context."""
        return ContextSnapshot(
            notes=tuple(self._state.notes[key] for key in sorted(self._state.notes)),
            findings=tuple(self._state.findings[key] for key in sorted(self._state.findings)),
            next_note=self._state.next_note,
            next_finding=self._state.next_finding,
        )

    def note(self, note_id: str) -> Note | None:
        """Return a note by id."""
        return self._state.notes.get(note_id)

    def finding(self, finding_id: str) -> Finding | None:
        """Return a finding by id."""
        return self._state.findings.get(finding_id)

    def notes(self) -> tuple[Note, ...]:
        """Return notes sorted by id."""
        return tuple(self._state.notes[key] for key in sorted(self._state.notes))

    def findings(self) -> tuple[Finding, ...]:
        """Return findings sorted by id."""
        return tuple(self._state.findings[key] for key in sorted(self._state.findings))

    def add_note(self, title: str, *, body: str = "", tags: Sequence[str] = ()) -> Note:
        """Create a note with a monotonic identifier."""
        note = Note(
            id=f"note-{self._state.next_note:04d}",
            title=title,
            body=body,
            tags=tuple(dict.fromkeys(tags)),
        )
        self._state.notes[note.id] = note
        self._state.next_note += 1
        return note

    def update_note(self, note: Note) -> Note:
        """Replace an existing note."""
        if note.id not in self._state.notes:
            raise KeyError(note.id)
        self._state.notes[note.id] = note
        return note

    def delete_note(self, note_id: str) -> bool:
        """Delete a note by id."""
        return self._state.notes.pop(note_id, None) is not None

    def add_finding(self, title: str, *, severity: str = "medium", note: str = "") -> Finding:
        """Create a finding with a monotonic identifier."""
        finding = Finding(
            id=f"finding-{self._state.next_finding:04d}",
            title=title,
            severity=severity,
            note=note,
        )
        self._state.findings[finding.id] = finding
        self._state.next_finding += 1
        return finding


Handler = Callable[
    [SimulatedContext, Invocation],
    tuple[dict[str, object], tuple[ValidationIssue, ...]],
]


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


SEVERITIES: tuple[str, ...] = ("low", "medium", "high", "critical")

DEFAULT_COMMANDS: tuple[CommandSpec, ...] = (
    CommandSpec(
        name="note.create",
        summary="Create a note in the simulated context",
        category="notes",
        aliases=("nc",),
        positionals=(PositionalSpec("title", "Note title"),),
        flags=(
            FlagSpec("tag", summary="Tag to attach", short="t", repeatable=True),
            FlagSpec("body", summary="Note body text", short="b"),
        ),
        examples=(
            ExampleSpec("note.create 'Recon plan' --tag recon", "Create a tagged note"),
            ExampleSpec('note.create "Scope" -b "In scope: api.example.test"', "Attach a body"),
        ),
    ),
    CommandSpec(
        name="note.list",
        summary="List notes, optionally filtered by tag",
        category="notes",
        aliases=("nl", "notes"),
        flags=(
            FlagSpec("tag", summary="Only notes carrying this tag", short="t"),
            FlagSpec(
                "limit",
                summary="Maximum notes to return",
                type=FlagType.INTEGER,
                default=20,
                short="n",
            ),
        ),
        examples=(ExampleSpec("note.list --tag recon"),),
    ),
    CommandSpec(
        name="note.show",
        summary="Show one note by id",
        category="notes",
        aliases=("ns",),
        positionals=(PositionalSpec("id", "Note id such as note-0001"),),
        examples=(ExampleSpec("note.show note-0001"),),
    ),
    CommandSpec(
        name="note.tag",
        summary="Attach tags to an existing note",
        category="notes",
        positionals=(PositionalSpec("id", "Note id"),),
        flags=(FlagSpec("tag", summary="Tag to add", short="t", required=True, repeatable=True),),
        examples=(ExampleSpec("note.tag note-0001 --tag web --tag triage"),),
    ),
    CommandSpec(
        name="note.delete",
        summary="Delete a note by id",
        category="notes",
        positionals=(PositionalSpec("id", "Note id"),),
        examples=(ExampleSpec("note.delete note-0002"),),
    ),
    CommandSpec(
        name="finding.create",
        summary="Record a finding in the simulated context",
        category="findings",
        aliases=("fc",),
        positionals=(PositionalSpec("title", "Finding title"),),
        flags=(
            FlagSpec(
                "severity",
                summary="Finding severity",
                type=FlagType.CHOICE,
                choices=SEVERITIES,
                default="medium",
                short="s",
            ),
            FlagSpec("note", summary="Related note id", short="n"),
        ),
        examples=(ExampleSpec("finding.create 'IDOR in export' --severity high"),),
    ),
    CommandSpec(
        name="finding.list",
        summary="List findings, optionally by severity",
        category="findings",
        aliases=("fl", "findings"),
        flags=(
            FlagSpec(
                "severity",
                summary="Only findings with this severity",
                type=FlagType.CHOICE,
                choices=SEVERITIES,
                short="s",
            ),
        ),
        examples=(ExampleSpec("finding.list --severity critical"),),
    ),
    CommandSpec(
        name="search",
        summary="Search notes and findings by text",
        category="search",
        aliases=("find",),
        positionals=(PositionalSpec("query", "Case-insensitive query"),),
        flags=(
            FlagSpec(
                "kind",
                summary="Restrict the search to one kind",
                type=FlagType.CHOICE,
                choices=("note", "finding"),
                short="k",
            ),
        ),
        examples=(ExampleSpec("search idor --kind finding"),),
    ),
    CommandSpec(
        name="export",
        summary="Render the simulated context in an output format",
        category="output",
        aliases=("fmt",),
        flags=(
            FlagSpec(
                "format",
                summary="Output format",
                type=FlagType.CHOICE,
                choices=("table", "json", "csv", "markdown", "plain"),
                default="table",
                short="f",
            ),
            FlagSpec(
                "kind",
                summary="What to export",
                type=FlagType.CHOICE,
                choices=("note", "finding"),
                default="note",
                short="k",
            ),
        ),
        examples=(
            ExampleSpec("export --format json"),
            ExampleSpec("export --kind finding --format markdown"),
        ),
    ),
    CommandSpec(
        name="macro.run",
        summary="Expand a macro and dispatch every step",
        category="automation",
        aliases=("run",),
        positionals=(PositionalSpec("name", "Macro name"),),
        flags=(FlagSpec("set", summary="Bind name=value", short="s", repeatable=True),),
        examples=(ExampleSpec("macro.run triage --set target=note-0001"),),
    ),
)


class Dispatcher:
    """Resolve invocations against a simulated context with dry-run support."""

    def __init__(
        self,
        registry: CommandRegistry,
        *,
        macros: Mapping[str, MacroDefinition] | None = None,
        context: SimulatedContext | None = None,
        prog: str = "redscribe",
    ) -> None:
        self.registry = registry
        self.macros = dict(macros or {})
        self.context = context if context is not None else SimulatedContext()
        self.prog = prog
        self._sequence = 0
        self._handlers: dict[str, Handler] = {
            "note.create": self._note_create,
            "note.list": self._note_list,
            "note.show": self._note_show,
            "note.tag": self._note_tag,
            "note.delete": self._note_delete,
            "finding.create": self._finding_create,
            "finding.list": self._finding_list,
            "search": self._search,
            "export": self._export,
        }

    @property
    def sequence(self) -> int:
        """Return the last issued dispatch sequence number."""
        return self._sequence

    def set_macros(self, macros: Mapping[str, MacroDefinition]) -> None:
        """Replace the macro table used by ``macro.run``."""
        self.macros = dict(macros)

    def dispatch(self, invocation: Invocation, *, dry_run: bool = True) -> DispatchResult:
        """Dispatch one invocation, simulating when ``dry_run`` is true."""
        self._sequence += 1
        sequence = self._sequence
        if invocation.command == "macro.run":
            return self._dispatch_macro(sequence, invocation, dry_run=dry_run)
        handler = self._handlers.get(invocation.command)
        if handler is None:
            return DispatchResult(
                sequence=sequence,
                command=invocation.command,
                status=DispatchStatus.ERROR,
                dry_run=dry_run,
                issues=(
                    issue(
                        DISPATCH_UNKNOWN_COMMAND,
                        f"No handler for command: {invocation.command}",
                        invocation.command,
                    ),
                ),
            )
        target = self.context.clone() if dry_run else self.context
        payload, issues = handler(target, invocation)
        return DispatchResult(
            sequence=sequence,
            command=invocation.command,
            status=DispatchStatus.ERROR if issues else DispatchStatus.OK,
            dry_run=dry_run,
            payload=payload,
            issues=issues,
        )

    def dispatch_line(self, text: str, *, dry_run: bool = True) -> DispatchResult:
        """Parse and dispatch a single command line."""
        self._sequence += 1
        sequence = self._sequence
        parsed = parse_argv(text, self.registry)
        if not parsed.ok or parsed.invocation is None:
            return DispatchResult(
                sequence=sequence,
                command="",
                status=DispatchStatus.ERROR,
                dry_run=dry_run,
                payload={"source": text},
                issues=parsed.issues,
            )
        self._sequence -= 1
        return self.dispatch(parsed.invocation, dry_run=dry_run)

    def dispatch_script(self, text: str, *, dry_run: bool = True) -> tuple[DispatchResult, ...]:
        """Parse and dispatch every command in a script."""
        results: list[DispatchResult] = []
        for parsed in parse_script(text, self.registry):
            if not parsed.ok or parsed.invocation is None:
                self._sequence += 1
                results.append(
                    DispatchResult(
                        sequence=self._sequence,
                        command="",
                        status=DispatchStatus.ERROR,
                        dry_run=dry_run,
                        issues=parsed.issues,
                    )
                )
                continue
            results.append(self.dispatch(parsed.invocation, dry_run=dry_run))
        return tuple(results)

    def _dispatch_macro(
        self,
        sequence: int,
        invocation: Invocation,
        *,
        dry_run: bool,
    ) -> DispatchResult:
        """Expand a macro and dispatch its steps recursively."""
        name = invocation.argument(0)
        macro = self.macros.get(name)
        if macro is None:
            return DispatchResult(
                sequence=sequence,
                command="macro.run",
                status=DispatchStatus.ERROR,
                dry_run=dry_run,
                issues=(
                    issue(
                        DISPATCH_NOT_FOUND,
                        f"Unknown macro: {name}",
                        "macro.run",
                    ),
                ),
            )
        bindings, binding_issues = binding_map(
            [str(value) for value in invocation.flag_values("set")]
        )
        expansion = expand_macro(
            macro,
            bindings,
            self.registry,
            macros=self.macros,
        )
        nested = tuple(self.dispatch(step, dry_run=dry_run) for step in expansion.invocations)
        issues = expansion.issues + tuple(entry for result in nested for entry in result.issues)
        status = (
            DispatchStatus.OK
            if not issues and all(result.ok for result in nested)
            else DispatchStatus.ERROR
        )
        return DispatchResult(
            sequence=sequence,
            command="macro.run",
            status=status,
            dry_run=dry_run,
            payload={
                "macro": name,
                "count": len(nested),
                "bindings": bindings,
                "binding_issues": [entry.as_dict() for entry in binding_issues],
                "results": [result.as_dict() for result in nested],
            },
            issues=issues,
        )

    def _note_create(
        self,
        context: SimulatedContext,
        invocation: Invocation,
    ) -> tuple[dict[str, object], tuple[ValidationIssue, ...]]:
        """Create a note."""
        title = invocation.argument(0)
        if not title:
            return {}, (issue("missing_positional", "note.create needs a title", "title"),)
        tags = [str(value) for value in invocation.flag_values("tag")]
        note = context.add_note(title, body=str(invocation.flag("body", "")), tags=tags)
        return note.as_dict(), ()

    def _note_list(
        self,
        context: SimulatedContext,
        invocation: Invocation,
    ) -> tuple[dict[str, object], tuple[ValidationIssue, ...]]:
        """List notes, optionally filtered by tag."""
        limit = invocation.flag("limit", 20)
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
            return {}, (issue(DISPATCH_INVALID_STATE, "limit must be a non-negative integer"),)
        tag = invocation.flag("tag")
        notes = [note for note in context.notes() if tag is None or str(tag) in note.tags][
            : min(int(limit), MAX_TABLE_ROWS)
        ]
        return {"items": [note.as_dict() for note in notes], "count": len(notes)}, ()

    def _note_show(
        self,
        context: SimulatedContext,
        invocation: Invocation,
    ) -> tuple[dict[str, object], tuple[ValidationIssue, ...]]:
        """Show one note."""
        note = context.note(invocation.argument(0))
        if note is None:
            return {}, (issue(DISPATCH_NOT_FOUND, f"No such note: {invocation.argument(0)}", "id"),)
        return note.as_dict(), ()

    def _note_tag(
        self,
        context: SimulatedContext,
        invocation: Invocation,
    ) -> tuple[dict[str, object], tuple[ValidationIssue, ...]]:
        """Attach tags to a note."""
        note = context.note(invocation.argument(0))
        if note is None:
            return {}, (issue(DISPATCH_NOT_FOUND, f"No such note: {invocation.argument(0)}", "id"),)
        tags = [str(value) for value in invocation.flag_values("tag")]
        if not tags:
            return {}, (issue(DISPATCH_INVALID_STATE, "At least one --tag is required", "tag"),)
        updated = context.update_note(replace(note, tags=tuple(dict.fromkeys((*note.tags, *tags)))))
        return updated.as_dict(), ()

    def _note_delete(
        self,
        context: SimulatedContext,
        invocation: Invocation,
    ) -> tuple[dict[str, object], tuple[ValidationIssue, ...]]:
        """Delete a note."""
        note_id = invocation.argument(0)
        if not context.delete_note(note_id):
            return {}, (issue(DISPATCH_NOT_FOUND, f"No such note: {note_id}", "id"),)
        return {"deleted": note_id}, ()

    def _finding_create(
        self,
        context: SimulatedContext,
        invocation: Invocation,
    ) -> tuple[dict[str, object], tuple[ValidationIssue, ...]]:
        """Record a finding."""
        title = invocation.argument(0)
        if not title:
            return {}, (issue("missing_positional", "finding.create needs a title", "title"),)
        note_id = str(invocation.flag("note", ""))
        if note_id and context.note(note_id) is None:
            return {}, (issue(DISPATCH_NOT_FOUND, f"No such note: {note_id}", "note"),)
        finding = context.add_finding(
            title,
            severity=str(invocation.flag("severity", "medium")),
            note=note_id,
        )
        return finding.as_dict(), ()

    def _finding_list(
        self,
        context: SimulatedContext,
        invocation: Invocation,
    ) -> tuple[dict[str, object], tuple[ValidationIssue, ...]]:
        """List findings."""
        severity = invocation.flag("severity")
        findings = [
            finding
            for finding in context.findings()
            if severity is None or finding.severity == severity
        ]
        return {
            "items": [finding.as_dict() for finding in findings],
            "count": len(findings),
        }, ()

    def _search(
        self,
        context: SimulatedContext,
        invocation: Invocation,
    ) -> tuple[dict[str, object], tuple[ValidationIssue, ...]]:
        """Search notes and findings by text."""
        query = invocation.argument(0).casefold()
        kind = invocation.flag("kind")
        matches: list[dict[str, object]] = []
        if kind in (None, "note"):
            for note in context.notes():
                haystack = " ".join((note.title, note.body, *note.tags)).casefold()
                if query in haystack:
                    matches.append({"kind": "note", **note.as_dict()})
        if kind in (None, "finding"):
            for finding in context.findings():
                if query in finding.title.casefold():
                    matches.append({"kind": "finding", **finding.as_dict()})
        return {"items": matches, "count": len(matches), "query": query}, ()

    def _export(
        self,
        context: SimulatedContext,
        invocation: Invocation,
    ) -> tuple[dict[str, object], tuple[ValidationIssue, ...]]:
        """Render the context as formatted text."""
        output_format = OutputFormat.parse(str(invocation.flag("format", "table")))
        kind = str(invocation.flag("kind", "note"))
        headers: tuple[str, ...]
        rows: list[tuple[str, ...]]
        if kind == "note":
            headers = ("id", "title", "tags")
            rows = [(note.id, note.title, ",".join(note.tags)) for note in context.notes()]
        elif kind == "finding":
            headers = ("id", "title", "severity", "note")
            rows = [
                (finding.id, finding.title, finding.severity, finding.note)
                for finding in context.findings()
            ]
        else:
            return {}, (issue(DISPATCH_INVALID_STATE, f"Unknown export kind: {kind}", "kind"),)
        text = format_output(headers, rows, output_format)
        return {
            "format": output_format.value,
            "kind": kind,
            "rows": len(rows),
            "text": text,
        }, ()


def context_from_snapshot(snapshot: Mapping[str, object]) -> SimulatedContext:
    """Rebuild a simulated context from a decoded snapshot mapping."""
    raw_notes = snapshot.get("notes", [])
    raw_findings = snapshot.get("findings", [])
    if not isinstance(raw_notes, Sequence) or isinstance(raw_notes, str):
        raise ValueError("Snapshot notes must be a list")
    if not isinstance(raw_findings, Sequence) or isinstance(raw_findings, str):
        raise ValueError("Snapshot findings must be a list")
    state = _ContextState()
    for entry in raw_notes:
        if not isinstance(entry, Mapping):
            raise ValueError("Snapshot note must be a mapping")
        note = Note(
            id=str(entry.get("id", "")),
            title=str(entry.get("title", "")),
            body=str(entry.get("body", "")),
            tags=tuple(str(tag) for tag in _as_sequence(entry.get("tags", []))),
        )
        state.notes[note.id] = note
    for entry in raw_findings:
        if not isinstance(entry, Mapping):
            raise ValueError("Snapshot finding must be a mapping")
        finding = Finding(
            id=str(entry.get("id", "")),
            title=str(entry.get("title", "")),
            severity=str(entry.get("severity", "medium")),
            note=str(entry.get("note", "")),
        )
        state.findings[finding.id] = finding
    next_note = snapshot.get("next_note", 1)
    next_finding = snapshot.get("next_finding", 1)
    state.next_note = next_note if isinstance(next_note, int) and next_note > 0 else 1
    state.next_finding = next_finding if isinstance(next_finding, int) and next_finding > 0 else 1
    return SimulatedContext(state)


def _as_sequence(raw: object) -> Sequence[object]:
    """Coerce a snapshot value to a sequence, rejecting strings."""
    if isinstance(raw, Sequence) and not isinstance(raw, str):
        return raw
    return ()


def context_checksum(context: SimulatedContext) -> str:
    """Return the canonical checksum of a context snapshot."""
    return canonical_json(context.snapshot().as_dict())


def seed_context() -> SimulatedContext:
    """Return a small deterministic context for demos and tests."""
    context = SimulatedContext()
    note = context.add_note("Kickoff", body="Scope confirmed", tags=("admin",))
    context.add_note("Recon plan", body="Enumerate subdomains", tags=("recon",))
    context.add_finding("Stale DNS record", severity="low", note=note.id)
    context.add_finding("Exposed admin panel", severity="high", note=note.id)
    return context
