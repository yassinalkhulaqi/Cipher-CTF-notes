"""Validated command-spec registry with deterministic fuzzy search."""

from __future__ import annotations

from dataclasses import dataclass

from redscribe.v6.automation_cli.types import (
    CODE_DUPLICATE,
    CODE_INVALID_NAME,
    CommandSpec,
    ValidationIssue,
)

MAX_SEARCH_RESULTS = 20


class RegistryError(ValueError):
    """Raised when a command cannot be registered."""


@dataclass(frozen=True, slots=True)
class CommandMatch:
    """One search hit with its deterministic score."""

    spec: CommandSpec
    score: int
    matched: str

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"name": self.spec.name, "score": self.score, "matched": self.matched}


def score_command(spec: CommandSpec, query: str) -> CommandMatch | None:
    """Score one command against a query, returning the best match or ``None``."""
    normalized = query.strip().casefold()
    if not normalized:
        return CommandMatch(spec=spec, score=1, matched=spec.name)
    best: CommandMatch | None = None
    for name in spec.all_names():
        lowered = name.casefold()
        if lowered == normalized:
            score = 100
        elif lowered.startswith(normalized):
            score = 80
        elif normalized in lowered:
            score = 60
        elif _subsequence(normalized, lowered):
            score = 30
        else:
            continue
        if name != spec.name:
            score -= 5
        candidate = CommandMatch(spec=spec, score=score, matched=name)
        if best is None or candidate.score > best.score:
            best = candidate
    if best is None:
        summary = spec.summary.casefold()
        if normalized in summary:
            best = CommandMatch(spec=spec, score=20, matched=spec.name)
    return best


def _subsequence(needle: str, haystack: str) -> bool:
    """Return whether needle characters appear in order inside haystack."""
    iterator = iter(haystack)
    return all(char in iterator for char in needle)


class CommandRegistry:
    """An ordered, alias-aware registry of command specifications."""

    def __init__(self) -> None:
        self._specs: dict[str, CommandSpec] = {}

    def register(self, spec: CommandSpec, *, replace: bool = False) -> CommandSpec:
        """Register a command, refusing name and alias collisions."""
        if not isinstance(spec, CommandSpec):
            raise RegistryError("Only CommandSpec values can be registered")
        for name in spec.all_names():
            existing = self.resolve(name)
            if existing is not None and not (replace and existing.name == spec.name):
                raise RegistryError(f"Command name already registered: {name}")
        if replace:
            self._specs.pop(spec.name, None)
        self._specs[spec.name] = spec
        return spec

    def add(self, spec: CommandSpec) -> CommandSpec:
        """Register a command without replacement."""
        return self.register(spec)

    def replace(self, spec: CommandSpec) -> CommandSpec:
        """Register or replace a command by canonical name."""
        return self.register(spec, replace=True)

    def unregister(self, name: str) -> bool:
        """Remove a command by canonical name."""
        return self._specs.pop(name, None) is not None

    def get(self, name: str) -> CommandSpec | None:
        """Return a command by canonical name."""
        return self._specs.get(name)

    def resolve(self, name: str) -> CommandSpec | None:
        """Return a command by canonical name or alias."""
        direct = self._specs.get(name)
        if direct is not None:
            return direct
        folded = name.strip().casefold()
        for spec in self._specs.values():
            if folded in (alias.casefold() for alias in spec.aliases):
                return spec
        return None

    def require(self, name: str) -> CommandSpec:
        """Return a command or raise a registry error."""
        spec = self.resolve(name)
        if spec is None:
            raise RegistryError(f"Unknown command: {name}")
        return spec

    def all(self) -> tuple[CommandSpec, ...]:
        """Return every command sorted by canonical name."""
        return tuple(self._specs[name] for name in sorted(self._specs))

    def visible(self) -> tuple[CommandSpec, ...]:
        """Return non-hidden commands sorted by canonical name."""
        return tuple(spec for spec in self.all() if not spec.hidden)

    def names(self) -> tuple[str, ...]:
        """Return every canonical name and alias in stable order."""
        entries: list[str] = []
        for spec in self.all():
            entries.extend(spec.all_names())
        return tuple(entries)

    def categories(self) -> tuple[str, ...]:
        """Return the sorted category names."""
        return tuple(sorted({spec.category for spec in self.all()}))

    def by_category(self) -> dict[str, tuple[CommandSpec, ...]]:
        """Group visible commands by category."""
        grouped: dict[str, list[CommandSpec]] = {}
        for spec in self.visible():
            grouped.setdefault(spec.category, []).append(spec)
        return {name: tuple(grouped[name]) for name in sorted(grouped)}

    def search(self, query: str, *, limit: int = MAX_SEARCH_RESULTS) -> tuple[CommandMatch, ...]:
        """Return scored matches ordered by score then name."""
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer")
        matches = [match for spec in self.all() if (match := score_command(spec, query))]
        matches.sort(key=lambda match: (-match.score, match.spec.name))
        return tuple(matches[:limit])

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Return structural issues for the current registry contents."""
        issues: list[ValidationIssue] = []
        seen: dict[str, str] = {}
        for spec in self.all():
            for name in spec.all_names():
                owner = seen.get(name)
                if owner is not None and owner != spec.name:
                    issues.append(
                        ValidationIssue(
                            code=CODE_DUPLICATE,
                            message=f"Name {name} is shared by {owner} and {spec.name}",
                            path=f"commands.{spec.name}",
                        )
                    )
                seen[name] = spec.name
            if not spec.name:
                issues.append(
                    ValidationIssue(
                        code=CODE_INVALID_NAME,
                        message="Command name cannot be blank",
                        path="commands",
                    )
                )
        return tuple(issues)

    def __len__(self) -> int:
        """Return the number of registered commands."""
        return len(self._specs)
