from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "release_notes", ROOT / "scripts" / "release_notes.py"
)
assert _SPEC is not None
assert _SPEC.loader is not None
release_notes = importlib.util.module_from_spec(_SPEC)
sys.modules["release_notes"] = release_notes
_SPEC.loader.exec_module(release_notes)

CHANGELOG = """\
# Changelog

All notable changes to this project.

## [Unreleased]

### Added

- Work in progress.

## [1.2.0] - 2026-11-01

### Security

- Patched an issue.

### Added

- New thing.
- Another thing
  with a continuation.

### Fixed

- A bug.

## [1.0.0] - 2026-10-21

### Added

- First release.
"""


def write_release_files(
    tmp_path: Path, *, changelog: str = CHANGELOG, version: str = "1.2.0"
) -> tuple[Path, Path]:
    changelog_path = tmp_path / "CHANGELOG.md"
    changelog_path.write_text(changelog, encoding="utf-8")
    init_path = tmp_path / "src" / "redscribe" / "__init__.py"
    init_path.parent.mkdir(parents=True)
    init_path.write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    return changelog_path, init_path


def test_parse_changelog_sections_and_metadata() -> None:
    changelog = release_notes.parse_changelog(CHANGELOG)
    assert [section.version for section in changelog.sections] == [
        "Unreleased",
        "1.2.0",
        "1.0.0",
    ]
    assert changelog.sections[0].date is None
    assert changelog.sections[0].is_unreleased
    assert changelog.sections[1].date == "2026-11-01"
    assert changelog.sections[1].heading == "## [1.2.0] - 2026-11-01"


def test_parse_preserves_subsection_order() -> None:
    section = release_notes.parse_changelog(CHANGELOG).find("1.2.0")
    assert section is not None
    assert [subsection.name for subsection in section.subsections] == [
        "Security",
        "Added",
        "Fixed",
    ]


def test_parse_merges_duplicate_subsections_in_first_position() -> None:
    text = """\
## [2.0.0] - 2026-01-01

### Fixed

- first fix.

### Added

- first add.

### Fixed

- second fix.
"""
    section = release_notes.parse_changelog(text).find("2.0.0")
    assert section is not None
    assert [subsection.name for subsection in section.subsections] == ["Fixed", "Added"]
    assert section.subsections[0].entries == ("first fix.", "second fix.")
    assert section.subsections[1].entries == ("first add.",)


def test_parse_entries_keep_continuation_lines() -> None:
    section = release_notes.parse_changelog(CHANGELOG).find("1.2.0")
    assert section is not None
    added = next(subsection for subsection in section.subsections if subsection.name == "Added")
    assert added.entries == ("New thing.", "Another thing\nwith a continuation.")


def test_parse_ignores_h2_headings_that_are_not_versions() -> None:
    text = """\
## [1.0.0] - 2026-01-01

- one.

## Notes

- not part of a version.

## [0.9.0]

- old.
"""
    changelog = release_notes.parse_changelog(text)
    assert [section.version for section in changelog.sections] == ["1.0.0", "0.9.0"]
    first = changelog.find("1.0.0")
    assert first is not None
    assert "not part of a version" not in first.markdown


def test_empty_section_detection() -> None:
    text = "## [1.0.0] - 2026-01-01\n\n### Added\n\n## [0.9.0]\n\n- real.\n"
    changelog = release_notes.parse_changelog(text)
    empty = changelog.find("1.0.0")
    filled = changelog.find("0.9.0")
    assert empty is not None
    assert empty.is_empty
    assert filled is not None
    assert not filled.is_empty


def test_normalize_version_strips_only_tag_prefix() -> None:
    assert release_notes.normalize_version(" v1.2.3 ") == "1.2.3"
    assert release_notes.normalize_version("Unreleased") == "Unreleased"
    assert release_notes.normalize_version("version") == "version"


def test_version_key_orders_semantically() -> None:
    key = release_notes.version_key
    assert key("1.10.0") > key("1.9.0")
    assert key("1.0.0") > key("1.0.0-rc.1")
    assert key("v2.0.0") == key("2.0.0")


def test_notes_prints_section_markdown(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    changelog_path, _ = write_release_files(tmp_path)
    code = release_notes.main(["--changelog", str(changelog_path), "notes", "--version", "1.2.0"])
    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("## [1.2.0] - 2026-11-01\n")
    assert "### Fixed" in out
    assert "## [1.0.0]" not in out
    assert out.endswith("- A bug.\n")


def test_notes_accepts_v_prefix_and_json_after_subcommand(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    changelog_path, _ = write_release_files(tmp_path)
    code = release_notes.main(
        ["--changelog", str(changelog_path), "notes", "--version", "v1.2.0", "--json"]
    )
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["version"] == "1.2.0"
    assert payload["date"] == "2026-11-01"
    assert payload["unreleased"] is False
    assert payload["empty"] is False
    assert [subsection["name"] for subsection in payload["subsections"]] == [
        "Security",
        "Added",
        "Fixed",
    ]
    assert payload["markdown"].startswith("## [1.2.0] - 2026-11-01")


def test_notes_missing_version_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    changelog_path, _ = write_release_files(tmp_path)
    code = release_notes.main(["--changelog", str(changelog_path), "notes", "--version", "9.9.9"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "no section for version 9.9.9" in captured.err
    assert "available: Unreleased, 1.2.0, 1.0.0" in captured.err


def test_check_success(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    changelog_path, init_path = write_release_files(tmp_path)
    code = release_notes.main(
        [
            "--changelog",
            str(changelog_path),
            "--init",
            str(init_path),
            "check",
            "--version",
            "1.2.0",
        ]
    )
    assert code == 0
    assert "OK: 1.2.0 matches package version 1.2.0" in capsys.readouterr().out


def test_check_empty_section_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    changelog_path, _ = write_release_files(
        tmp_path, changelog="## [1.2.0] - 2026-01-01\n\n### Added\n"
    )
    code = release_notes.main(["--changelog", str(changelog_path), "check", "--version", "1.2.0"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "CHANGELOG.md section 1.2.0 is empty" in captured.err


def test_check_version_mismatch_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    changelog_path, init_path = write_release_files(tmp_path, version="9.9.9")
    code = release_notes.main(
        [
            "--changelog",
            str(changelog_path),
            "--init",
            str(init_path),
            "check",
            "--version",
            "1.2.0",
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "does not match package version 9.9.9" in captured.err


def test_check_missing_section_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    changelog_path, _ = write_release_files(tmp_path)
    code = release_notes.main(["--changelog", str(changelog_path), "check", "--version", "9.9.9"])
    captured = capsys.readouterr()
    assert code == 2
    assert "no section for version 9.9.9" in captured.err


def test_check_rejects_unreleased(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    changelog_path, _ = write_release_files(tmp_path)
    code = release_notes.main(
        ["--changelog", str(changelog_path), "check", "--version", "Unreleased"]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "cannot check Unreleased" in captured.err


def test_check_json_reports_failure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    changelog_path, init_path = write_release_files(tmp_path, version="9.9.9")
    code = release_notes.main(
        [
            "--changelog",
            str(changelog_path),
            "--init",
            str(init_path),
            "--json",
            "check",
            "--version",
            "1.2.0",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert code == 2
    assert payload["ok"] is False
    assert payload["version"] == "1.2.0"
    assert payload["package_version"] == "9.9.9"
    assert payload["errors"]


def test_latest_ignores_unreleased_and_orders_semantically(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    changelog = """\
## [Unreleased]

- pending.

## [1.2.0] - 2026-01-01

- mid.

## [1.10.0] - 2026-02-01

- newest.

## [1.9.0] - 2026-01-15

- old.
"""
    changelog_path, _ = write_release_files(tmp_path, changelog=changelog)
    code = release_notes.main(["--changelog", str(changelog_path), "latest"])
    assert code == 0
    assert capsys.readouterr().out == "## [1.10.0] - 2026-02-01\n"


def test_latest_json_shape(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    changelog_path, _ = write_release_files(tmp_path)
    code = release_notes.main(["--changelog", str(changelog_path), "latest", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload == {
        "version": "1.2.0",
        "date": "2026-11-01",
        "heading": "## [1.2.0] - 2026-11-01",
    }


def test_latest_without_released_versions_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    changelog_path, _ = write_release_files(tmp_path, changelog="## [Unreleased]\n\n- pending.\n")
    code = release_notes.main(["--changelog", str(changelog_path), "latest"])
    captured = capsys.readouterr()
    assert code == 2
    assert "no released versions" in captured.err


def test_read_package_version_uses_ast_without_importing(tmp_path: Path) -> None:
    init_path = tmp_path / "__init__.py"
    init_path.write_text(
        "from __future__ import annotations\n\n"
        '__version__: str = "3.2.1"\n\n'
        'raise RuntimeError("must not be imported")\n',
        encoding="utf-8",
    )
    assert release_notes.read_package_version(init_path) == "3.2.1"


def test_read_package_version_missing_raises(tmp_path: Path) -> None:
    init_path = tmp_path / "__init__.py"
    init_path.write_text("VERSION = '1.0.0'\n", encoding="utf-8")
    with pytest.raises(release_notes.ReleaseNotesError, match="no __version__"):
        release_notes.read_package_version(init_path)


def test_read_package_version_non_literal_raises(tmp_path: Path) -> None:
    init_path = tmp_path / "__init__.py"
    init_path.write_text("import os\n\n__version__ = os.environ['VERSION']\n", encoding="utf-8")
    with pytest.raises(release_notes.ReleaseNotesError, match="not a string literal"):
        release_notes.read_package_version(init_path)


def test_main_reports_unreadable_changelog(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = release_notes.main(["--changelog", str(tmp_path / "missing.md"), "latest"])
    captured = capsys.readouterr()
    assert code == 2
    assert "cannot read changelog" in captured.err
