# ruff: noqa: T201
"""Capture RedScribe main-screen screenshots for docs/design.

Runs the real app against a fresh demo vault in a temporary directory and
captures every main screen in both themes at both documentation viewports.
Nothing is mocked: the Python server, the bundled frontend, and a real
browser (Playwright/Chromium) do the work.

Usage:
    python3 scripts/screenshots.py --out docs/design/screenshots
    python3 scripts/screenshots.py --app-dir /path/to/checkout --out docs/design/before

Requires: ``pip install playwright && playwright install chromium``.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

THEMES = ("dark", "light")
SIZES = (("1280", "800"), ("1920", "1080"))

# Capture order matters: the dashboard is captured from a fresh boot, modal
# screens are captured over the dashboard, and the note view comes last so the
# sidebar selection state stays identical across runs.
SCREENS: tuple[tuple[str, dict[str, object]], ...] = (
    ("home", {"kind": "url", "path": "/", "wait": ".dashboard"}),
    ("palette", {"kind": "key", "key": "Control+p", "wait": ".palette-input-row"}),
    (
        "search",
        {
            "kind": "key",
            "key": "Control+Shift+f",
            "wait": 'input[aria-label="Full-text search"]',
        },
    ),
    (
        "snippets",
        {"kind": "sidebar", "text": "Snippet library", "wait": ".snippets-modal"},
    ),
    (
        "flag-intel",
        {"kind": "sidebar", "text": "Flag intelligence", "wait": ".flag-intel-modal"},
    ),
    ("graph", {"kind": "sidebar", "text": "Vault graph", "wait": ".graph-modal"}),
    (
        "timeline",
        {"kind": "sidebar", "text": "Recent activity", "wait": ".timeline-modal"},
    ),
    ("settings", {"kind": "settings", "wait": ".settings-modal"}),
    ("note", {"kind": "note", "wait": ".note-head"}),
)

URL_RE = re.compile(r"serving at (http://127\.0\.0\.1:\d+)/")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--app-dir",
        type=Path,
        default=REPO_ROOT,
        help="Checkout to serve the frontend from (default: this repo).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO_ROOT / "docs" / "design" / "screenshots",
        help="Output directory for {theme}/{size}/{screen}.png.",
    )
    parser.add_argument(
        "--themes",
        nargs="+",
        default=list(THEMES),
        choices=list(THEMES),
        help="Themes to capture.",
    )
    parser.add_argument(
        "--keep-vault",
        action="store_true",
        help="Keep the temporary vault directories (for debugging).",
    )
    return parser.parse_args()


def start_server(app_dir: Path, theme: str, vault_dir: Path) -> tuple[subprocess.Popen[str], str]:
    """Launch the real RedScribe server and return (process, base_url)."""
    vault = vault_dir / "vault.sqlite"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(app_dir / "src")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "redscribe",
            "--vault",
            str(vault),
            "--demo",
            "--theme",
            theme,
            "--ui",
            "browser",
            "--no-open",
            "--port",
            "0",
            "--log-level",
            "INFO",
        ],
        cwd=app_dir,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    deadline = time.time() + 30
    base_url = ""
    assert process.stdout is not None
    while time.time() < deadline:
        line = process.stdout.readline()
        if not line:
            if process.poll() is not None:
                raise RuntimeError(f"server exited early: {process.returncode}")
            continue
        sys.stdout.write(f"  [server] {line}")
        match = URL_RE.search(line)
        if match:
            base_url = match.group(1)
            break
    if not base_url:
        process.kill()
        raise RuntimeError("server did not report its URL within 30s")
    return process, base_url


def wait_for(page: object, selector: str, timeout: float = 15000) -> None:
    page.wait_for_selector(selector, state="visible", timeout=timeout)


def capture_screen(page: object, spec: dict[str, object], base_url: str) -> None:
    kind = spec["kind"]
    wait = str(spec["wait"])
    if kind == "url":
        page.goto(f"{base_url}{spec['path']}", wait_until="networkidle")
        wait_for(page, wait)
    elif kind == "key":
        page.keyboard.press(str(spec["key"]))
        wait_for(page, wait)
    elif kind == "sidebar":
        page.locator(".sidebar-nav").get_by_text(str(spec["text"]), exact=True).click()
        wait_for(page, wait)
    elif kind == "settings":
        page.get_by_role("button", name="Settings").click()
        wait_for(page, wait)
    elif kind == "note":
        page.locator('.tree-row:has-text("HTB — Corporate")').first.click()
        wait_for(page, wait)
    else:  # pragma: no cover - guarded by SCREENS
        raise ValueError(f"unknown screen kind: {kind}")
    page.wait_for_timeout(400)  # let focus rings and hover states settle


def close_overlays(page: object) -> None:
    """Return the app to its resting state between screens."""
    for _ in range(4):
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)


def capture_theme(
    app_dir: Path,
    theme: str,
    out_root: Path,
    vault_root: Path,
) -> list[Path]:
    vault_dir = vault_root / theme
    vault_dir.mkdir(parents=True, exist_ok=True)
    process, base_url = start_server(app_dir, theme, vault_dir)
    captured: list[Path] = []
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                reduced_motion="reduce",
                device_scale_factor=1,
            )
            page = context.new_page()
            console_errors: list[str] = []
            page.on(
                "console",
                lambda message: (
                    console_errors.append(message.text) if message.type == "error" else None
                ),
            )
            for width, height in SIZES:
                page.set_viewport_size({"width": int(width), "height": int(height)})
                size = f"{width}x{height}"
                for name, spec in SCREENS:
                    close_overlays(page)
                    capture_screen(page, spec, base_url)
                    target = out_root / theme / size / f"{name}.png"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(target))
                    captured.append(target)
                    print(f"  captured {theme}/{size}/{name}.png")
                close_overlays(page)
            if console_errors:
                print(f"  console errors ({theme}): {len(console_errors)}")
                for text in console_errors[:10]:
                    print(f"    ! {text}")
            browser.close()
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
    return captured


def main() -> int:
    args = parse_args()
    try:
        import playwright  # noqa: F401
    except ImportError:
        print("error: playwright is required (pip install playwright)", file=sys.stderr)
        return 2

    app_dir = args.app_dir.resolve()
    out_root = args.out.resolve()
    total = 0
    with tempfile.TemporaryDirectory(prefix="redscribe-shots-") as tmp:
        vault_root = Path(tmp)
        for theme in args.themes:
            print(f"theme {theme}:")
            captured = capture_theme(app_dir, theme, out_root, vault_root)
            total += len(captured)
        if args.keep_vault:
            kept = Path(tempfile.mkdtemp(prefix="redscribe-vaults-"))
            shutil.copytree(tmp, kept, dirs_exist_ok=True)
            print(f"vaults kept at {kept}")
    print(f"done: {total} screenshots in {out_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
