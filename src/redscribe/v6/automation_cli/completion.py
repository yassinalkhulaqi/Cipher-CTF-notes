"""Prefix completion for commands, flags, choices and positionals.

Completions are derived purely from the command registry and the tokens typed
so far. The functions are deterministic: candidates are filtered by prefix,
de-duplicated and ordered by kind then value, and the result is capped.
"""

from __future__ import annotations

from collections.abc import Sequence

from redscribe.v6.automation_cli.registry import CommandRegistry
from redscribe.v6.automation_cli.tokenize import TokenizeError, tokenize
from redscribe.v6.automation_cli.types import (
    MAX_COMPLETIONS,
    CommandSpec,
    Completion,
    CompletionKind,
    FlagSpec,
    Token,
    TokenKind,
)

_KIND_ORDER: dict[CompletionKind, int] = {
    CompletionKind.COMMAND: 0,
    CompletionKind.FLAG: 1,
    CompletionKind.CHOICE: 2,
    CompletionKind.POSITIONAL: 3,
}


def _capped(entries: Sequence[Completion], limit: int) -> tuple[Completion, ...]:
    """Sort, de-duplicate and cap completions."""
    ordered = sorted(entries, key=lambda item: (_KIND_ORDER[item.kind], item.value))
    seen: set[tuple[CompletionKind, str]] = set()
    unique: list[Completion] = []
    for entry in ordered:
        key = (entry.kind, entry.value)
        if key in seen:
            continue
        seen.add(key)
        unique.append(entry)
        if len(unique) >= limit:
            break
    return tuple(unique)


def command_completions(
    prefix: str,
    registry: CommandRegistry,
    *,
    limit: int = MAX_COMPLETIONS,
) -> tuple[Completion, ...]:
    """Suggest command names and aliases matching a prefix."""
    folded = prefix.casefold()
    entries: list[Completion] = []
    for spec in registry.visible():
        if spec.name.casefold().startswith(folded):
            detail = spec.summary
            if spec.aliases:
                detail = f"{spec.summary} (aliases: {', '.join(spec.aliases)})"
            entries.append(
                Completion(
                    kind=CompletionKind.COMMAND,
                    value=spec.name,
                    label=spec.name,
                    detail=detail,
                )
            )
        for alias in spec.aliases:
            if alias.casefold().startswith(folded):
                entries.append(
                    Completion(
                        kind=CompletionKind.COMMAND,
                        value=alias,
                        label=alias,
                        detail=f"alias of {spec.name}",
                    )
                )
    return _capped(entries, limit)


def flag_completions(
    spec: CommandSpec,
    prefix: str,
    *,
    limit: int = MAX_COMPLETIONS,
) -> tuple[Completion, ...]:
    """Suggest long (or short) flags matching a prefix."""
    entries: list[Completion] = []
    if prefix.startswith("--"):
        folded = prefix[2:].casefold()
        for flag in spec.flags:
            if flag.hidden:
                continue
            if flag.name.startswith(folded):
                entries.append(
                    Completion(
                        kind=CompletionKind.FLAG,
                        value=f"--{flag.name}",
                        detail=_flag_detail(flag),
                    )
                )
            if flag.type.value == "boolean" and f"no-{flag.name}".startswith(folded):
                entries.append(
                    Completion(
                        kind=CompletionKind.FLAG,
                        value=f"--no-{flag.name}",
                        detail=f"disable --{flag.name}",
                    )
                )
    elif prefix.startswith("-") and len(prefix) <= 2:
        folded = prefix[1:].casefold()
        for flag in spec.flags:
            if flag.hidden or not flag.short:
                continue
            if flag.short.casefold().startswith(folded):
                entries.append(
                    Completion(
                        kind=CompletionKind.FLAG,
                        value=f"-{flag.short}",
                        detail=_flag_detail(flag),
                    )
                )
    return _capped(entries, limit)


def _flag_detail(flag: FlagSpec) -> str:
    """Render a flag detail line for completion menus."""
    notes = [flag.summary] if flag.summary else []
    if flag.takes_value:
        notes.append(flag.display)
    if flag.choices:
        notes.append(f"one of {', '.join(flag.choices)}")
    return " ".join(notes)


def choice_completions(
    flag: FlagSpec,
    prefix: str,
    *,
    limit: int = MAX_COMPLETIONS,
) -> tuple[Completion, ...]:
    """Suggest declared choices for a flag value."""
    entries = [
        Completion(
            kind=CompletionKind.CHOICE,
            value=choice,
            detail=f"--{flag.name}",
        )
        for choice in flag.choices
        if choice.startswith(prefix)
    ]
    return _capped(entries, limit)


def _walk_context(
    spec: CommandSpec,
    context: Sequence[Token],
) -> tuple[FlagSpec | None, int]:
    """Return the pending value-taking flag and the positional index."""
    pending: FlagSpec | None = None
    positional_index = 0
    double_dash = False
    for token in context:
        if pending is not None:
            pending = None
            continue
        if double_dash:
            positional_index += 1
            continue
        value = token.value
        if value == "--":
            double_dash = True
            continue
        if value.startswith("--"):
            name, has_inline, _ = value[2:].partition("=")
            flag = spec.flag(name)
            if flag is not None and flag.takes_value and not has_inline:
                pending = flag
            continue
        if value.startswith("-") and len(value) > 1 and not token.quoted:
            short = value[1]
            flag = spec.flag_by_short(short)
            if flag is not None and flag.takes_value and len(value) == 2:
                pending = flag
            continue
        positional_index += 1
    return pending, positional_index


def complete_tokens(
    tokens: Sequence[Token],
    registry: CommandRegistry,
    *,
    trailing: bool = False,
    limit: int = MAX_COMPLETIONS,
) -> tuple[Completion, ...]:
    """Suggest completions for a token stream.

    ``trailing`` indicates the cursor sits after whitespace, so the last token
    is complete and a new one is starting.
    """
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")
    words = tuple(token for token in tokens if token.kind is TokenKind.WORD)
    if not words:
        return command_completions("", registry, limit=limit)
    head = words[0].value
    spec = registry.resolve(head)
    if len(words) == 1 and not trailing:
        return command_completions(head, registry, limit=limit)
    if spec is None:
        prefix = "" if trailing else words[-1].value
        return command_completions(prefix, registry, limit=limit)
    arguments = words[1:]
    current = "" if trailing else arguments[-1].value
    context = arguments if trailing else arguments[:-1]
    pending, positional_index = _walk_context(spec, context)
    if pending is not None:
        return choice_completions(pending, current, limit=limit)
    if current.startswith("--"):
        name, has_inline, inline = current[2:].partition("=")
        if has_inline:
            flag = spec.flag(name)
            if flag is None:
                return ()
            return choice_completions(flag, inline, limit=limit)
        return flag_completions(spec, current, limit=limit)
    if current.startswith("-") and current != "-":
        return flag_completions(spec, current, limit=limit)
    entries: list[Completion] = []
    if trailing or not current:
        entries.extend(flag_completions(spec, "--", limit=limit))
        entries.extend(flag_completions(spec, "-", limit=limit))
    if positional_index < len(spec.positionals):
        positional = spec.positionals[positional_index]
        for choice in positional.choices:
            if choice.startswith(current):
                entries.append(
                    Completion(
                        kind=CompletionKind.POSITIONAL,
                        value=choice,
                        detail=positional.name,
                    )
                )
    return _capped(entries, limit)


def complete_line(
    text: str,
    registry: CommandRegistry,
    *,
    limit: int = MAX_COMPLETIONS,
) -> tuple[Completion, ...]:
    """Suggest completions for a raw command line."""
    if not isinstance(text, str):
        raise ValueError("Command line must be a string")
    trailing = not text or text[-1].isspace()
    try:
        tokens = tokenize(text)
    except TokenizeError as error:
        try:
            head = tokenize(text[: error.position])
        except TokenizeError:
            head = ()
        partial = text[error.position :].lstrip("'\"")
        tokens = (
            *head,
            Token(TokenKind.WORD, partial, partial, error.position, quoted=True),
        )
        trailing = False
    return complete_tokens(tokens, registry, trailing=trailing, limit=limit)


def apply_completion(text: str, completion: Completion) -> str:
    """Return the line with the current word replaced by a completion."""
    if not isinstance(text, str):
        raise ValueError("Command line must be a string")
    start = len(text)
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    prefix = text[:start]
    suffix = " " if completion.kind is not CompletionKind.CHOICE else ""
    if completion.value.startswith("--") and "=" not in completion.value:
        suffix = " "
    return prefix + completion.value + suffix
