"""Help rendering generated entirely from command specifications.

Help pages are structured values (:class:`HelpPage`) that can be rendered as
plain text for a terminal or serialized to JSON for the frontend reference
browser. Nothing here is hand-written per command: sections are derived from
the declarative specs.
"""

from __future__ import annotations

from collections.abc import Sequence

from redscribe.v6.automation_cli.types import (
    MAX_HELP_WIDTH,
    CommandSpec,
    FlagSpec,
    HelpPage,
    HelpSection,
    PositionalSpec,
)

INDENT = "  "


def wrap_text(text: str, width: int) -> tuple[str, ...]:
    """Wrap text on whitespace, breaking words longer than the width."""
    if width < 1:
        raise ValueError("width must be positive")
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        while len(word) > width:
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:width])
            word = word[width:]
        candidate = f"{current} {word}".strip()
        if len(candidate) <= width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return tuple(lines)


def flag_display(flag: FlagSpec) -> str:
    """Render the left-hand column for one flag."""
    forms: list[str] = []
    if flag.short:
        forms.append(f"-{flag.short}")
    forms.append(f"--{flag.name}")
    text = ", ".join(forms)
    if flag.takes_value:
        text = f"{text} {flag.display}"
    return text


def flag_detail(flag: FlagSpec) -> str:
    """Render the annotations shown after a flag summary."""
    notes: list[str] = []
    if flag.required:
        notes.append("required")
    if flag.default is not None:
        notes.append(f"default: {flag.default!r}")
    if flag.choices:
        notes.append(f"choices: {', '.join(flag.choices)}")
    if flag.repeatable:
        notes.append("repeatable")
    return f" ({'; '.join(notes)})" if notes else ""


def positional_display(positional: PositionalSpec) -> str:
    """Render the left-hand column for one positional argument."""
    if positional.variadic:
        return f"{positional.display}..."
    if positional.required:
        return positional.display
    return f"[{positional.display}]"


def _aligned_entries(
    entries: Sequence[tuple[str, str]],
    width: int,
) -> tuple[str, ...]:
    """Align a left column and wrap each right column to the remaining width."""
    if not entries:
        return ()
    left_width = min(max(len(left) for left, _ in entries), max(8, width // 2))
    lines: list[str] = []
    for left, right in entries:
        available = max(8, width - left_width - 2)
        wrapped = wrap_text(right, available) or ("",)
        lines.append(f"{left.ljust(left_width)}  {wrapped[0]}".rstrip())
        for continuation in wrapped[1:]:
            lines.append(f"{' ' * left_width}  {continuation}".rstrip())
    return tuple(lines)


def command_help_page(spec: CommandSpec, *, prog: str = "redscribe") -> HelpPage:
    """Build the structured help page for one command."""
    sections: list[HelpSection] = []
    arguments = tuple(
        (positional_display(positional), _positional_summary(positional))
        for positional in spec.positionals
    )
    if arguments:
        sections.append(HelpSection(title="Arguments:", lines=_aligned_entries(arguments, 80)))
    options = tuple(
        (flag_display(flag), f"{flag.summary}{flag_detail(flag)}".strip())
        for flag in spec.flags
        if not flag.hidden
    )
    if options:
        sections.append(HelpSection(title="Options:", lines=_aligned_entries(options, 80)))
    if spec.aliases:
        sections.append(
            HelpSection(
                title="Aliases:",
                lines=(", ".join(spec.aliases),),
            )
        )
    if spec.examples:
        example_lines: list[str] = []
        for example in spec.examples:
            example_lines.append(f"{prog} {example.argv}")
            if example.summary:
                example_lines.append(f"{INDENT}{example.summary}")
        sections.append(HelpSection(title="Examples:", lines=tuple(example_lines)))
    return HelpPage(
        title=f"{spec.name} - {spec.summary}",
        usage=spec.usage(prog),
        sections=tuple(sections),
    )


def _positional_summary(positional: PositionalSpec) -> str:
    """Render a positional summary with its constraints."""
    notes: list[str] = []
    if positional.summary:
        notes.append(positional.summary)
    if positional.choices:
        notes.append(f"choices: {', '.join(positional.choices)}")
    if positional.default:
        notes.append(f"default: {positional.default!r}")
    if positional.variadic:
        notes.append("repeatable")
    if not notes:
        return ""
    if len(notes) == 1:
        return notes[0]
    return f"{notes[0]} ({'; '.join(notes[1:])})"


def render_command_help(
    spec: CommandSpec,
    *,
    prog: str = "redscribe",
    width: int = 80,
) -> str:
    """Render one command's help as plain text."""
    if width < 20 or width > MAX_HELP_WIDTH:
        raise ValueError(f"width must be between 20 and {MAX_HELP_WIDTH}")
    page = command_help_page(spec, prog=prog)
    lines = [page.title, "", f"Usage: {page.usage}"]
    for section in page.sections:
        lines.extend(["", section.title])
        for line in section.lines:
            lines.extend(f"{INDENT}{chunk}" for chunk in (wrap_text(line, width - 2) or (line,)))
    return "\n".join(lines)


def overview_help_page(
    specs: Sequence[CommandSpec],
    *,
    prog: str = "redscribe",
) -> HelpPage:
    """Build the grouped overview page for a set of commands."""
    grouped: dict[str, list[CommandSpec]] = {}
    for spec in specs:
        if spec.hidden:
            continue
        grouped.setdefault(spec.category, []).append(spec)
    sections: list[HelpSection] = []
    for category in sorted(grouped):
        entries = sorted(grouped[category], key=lambda item: item.name)
        name_width = max(len(item.name) for item in entries)
        lines: list[str] = []
        for spec in entries:
            alias_note = f" (aliases: {', '.join(spec.aliases)})" if spec.aliases else ""
            lines.append(f"{spec.name.ljust(name_width)}  {spec.summary}{alias_note}")
        sections.append(HelpSection(title=f"{category.title()}:", lines=tuple(lines)))
    return HelpPage(
        title=f"{prog} - automation command reference",
        usage=f"{prog} <command> [arguments] [options]",
        sections=tuple(sections),
    )


def render_overview(
    specs: Sequence[CommandSpec],
    *,
    prog: str = "redscribe",
) -> str:
    """Render the grouped command overview as plain text."""
    page = overview_help_page(specs, prog=prog)
    lines = [page.title, "", f"Usage: {page.usage}"]
    for section in page.sections:
        lines.extend(["", section.title])
        lines.extend(f"{INDENT}{line}" for line in section.lines)
    lines.extend(["", f"Run '{prog} help <command>' for details on one command."])
    return "\n".join(lines)
