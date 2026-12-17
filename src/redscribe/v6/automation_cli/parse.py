"""Parser that maps tokens to a validated invocation.

The parser is intentionally close to a POSIX shell: ``--flag value``,
``--flag=value``, clustered boolean shorts (``-qv``), ``--`` to end option
parsing and ``--no-flag`` to negate a boolean. It never expands anything and
reports every problem as a structured :class:`ValidationIssue` instead of
raising, so a single pass can surface multiple mistakes.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from redscribe.v6.automation_cli.registry import CommandRegistry
from redscribe.v6.automation_cli.tokenize import (
    render_argv,
    split_commands,
    tokenize,
    tokenize_safe,
)
from redscribe.v6.automation_cli.types import (
    MAX_ARGV,
    PARSE_DUPLICATE_FLAG,
    PARSE_EMPTY,
    PARSE_INVALID_CHOICE,
    PARSE_INVALID_FLAG_VALUE,
    PARSE_MISSING_FLAG_VALUE,
    PARSE_MISSING_POSITIONAL,
    PARSE_MISSING_REQUIRED_FLAG,
    PARSE_UNEXPECTED_POSITIONAL,
    PARSE_UNKNOWN_COMMAND,
    PARSE_UNKNOWN_FLAG,
    TOKEN_TOO_LONG,
    CommandSpec,
    FlagSpec,
    FlagType,
    FlagValue,
    Invocation,
    ParseResult,
    Token,
    TokenKind,
    ValidationIssue,
    coerce_flag_value,
)

Assign = Callable[[FlagSpec, object], None]


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def _flag_label(spec: CommandSpec, flag: FlagSpec) -> str:
    """Return a stable dotted path for a flag issue."""
    return f"{spec.name}.flags.{flag.name}"


def _coerce(
    spec: CommandSpec,
    flag: FlagSpec,
    raw: str,
    issues: list[ValidationIssue],
) -> object | None:
    """Coerce a raw flag value, recording a structured issue on failure."""
    try:
        return coerce_flag_value(flag, raw)
    except ValueError as error:
        code = PARSE_INVALID_CHOICE if flag.type is FlagType.CHOICE else PARSE_INVALID_FLAG_VALUE
        issues.append(issue(code, str(error), _flag_label(spec, flag)))
        return None


def parse_tokens(
    tokens: Sequence[Token],
    registry: CommandRegistry,
    *,
    source: str = "",
) -> ParseResult:
    """Parse one command from a token sequence."""
    words: list[Token] = []
    for token in tokens:
        if token.kind is TokenKind.SEPARATOR:
            break
        words.append(token)
    visible = tuple(words)
    if not visible:
        return ParseResult(
            tokens=visible,
            issues=(issue(PARSE_EMPTY, "Expected a command name"),),
        )
    head = visible[0]
    spec = registry.resolve(head.value)
    if spec is None:
        return ParseResult(
            tokens=visible,
            issues=(
                issue(
                    PARSE_UNKNOWN_COMMAND,
                    f"Unknown command: {head.value}",
                    "command",
                ),
            ),
        )
    issues: list[ValidationIssue] = []
    values: dict[str, list[object]] = {}
    order: list[str] = []
    positional_values: list[str] = []
    double_dash = False
    index = 1

    def assign(flag: FlagSpec, value: object) -> None:
        """Record one flag value, flagging illegal repeats."""
        if flag.name in values and not flag.repeatable:
            issues.append(
                issue(
                    PARSE_DUPLICATE_FLAG,
                    f"Flag --{flag.name} was provided more than once",
                    _flag_label(spec, flag),
                )
            )
            values[flag.name] = [value]
            return
        if flag.name not in values:
            order.append(flag.name)
        values.setdefault(flag.name, []).append(value)

    while index < len(visible):
        token = visible[index]
        if not double_dash and token.value == "--":
            double_dash = True
            index += 1
            continue
        if not double_dash and token.looks_like_flag:
            if token.value.startswith("--"):
                index = _parse_long(spec, visible, index, assign, issues)
            else:
                index = _parse_short(spec, visible, index, assign, issues)
            continue
        positional_values.append(token.value)
        index += 1

    for flag in spec.flags:
        if flag.name not in values and flag.default is not None:
            values[flag.name] = [flag.default]
            order.append(flag.name)
        if flag.required and flag.name not in values:
            issues.append(
                issue(
                    PARSE_MISSING_REQUIRED_FLAG,
                    f"Missing required flag --{flag.name}",
                    _flag_label(spec, flag),
                )
            )

    bound = _bind_positionals(spec, positional_values, issues)
    flags = tuple(
        FlagValue(name=name, value=value) for name in order for value in values.get(name, [])
    )
    invocation = Invocation(
        command=spec.name,
        positionals=bound,
        flags=flags,
        source=source or render_argv([token.value for token in visible]),
    )
    return ParseResult(
        tokens=visible,
        invocation=None if issues else invocation,
        issues=tuple(issues),
    )


def _parse_long(
    spec: CommandSpec,
    tokens: Sequence[Token],
    index: int,
    assign: Assign,
    issues: list[ValidationIssue],
) -> int:
    """Parse one long flag and return the next token index."""
    token = tokens[index]
    body = token.value[2:]
    name, has_inline, inline = body.partition("=")
    negated = False
    flag = spec.flag(name)
    if flag is None and name.startswith("no-"):
        candidate = spec.flag(name[3:])
        if candidate is not None and candidate.type is FlagType.BOOLEAN:
            flag = candidate
            negated = True
    if flag is None:
        issues.append(issue(PARSE_UNKNOWN_FLAG, f"Unknown flag: --{name}", f"{spec.name}.flags"))
        return index + 1
    callback: Assign = assign
    if negated:
        if has_inline:
            issues.append(
                issue(
                    PARSE_INVALID_FLAG_VALUE,
                    f"--no-{flag.name} does not accept a value",
                    _flag_label(spec, flag),
                )
            )
        else:
            callback(flag, False)
        return index + 1
    if flag.type is FlagType.BOOLEAN:
        if has_inline:
            value = _coerce(spec, flag, inline, issues)
            if value is not None:
                callback(flag, value)
        else:
            callback(flag, True)
        return index + 1
    if has_inline:
        value = _coerce(spec, flag, inline, issues)
        if value is not None:
            callback(flag, value)
        return index + 1
    if index + 1 >= len(tokens) or tokens[index + 1].looks_like_flag:
        issues.append(
            issue(
                PARSE_MISSING_FLAG_VALUE,
                f"Flag --{flag.name} expects a value",
                _flag_label(spec, flag),
            )
        )
        return index + 1
    value = _coerce(spec, flag, tokens[index + 1].value, issues)
    if value is not None:
        callback(flag, value)
    return index + 2


def _parse_short(
    spec: CommandSpec,
    tokens: Sequence[Token],
    index: int,
    assign: Assign,
    issues: list[ValidationIssue],
) -> int:
    """Parse a short flag cluster and return the next token index."""
    token = tokens[index]
    body = token.value[1:]
    cursor = 0
    next_index = index + 1
    while cursor < len(body):
        short = body[cursor]
        flag = spec.flag_by_short(short)
        if flag is None:
            issues.append(
                issue(PARSE_UNKNOWN_FLAG, f"Unknown flag: -{short}", f"{spec.name}.flags")
            )
            cursor += 1
            continue
        remainder = body[cursor + 1 :]
        if flag.type is FlagType.BOOLEAN:
            if remainder.startswith("="):
                value = _coerce(spec, flag, remainder[1:], issues)
                if value is not None:
                    assign(flag, value)
                return next_index
            assign(flag, True)
            cursor += 1
            continue
        inline = remainder[1:] if remainder.startswith("=") else remainder
        if inline:
            value = _coerce(spec, flag, inline, issues)
            if value is not None:
                assign(flag, value)
            return next_index
        if next_index >= len(tokens) or tokens[next_index].looks_like_flag:
            issues.append(
                issue(
                    PARSE_MISSING_FLAG_VALUE,
                    f"Flag -{short} expects a value",
                    _flag_label(spec, flag),
                )
            )
            return next_index
        value = _coerce(spec, flag, tokens[next_index].value, issues)
        if value is not None:
            assign(flag, value)
        return next_index + 1
    return next_index


def _bind_positionals(
    spec: CommandSpec,
    values: Sequence[str],
    issues: list[ValidationIssue],
) -> tuple[str, ...]:
    """Bind positional values to their specifications."""
    bound: list[str] = []
    cursor = 0
    for positional in spec.positionals:
        path = f"{spec.name}.arguments.{positional.name}"
        if positional.variadic:
            rest = values[cursor:]
            for value in rest:
                if positional.choices and value not in positional.choices:
                    issues.append(
                        issue(
                            PARSE_INVALID_CHOICE,
                            f"{positional.name} must be one of: {', '.join(positional.choices)}",
                            path,
                        )
                    )
            bound.extend(rest)
            cursor = len(values)
            continue
        if cursor < len(values):
            value = values[cursor]
            if positional.choices and value not in positional.choices:
                issues.append(
                    issue(
                        PARSE_INVALID_CHOICE,
                        f"{positional.name} must be one of: {', '.join(positional.choices)}",
                        path,
                    )
                )
            bound.append(value)
            cursor += 1
            continue
        if positional.required:
            issues.append(
                issue(
                    PARSE_MISSING_POSITIONAL,
                    f"Missing required argument: {positional.name}",
                    path,
                )
            )
        elif positional.default:
            bound.append(positional.default)
    for extra in values[cursor:]:
        issues.append(
            issue(
                PARSE_UNEXPECTED_POSITIONAL,
                f"Unexpected argument: {extra}",
                f"{spec.name}.arguments",
            )
        )
    return tuple(bound)


def parse_argv(
    text: str,
    registry: CommandRegistry,
    *,
    max_tokens: int = 512,
) -> ParseResult:
    """Tokenize and parse one command line."""
    if not isinstance(text, str):
        raise ValueError("Command line must be a string")
    if len(text) > MAX_ARGV:
        return ParseResult(
            issues=(issue(TOKEN_TOO_LONG, f"Command line exceeds {MAX_ARGV} characters"),)
        )
    tokens, error = tokenize_safe(text, max_tokens=max_tokens)
    if error is not None:
        return ParseResult(issues=(error,))
    return parse_tokens(tokens, registry, source=text.strip())


def parse_script(
    text: str,
    registry: CommandRegistry,
    *,
    max_tokens: int = 512,
) -> tuple[ParseResult, ...]:
    """Parse every command in a multi-line script."""
    if not isinstance(text, str):
        raise ValueError("Script must be a string")
    try:
        tokens = tokenize(text, max_tokens=max_tokens)
    except ValueError as error:
        code = getattr(error, "code", "invalid_script")
        message = getattr(error, "message", str(error))
        return (ParseResult(issues=(issue(str(code), str(message)),)),)
    return tuple(parse_tokens(group, registry) for group in split_commands(tokens))


def build_invocation(
    spec: CommandSpec,
    positionals: Sequence[str] = (),
    flags: Mapping[str, object] | None = None,
) -> Invocation:
    """Build a validated invocation directly from typed values."""
    entries: list[FlagValue] = []
    for name, raw in (flags or {}).items():
        flag = spec.flag(name)
        if flag is None:
            raise ValueError(f"Unknown flag: {name}")
        items = raw if isinstance(raw, (list, tuple)) else [raw]
        if len(items) > 1 and not flag.repeatable:
            raise ValueError(f"Flag --{name} is not repeatable")
        for item in items:
            entries.append(FlagValue(name=name, value=coerce_flag_value(flag, item)))
    for flag in spec.flags:
        if flag.default is not None and flag.name not in {entry.name for entry in entries}:
            entries.append(FlagValue(name=flag.name, value=flag.default))
    values = [str(value) for value in positionals]
    required = sum(1 for positional in spec.positionals if positional.required)
    if len(values) < required:
        raise ValueError(f"{spec.name} expects at least {required} positional arguments")
    if len(values) > len(spec.positionals) and spec.variadic is None:
        raise ValueError(f"{spec.name} accepts at most {len(spec.positionals)} arguments")
    return Invocation(command=spec.name, positionals=tuple(values), flags=tuple(entries))
