"""Locale catalogs, plural rules, message formatting and fallback chains.

Messages are plain strings with ``{name}`` placeholders. Literal braces are
escaped by doubling them (``{{`` and ``}}``), so a template never loses
information when it is rendered twice. Plural selection uses the CLDR rules
implemented for the locales RedScribe ships: English (``one``/``other``),
Arabic (``zero``/``one``/``two``/``few``/``many``/``other``) and French
(``one``/``many``/``other``). Unknown locales fall back to a one/other rule.

Resolution walks a fallback chain (``ar-EG`` -> ``ar`` -> ``en``) and tries the
plural form key first (``audit.issues.few``), then ``audit.issues.other``, then
the bare key (``audit.issues``). Every failure is reported as a structured
:class:`MessageIssue` instead of an exception escaping into the UI.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from redscribe.v6.a11y.types import (
    DEFAULT_LOCALE,
    MAX_MESSAGE_LENGTH,
    PSEUDO_LOCALE,
    LocaleCatalog,
    MessageIssue,
    PluralCategory,
    TranslationResult,
    normalize_locale,
)

_PLACEHOLDER_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PLURAL_SUFFIXES: frozenset[str] = frozenset(category.value for category in PluralCategory)

PSEUDO_PREFIX = "⟦"
PSEUDO_SUFFIX = "⟧"
PSEUDO_PADDING = "·"
PSEUDO_ACCENTS: Mapping[str, str] = {
    "a": "á",
    "b": "ƀ",
    "c": "ç",
    "d": "ð",
    "e": "é",
    "f": "ƒ",
    "g": "ĝ",
    "h": "ĥ",
    "i": "í",
    "j": "ĵ",
    "k": "ķ",
    "l": "ļ",
    "m": "ɱ",
    "n": "ñ",
    "o": "ó",
    "p": "þ",
    "q": "œ",
    "r": "ŕ",
    "s": "š",
    "t": "ţ",
    "u": "ú",
    "v": "ṽ",
    "w": "ŵ",
    "x": "ẋ",
    "y": "ý",
    "z": "ž",
}


class MessageError(ValueError):
    """A structured message formatting failure."""

    def __init__(self, code: str, message: str, key: str = "", locale: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.key = key
        self.locale = locale

    def as_issue(self) -> MessageIssue:
        """Convert the failure into a serializable issue."""
        return MessageIssue(code=self.code, message=str(self), key=self.key, locale=self.locale)


def plural_category(locale: str, count: int) -> PluralCategory:
    """Return the CLDR plural category for a count in a locale."""
    if not isinstance(count, int) or isinstance(count, bool):
        raise ValueError("Plural count must be an integer")
    language = normalize_locale(locale).split("-")[0]
    absolute = abs(count)
    if language == "ar":
        if absolute == 0:
            return PluralCategory.ZERO
        if absolute == 1:
            return PluralCategory.ONE
        if absolute == 2:
            return PluralCategory.TWO
        remainder = absolute % 100
        if 3 <= remainder <= 10:
            return PluralCategory.FEW
        if 11 <= remainder <= 99:
            return PluralCategory.MANY
        return PluralCategory.OTHER
    if language == "en":
        return PluralCategory.ONE if absolute == 1 else PluralCategory.OTHER
    if language == "fr":
        if absolute in (0, 1):
            return PluralCategory.ONE
        if absolute % 1_000_000 == 0:
            return PluralCategory.MANY
        return PluralCategory.OTHER
    return PluralCategory.ONE if absolute == 1 else PluralCategory.OTHER


def plural_key(key: str, category: PluralCategory | str) -> str:
    """Return the plural variant key for a base message key."""
    return f"{key}.{PluralCategory.parse(category).value}"


def plural_candidates(key: str, locale: str, count: int) -> tuple[str, ...]:
    """Return the variant keys to try for a counted message, most specific first."""
    category = plural_category(locale, count)
    candidates = [plural_key(key, category)]
    other = plural_key(key, PluralCategory.OTHER)
    if other not in candidates:
        candidates.append(other)
    candidates.append(key)
    return tuple(candidates)


def placeholders(template: str) -> tuple[str, ...]:
    """Return placeholder names in first-appearance order."""
    names: list[str] = []
    for token in _scan(template):
        if token.kind == "placeholder" and token.name not in names:
            names.append(token.name)
    return tuple(names)


def format_message(template: str, params: Mapping[str, object] | None = None) -> str:
    """Render a message template, raising :class:`MessageError` on failure."""
    if not isinstance(template, str):
        raise MessageError("invalid_template", "Message template must be a string")
    if len(template) > MAX_MESSAGE_LENGTH:
        raise MessageError("template_too_long", "Message template is too long")
    values: Mapping[str, object] = {} if params is None else params
    rendered: list[str] = []
    for token in _scan(template):
        if token.kind in {"literal", "escape"}:
            rendered.append(token.text)
        else:
            if token.name not in values:
                raise MessageError(
                    "unknown_parameter",
                    f"Missing value for placeholder: {token.name}",
                )
            rendered.append(render_parameter(values[token.name]))
    return "".join(rendered)


def render_parameter(value: object) -> str:
    """Render one interpolation value deterministically."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise MessageError("invalid_parameter", "Numeric parameters must be finite")
        return f"{value:g}"
    if value is None:
        return ""
    return str(value)


def format_message_safe(
    template: str,
    params: Mapping[str, object] | None = None,
) -> tuple[str, tuple[MessageIssue, ...]]:
    """Render a message, returning the raw template plus issues on failure."""
    try:
        return format_message(template, params), ()
    except MessageError as error:
        return template, (error.as_issue(),)


class _Token:
    """One scanned template part."""

    __slots__ = ("kind", "name", "text")

    def __init__(self, kind: str, text: str, name: str = "") -> None:
        self.kind = kind
        self.text = text
        self.name = name


def _scan(template: str) -> tuple[_Token, ...]:
    """Split a template into literals, escapes and placeholders."""
    if not isinstance(template, str):
        raise MessageError("invalid_template", "Message template must be a string")
    tokens: list[_Token] = []
    literal: list[str] = []
    index = 0
    while index < len(template):
        char = template[index]
        if char == "{":
            if template.startswith("{{", index):
                if literal:
                    tokens.append(_Token("literal", "".join(literal)))
                    literal = []
                tokens.append(_Token("escape", "{"))
                index += 2
                continue
            end = template.find("}", index + 1)
            if end == -1:
                raise MessageError("unclosed_brace", "Unclosed placeholder brace")
            name = template[index + 1 : end]
            if not _PLACEHOLDER_NAME.match(name):
                raise MessageError("invalid_placeholder", f"Invalid placeholder: {{{name}}}")
            if literal:
                tokens.append(_Token("literal", "".join(literal)))
                literal = []
            tokens.append(_Token("placeholder", f"{{{name}}}", name))
            index = end + 1
            continue
        if char == "}":
            if template.startswith("}}", index):
                if literal:
                    tokens.append(_Token("literal", "".join(literal)))
                    literal = []
                tokens.append(_Token("escape", "}"))
                index += 2
                continue
            raise MessageError("unmatched_brace", "Unmatched closing brace")
        literal.append(char)
        index += 1
    if literal:
        tokens.append(_Token("literal", "".join(literal)))
    return tuple(tokens)


def locale_chain(locale: str) -> tuple[str, ...]:
    """Return the fallback candidates for a locale, ending with English."""
    normalized = normalize_locale(locale)
    candidates = [normalized]
    parts = normalized.split("-")
    while len(parts) > 1:
        parts = parts[:-1]
        candidates.append("-".join(parts))
    candidates.append(DEFAULT_LOCALE)
    return tuple(dict.fromkeys(candidates))


def fallback_chain(locale: str, available: Iterable[str] | None = None) -> tuple[str, ...]:
    """Return the fallback chain restricted to available locales."""
    chain = locale_chain(locale)
    if available is None:
        return chain
    normalized = {normalize_locale(entry) for entry in available}
    return tuple(candidate for candidate in chain if candidate in normalized)


def catalog_index(catalogs: Iterable[LocaleCatalog]) -> dict[str, LocaleCatalog]:
    """Group catalogs by locale, merging duplicates in order."""
    index: dict[str, LocaleCatalog] = {}
    for catalog in catalogs:
        if not isinstance(catalog, LocaleCatalog):
            raise ValueError("Catalogs must be LocaleCatalog values")
        existing = index.get(catalog.locale)
        index[catalog.locale] = catalog if existing is None else existing.merged(catalog)
    return dict(sorted(index.items()))


def merge_catalogs(catalogs: Iterable[LocaleCatalog]) -> tuple[LocaleCatalog, ...]:
    """Merge catalogs into a locale-sorted tuple."""
    return tuple(catalog_index(catalogs).values())


def resolve_message(
    catalogs: Mapping[str, LocaleCatalog],
    key: str,
    *,
    locale: str = DEFAULT_LOCALE,
    params: Mapping[str, object] | None = None,
    count: int | None = None,
) -> TranslationResult:
    """Resolve and format a message through the fallback chain."""
    if not isinstance(key, str) or not key.strip():
        raise ValueError("Message key cannot be blank")
    requested = normalize_locale(locale)
    if count is not None and not isinstance(count, int):
        raise ValueError("Plural count must be an integer")
    chain = fallback_chain(requested, catalogs.keys())
    candidates = plural_candidates(key, requested, count) if count is not None else (key,)
    values: dict[str, object] = {} if params is None else dict(params)
    if count is not None and "count" not in values:
        values["count"] = count
    issues: list[MessageIssue] = []
    for candidate_locale in chain:
        catalog = catalogs[candidate_locale]
        for candidate_key in candidates:
            template = catalog.get(candidate_key)
            if template is None:
                continue
            try:
                text = format_message(template, values)
            except MessageError as error:
                issues.append(
                    MessageIssue(
                        code=error.code,
                        message=str(error),
                        key=candidate_key,
                        locale=candidate_locale,
                    )
                )
                continue
            return TranslationResult(
                key=key,
                text=text,
                locale=candidate_locale,
                key_used=candidate_key,
                found=True,
                issues=tuple(issues),
            )
    return TranslationResult(
        key=key,
        text=key,
        locale=requested,
        key_used="",
        found=False,
        issues=tuple(issues),
    )


def resolve_text(
    catalogs: Mapping[str, LocaleCatalog],
    key: str,
    *,
    locale: str = DEFAULT_LOCALE,
    params: Mapping[str, object] | None = None,
    count: int | None = None,
) -> str:
    """Resolve a message and return only its text."""
    return resolve_message(
        catalogs,
        key,
        locale=locale,
        params=params,
        count=count,
    ).text


def base_key(key: str) -> tuple[str, str]:
    """Split a plural variant key into ``(base, category)``."""
    head, _, tail = key.rpartition(".")
    if head and tail in _PLURAL_SUFFIXES:
        return head, tail
    return key, ""


def missing_keys(catalog: LocaleCatalog, reference: Iterable[str]) -> tuple[str, ...]:
    """Return reference keys absent from a catalog, in sorted order."""
    wanted = {str(key) for key in reference}
    return tuple(sorted(wanted - set(catalog.messages)))


def catalog_issues(catalog: LocaleCatalog) -> tuple[MessageIssue, ...]:
    """Validate messages: placeholders, plural coverage and blank values."""
    issues: list[MessageIssue] = []
    variants: dict[str, set[str]] = {}
    has_other: dict[str, bool] = {}
    for key in catalog.messages:
        message = catalog.messages[key]
        if not message.strip():
            issues.append(
                MessageIssue(
                    code="blank_message",
                    message=f"Message is blank: {key}",
                    key=key,
                    locale=catalog.locale,
                )
            )
        try:
            names = set(placeholders(message))
        except MessageError as error:
            issues.append(
                MessageIssue(
                    code=error.code,
                    message=str(error),
                    key=key,
                    locale=catalog.locale,
                )
            )
            continue
        root, category = base_key(key)
        if category:
            variants.setdefault(root, set()).update(names)
            if category == "other":
                has_other[root] = True
        else:
            variants.setdefault(root, set()).update(names)
    for root in sorted(variants):
        names = variants[root]
        if len(names) > 1:
            issues.append(
                MessageIssue(
                    code="placeholder_mismatch",
                    message=(
                        f"Plural variants of {root} use different placeholders: "
                        f"{', '.join(sorted(names))}"
                    ),
                    key=root,
                    locale=catalog.locale,
                )
            )
        has_variants = root in has_other or any(
            f"{root}.{suffix}" in catalog.messages for suffix in _PLURAL_SUFFIXES
        )
        if has_variants and not has_other.get(root, False):
            issues.append(
                MessageIssue(
                    code="missing_plural_other",
                    message=f"Plural variants of {root} need an 'other' form",
                    key=root,
                    locale=catalog.locale,
                )
            )
    return tuple(sorted(issues, key=lambda issue: (issue.key, issue.code)))


def pseudo_localize(text: str) -> str:
    """Accent and expand a message while preserving placeholders."""
    if not isinstance(text, str):
        raise ValueError("Pseudo-localization input must be a string")
    output: list[str] = []
    visible = 0
    for token in _scan(text):
        if token.kind == "placeholder":
            output.append(token.text)
            continue
        if token.kind == "escape":
            output.append(token.text)
            continue
        for char in token.text:
            lowered = char.lower()
            accented = PSEUDO_ACCENTS.get(lowered)
            if accented is None:
                output.append(char)
            else:
                output.append(accented.upper() if char.isupper() else accented)
            if not char.isspace():
                visible += 1
    padding = max(2, (visible + 2) // 3)
    return f"{PSEUDO_PREFIX}{''.join(output)}{PSEUDO_PADDING * padding}{PSEUDO_SUFFIX}"


def pseudo_catalog(catalog: LocaleCatalog) -> LocaleCatalog:
    """Build the expansion-testing pseudo catalog for a source catalog."""
    return LocaleCatalog(
        locale=PSEUDO_LOCALE,
        messages={key: pseudo_localize(value) for key, value in catalog.messages.items()},
        fallbacks=(catalog.locale,),
        label="Pseudo (English)",
    )


def direction_label(locale: str) -> str:
    """Return the lowercase direction tag of a locale."""
    from redscribe.v6.a11y.types import direction_for_locale

    return direction_for_locale(locale).value


def message_keys(catalog: LocaleCatalog) -> tuple[str, ...]:
    """Return the sorted message keys of a catalog."""
    return catalog.keys()
