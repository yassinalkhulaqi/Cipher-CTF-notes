"""Release tooling for RedScribe.

Reads ``CHANGELOG.md`` (Keep a Changelog) and the package version from
``src/redscribe/__init__.py``. The version is recovered with :mod:`ast`, so
the package is never imported.

Commands::

    release_notes.py latest [--json]
    release_notes.py notes --version X [--json]
    release_notes.py check --version X [--json]

``notes`` prints the Markdown section for a version and exits 2 when it is
absent. ``check`` validates that the section exists, is not empty, and matches
the package version; it exits 2 on any failure. ``latest`` prints the heading
of the newest released (non-``Unreleased``) version.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CHANGELOG = ROOT / "CHANGELOG.md"
DEFAULT_INIT = ROOT / "src" / "redscribe" / "__init__.py"

UNRELEASED = "Unreleased"
EXIT_INVALID = 2

_H2 = re.compile(r"^##\s+(?P<text>.+?)\s*$")
_H3 = re.compile(r"^###\s+(?P<text>.+?)\s*$")
_VERSION_HEADING = re.compile(
    r"^\[?(?P<version>[^\s\]]+)\]?(?:\s+-\s+(?P<date>\d{4}-\d{2}-\d{2}))?$"
)
_BULLET = re.compile(r"^\s*[-*]\s+(?P<text>.*)$")
_CORE_VERSION = re.compile(r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)")


class ReleaseNotesError(Exception):
    """A changelog or version problem reported by the CLI with exit code 2."""


@dataclass(frozen=True, slots=True)
class Subsection:
    """One ``###`` group (Added, Changed, Fixed, ...) inside a version."""

    name: str
    entries: tuple[str, ...]
    body: str

    def as_dict(self) -> dict[str, object]:
        return {"name": self.name, "entries": list(self.entries), "body": self.body}


@dataclass(frozen=True, slots=True)
class VersionSection:
    """One ``##`` version section of the changelog."""

    version: str
    date: str | None
    heading: str
    body: str
    subsections: tuple[Subsection, ...]

    @property
    def is_unreleased(self) -> bool:
        return self.version.casefold() == UNRELEASED.casefold()

    @property
    def is_empty(self) -> bool:
        """True when the section has no content beyond headings and blank lines."""
        for line in self.body.splitlines():
            stripped = line.strip()
            if not stripped or _H3.match(stripped):
                continue
            if stripped in {"-", "*"}:
                continue
            return False
        return True

    @property
    def markdown(self) -> str:
        """The section as Markdown, heading included, with one trailing newline."""
        if not self.body:
            return self.heading + "\n"
        return f"{self.heading}\n\n{self.body}\n"

    def as_dict(self) -> dict[str, object]:
        return {
            "version": self.version,
            "date": self.date,
            "unreleased": self.is_unreleased,
            "empty": self.is_empty,
            "subsections": [subsection.as_dict() for subsection in self.subsections],
        }


@dataclass(frozen=True, slots=True)
class Changelog:
    """A parsed changelog, newest section first as written."""

    sections: tuple[VersionSection, ...]

    def find(self, version: str) -> VersionSection | None:
        wanted = normalize_version(version).casefold()
        for section in self.sections:
            if section.version.casefold() == wanted:
                return section
        return None

    def released(self) -> tuple[VersionSection, ...]:
        return tuple(section for section in self.sections if not section.is_unreleased)

    def latest(self) -> VersionSection | None:
        released = self.released()
        if not released:
            return None
        return max(released, key=lambda section: version_key(section.version))


@dataclass(frozen=True, slots=True)
class CheckResult:
    """Outcome of validating one version against the package version."""

    version: str
    package_version: str | None
    errors: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, object]:
        return {
            "version": self.version,
            "package_version": self.package_version,
            "ok": self.ok,
            "errors": list(self.errors),
        }


def normalize_version(version: str) -> str:
    """Trim whitespace and a leading ``v``/``V`` from a tag-style version."""
    value = version.strip()
    if len(value) > 1 and value[0] in {"v", "V"} and value[1].isdigit():
        value = value[1:]
    return value


def _looks_like_version(value: str) -> bool:
    """A changelog heading is a version when it is Unreleased or starts with a digit."""
    normalized = normalize_version(value)
    return normalized.casefold() == UNRELEASED.casefold() or normalized[:1].isdigit()


def version_key(version: str) -> tuple[int, int, int, int, str]:
    """Sort key ordering versions semantically (final releases after pre-releases)."""
    value = normalize_version(version)
    core, _, prerelease = value.partition("-")
    match = _CORE_VERSION.match(core)
    if match:
        numbers = (int(match["major"]), int(match["minor"]), int(match["patch"]))
    else:
        found = [int(part) for part in re.findall(r"\d+", core)]
        found += [0] * (3 - len(found))
        numbers = (found[0], found[1], found[2])
    return (*numbers, 0 if prerelease else 1, prerelease)


def _parse_entries(lines: Sequence[str]) -> tuple[str, ...]:
    entries: list[str] = []
    current: list[str] | None = None

    def flush() -> None:
        nonlocal current
        if current is None:
            return
        entries.append("\n".join(current).strip())
        current = None

    for line in lines:
        bullet = _BULLET.match(line)
        if bullet:
            flush()
            current = [bullet.group("text").strip()]
        elif current is not None and line.strip():
            current.append(line.strip())
        elif current is not None:
            flush()
    flush()
    return tuple(entries)


def _merge_subsections(subsections: Sequence[Subsection]) -> tuple[Subsection, ...]:
    order: list[str] = []
    grouped: dict[str, list[Subsection]] = {}
    for subsection in subsections:
        key = subsection.name.casefold()
        if key not in grouped:
            order.append(key)
            grouped[key] = []
        grouped[key].append(subsection)

    merged: list[Subsection] = []
    for key in order:
        group = grouped[key]
        entries = tuple(entry for subsection in group for entry in subsection.entries)
        body = "\n\n".join(subsection.body for subsection in group if subsection.body)
        merged.append(Subsection(name=group[0].name, entries=entries, body=body))
    return tuple(merged)


def _parse_subsections(body: str) -> tuple[Subsection, ...]:
    parsed: list[Subsection] = []
    name: str | None = None
    lines: list[str] = []

    def flush() -> None:
        nonlocal name, lines
        if name is None:
            return
        text = "\n".join(lines).strip("\n")
        parsed.append(Subsection(name=name, entries=_parse_entries(text.splitlines()), body=text))
        name = None
        lines = []

    for line in body.splitlines():
        heading = _H3.match(line)
        if heading:
            flush()
            name = heading.group("text")
        elif name is not None:
            lines.append(line)
    flush()
    return _merge_subsections(parsed)


def parse_changelog(text: str) -> Changelog:
    """Parse Keep-a-Changelog Markdown into typed version sections."""
    sections: list[VersionSection] = []
    heading: str | None = None
    version: str | None = None
    date: str | None = None
    body: list[str] = []

    def flush() -> None:
        if version is None or heading is None:
            return
        raw_body = "\n".join(body).strip("\n")
        sections.append(
            VersionSection(
                version=version,
                date=date,
                heading=heading,
                body=raw_body,
                subsections=_parse_subsections(raw_body),
            )
        )

    for line in text.splitlines():
        h2 = _H2.match(line)
        if h2:
            flush()
            heading = line.rstrip()
            version = None
            date = None
            body = []
            match = _VERSION_HEADING.match(h2.group("text"))
            if match and _looks_like_version(match.group("version")):
                version = normalize_version(match.group("version"))
                date = match.group("date")
            continue
        if version is not None:
            body.append(line)
    flush()
    return Changelog(tuple(sections))


def read_package_version(path: Path) -> str:
    """Read ``__version__`` from a Python file with :mod:`ast` (no import)."""
    try:
        source = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReleaseNotesError(f"cannot read {path}: {exc}") from exc
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        raise ReleaseNotesError(f"cannot parse {path}: {exc}") from exc

    for node in tree.body:
        target: str | None = None
        value: ast.expr | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            if isinstance(node.targets[0], ast.Name):
                target = node.targets[0].id
                value = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target = node.target.id
            value = node.value
        if target == "__version__":
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                return value.value
            raise ReleaseNotesError(f"__version__ in {path} is not a string literal")
    raise ReleaseNotesError(f"no __version__ assignment in {path}")


def check_version(changelog: Changelog, version: str, init_path: Path) -> CheckResult:
    """Validate a changelog section against the package version."""
    requested = normalize_version(version)
    errors: list[str] = []

    package_version: str | None
    try:
        package_version = read_package_version(init_path)
    except ReleaseNotesError as exc:
        package_version = None
        errors.append(str(exc))

    section = changelog.find(requested)
    if section is None:
        available = ", ".join(item.version for item in changelog.sections) or "none"
        errors.append(
            f"no section for version {requested} in CHANGELOG.md (available: {available})"
        )
    elif section.is_unreleased:
        errors.append("cannot check Unreleased: --version must name a released version")
    elif section.is_empty:
        errors.append(f"CHANGELOG.md section {requested} is empty")

    if (
        package_version is not None
        and package_version != requested
        and not (section is not None and section.is_unreleased)
    ):
        errors.append(
            f"CHANGELOG.md section {requested} does not match package version "
            f"{package_version} in src/redscribe/__init__.py"
        )

    return CheckResult(version=requested, package_version=package_version, errors=tuple(errors))


def load_changelog(path: Path) -> Changelog:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReleaseNotesError(f"cannot read changelog {path}: {exc}") from exc
    return parse_changelog(text)


def _emit_json(payload: object) -> None:
    sys.stdout.write(json.dumps(payload, indent=2) + "\n")


def _cmd_latest(changelog: Changelog, *, json_output: bool) -> int:
    section = changelog.latest()
    if section is None:
        raise ReleaseNotesError("no released versions in CHANGELOG.md")
    if json_output:
        _emit_json({"version": section.version, "date": section.date, "heading": section.heading})
    else:
        sys.stdout.write(section.heading + "\n")
    return 0


def _cmd_notes(changelog: Changelog, version: str, *, json_output: bool) -> int:
    requested = normalize_version(version)
    section = changelog.find(requested)
    if section is None:
        available = ", ".join(item.version for item in changelog.sections) or "none"
        raise ReleaseNotesError(
            f"no section for version {requested} in CHANGELOG.md (available: {available})"
        )
    if json_output:
        payload = section.as_dict()
        payload["markdown"] = section.markdown
        _emit_json(payload)
    else:
        sys.stdout.write(section.markdown)
    return 0


def _cmd_check(changelog: Changelog, version: str, init_path: Path, *, json_output: bool) -> int:
    result = check_version(changelog, version, init_path)
    if json_output:
        _emit_json(result.as_dict())
    elif result.ok:
        sys.stdout.write(f"OK: {result.version} matches package version {result.package_version}\n")
    else:
        for error in result.errors:
            sys.stderr.write(f"error: {error}\n")
    return 0 if result.ok else EXIT_INVALID


def _add_common_options(parser: argparse.ArgumentParser, *, defaults: bool) -> None:
    parser.add_argument(
        "--json",
        action="store_true",
        default=False if defaults else argparse.SUPPRESS,
        help="Emit a JSON object instead of text.",
    )
    parser.add_argument(
        "--changelog",
        type=Path,
        default=DEFAULT_CHANGELOG if defaults else argparse.SUPPRESS,
        metavar="PATH",
        help="Changelog to read (default: the repository CHANGELOG.md).",
    )
    parser.add_argument(
        "--init",
        type=Path,
        default=DEFAULT_INIT if defaults else argparse.SUPPRESS,
        metavar="PATH",
        help="Package __init__.py that holds __version__.",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="release_notes.py",
        description="Inspect and validate RedScribe release notes.",
    )
    _add_common_options(parser, defaults=True)
    subcommands = parser.add_subparsers(dest="command", required=True)

    latest = subcommands.add_parser("latest", help="Print the newest released version heading.")
    _add_common_options(latest, defaults=False)

    notes = subcommands.add_parser(
        "notes", help="Print the Markdown changelog section for a version."
    )
    notes.add_argument(
        "--version",
        required=True,
        help="Version to print, with or without a leading v.",
    )
    _add_common_options(notes, defaults=False)

    check = subcommands.add_parser(
        "check", help="Validate a changelog section against the package version."
    )
    check.add_argument(
        "--version",
        required=True,
        help="Version to validate, with or without a leading v.",
    )
    _add_common_options(check, defaults=False)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        changelog = load_changelog(args.changelog)
        if args.command == "latest":
            return _cmd_latest(changelog, json_output=args.json)
        if args.command == "notes":
            return _cmd_notes(changelog, args.version, json_output=args.json)
        return _cmd_check(changelog, args.version, args.init, json_output=args.json)
    except ReleaseNotesError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return EXIT_INVALID


if __name__ == "__main__":
    raise SystemExit(main())
