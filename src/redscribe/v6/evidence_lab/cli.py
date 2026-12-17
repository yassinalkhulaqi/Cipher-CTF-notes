"""Command line front-end for the evidence lab.

The CLI is a thin, deterministic formatter over :class:`EvidenceService`: it
reads one file (or stdin), never writes anything but text to stdout, and keeps
exit codes stable so it can be scripted. No network access, no telemetry.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from redscribe.v6.evidence_lab.service import EvidenceError, EvidenceService, create_service
from redscribe.v6.evidence_lab.types import (
    DEFAULT_ENTROPY_WINDOW,
    DEFAULT_PREVIEW,
    DEFAULT_ROW_WIDTH,
    DEFAULT_STRING_MIN,
)

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_FAILURE = 1


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the evidence CLI."""
    parser = argparse.ArgumentParser(
        prog="redscribe-evidence",
        description="Inspect binary evidence locally: hex, strings, entropy, digests.",
    )
    parser.add_argument("file", help="Path to the evidence file, or - for stdin")
    parser.add_argument(
        "--format",
        choices=("inspect", "hex", "strings", "entropy", "digest", "sniff", "preview"),
        default="inspect",
        help="Output format (default: inspect)",
    )
    parser.add_argument("--offset", type=int, default=0, help="Hex dump start offset")
    parser.add_argument("--length", type=int, default=None, help="Hex dump byte length")
    parser.add_argument(
        "--width",
        type=int,
        default=DEFAULT_ROW_WIDTH,
        help=f"Hex row width (default {DEFAULT_ROW_WIDTH})",
    )
    parser.add_argument(
        "--min-length",
        type=int,
        default=DEFAULT_STRING_MIN,
        help=f"Minimum string length (default {DEFAULT_STRING_MIN})",
    )
    parser.add_argument(
        "--window",
        type=int,
        default=DEFAULT_ENTROPY_WINDOW,
        help=f"Entropy window size (default {DEFAULT_ENTROPY_WINDOW})",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_PREVIEW,
        help=f"Preview byte limit (default {DEFAULT_PREVIEW})",
    )
    return parser


def read_source(path: str, stdin: bytes | None = None) -> bytes:
    """Read the evidence bytes from a file path or stdin."""
    if path == "-":
        if stdin is None:
            raise EvidenceError("invalid_input", "No stdin available for '-'")
        return stdin
    candidate = Path(path)
    if not candidate.is_file():
        raise EvidenceError("invalid_input", f"Not a file: {path}")
    return candidate.read_bytes()


def render(
    data: bytes,
    *,
    output: str = "inspect",
    service: EvidenceService | None = None,
    offset: int = 0,
    length: int | None = None,
    width: int = DEFAULT_ROW_WIDTH,
    min_length: int = DEFAULT_STRING_MIN,
    window: int = DEFAULT_ENTROPY_WINDOW,
    limit: int = DEFAULT_PREVIEW,
) -> str:
    """Render one evidence buffer in the requested format."""
    lab = service or create_service()
    if output == "hex":
        return lab.hex_dump(data, offset=offset, length=length, width=width).render()
    if output == "strings":
        hits = lab.strings(data, min_length=min_length)
        return "\n".join(f"{hit.offset:08x}  {hit.text}" for hit in hits)
    if output == "entropy":
        report = lab.entropy(data, window)
        peak = report.peak_window
        lines = [
            f"overall   {report.overall:.4f} bits/byte ({report.label})",
            f"windows   {report.window_count} x {report.window_size} bytes",
            f"mean      {report.mean_window:.4f}",
        ]
        if peak is not None:
            lines.append(f"peak      {peak.entropy:.4f} at offset {peak.offset:#x}")
        return "\n".join(lines)
    if output == "digest":
        digests = lab.digest(data)
        return "\n".join(
            [
                f"sha256  {digests.sha256}",
                f"sha1    {digests.sha1}",
                f"md5     {digests.md5}",
                f"size    {digests.size}",
            ]
        )
    if output == "sniff":
        magic = lab.sniff(data)
        return f"{magic.kind.value}  {magic.description}  (signature {magic.signature})"
    if output == "preview":
        preview_text, redactions = lab.preview(data, limit=limit)
        suffix = f"\n[{len(redactions)} redacted span(s)]" if redactions else ""
        return f"{preview_text}{suffix}"
    inspection = lab.inspect(data)
    summary = inspection.summary()
    return "\n".join(
        [
            f"name      {inspection.name}",
            f"size      {inspection.size}",
            f"kind      {inspection.kind.value} ({inspection.magic.description})",
            f"sha256    {inspection.digests.sha256}",
            f"entropy   {inspection.entropy.overall:.4f} ({inspection.entropy.label})",
            f"strings   {inspection.string_count}",
            f"redacted  {inspection.redaction_count}",
            f"preview   {summary['kind']}",
            "",
            inspection.hex_dump.render(),
        ]
    )


def run(
    argv: Sequence[str],
    stdin: bytes | None = None,
    service: EvidenceService | None = None,
) -> str:
    """Parse arguments and render output, raising ``EvidenceError`` on failure."""
    parser = build_parser()
    args = parser.parse_args(list(argv))
    data = read_source(str(args.file), stdin)
    return render(
        data,
        output=str(args.format),
        service=service,
        offset=int(args.offset),
        length=args.length,
        width=int(args.width),
        min_length=int(args.min_length),
        window=int(args.window),
        limit=int(args.limit),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point returning a process exit code."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    stdin_bytes = None if sys.stdin.isatty() else sys.stdin.buffer.read()
    try:
        text = run(arguments, stdin=stdin_bytes)
    except EvidenceError as error:
        sys.stderr.write(f"error: {error.message}\n")
        return EXIT_FAILURE
    except SystemExit as error:  # argparse already reported usage
        return int(error.code or EXIT_USAGE)
    sys.stdout.write(f"{text}\n")
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
