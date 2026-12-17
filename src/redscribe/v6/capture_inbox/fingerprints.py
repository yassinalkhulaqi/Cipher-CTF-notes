"""Canonical fingerprints used to de-duplicate the capture inbox.

Each capture kind has one normalization rule so that cosmetically different
text collapses to the same identity:

- URLs: lowercase scheme/host, default ports removed, empty path as ``/``,
  trailing slash removed, query pairs sorted;
- flags: lowercase prefix, case-sensitive body;
- hashes: lowercase hex with the algorithm prefix;
- IP addresses: the compressed canonical form with the IP version;
- code: newlines normalized, tabs expanded, lines right-stripped, outer blank
  lines and common indentation removed;
- credentials: lowercase identity plus a SHA-256 of the secret, so the
  fingerprint never embeds a plaintext password;
- notes: whitespace collapsed and case-folded.

The digest is ``sha256("<kind>\\n<normalized>")``, rendered as 64 lowercase
hex characters, and is stable across processes and languages.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from urllib.parse import parse_qsl, urlencode

from redscribe.v6.capture_inbox.parsers import (
    parse_credential_line,
    parse_flag,
    parse_hash,
    parse_ip,
    parse_url,
)
from redscribe.v6.capture_inbox.types import (
    CaptureItem,
    CaptureKind,
    Fingerprint,
    collapse_whitespace,
    normalize_newlines,
    sha256_hex,
)

DEFAULT_PORTS: Mapping[tuple[str, int], bool] = {
    ("http", 80): True,
    ("https", 443): True,
    ("ftp", 21): True,
}


def dedent_block(text: str) -> str:
    """Remove common indentation from a multi-line block."""
    lines = text.split("\n")
    indents = [len(line) - len(line.lstrip()) for line in lines if line.strip()]
    cut = min(indents) if indents else 0
    return "\n".join(line[cut:] if line.strip() else "" for line in lines)


def normalize_url(text: str) -> str:
    """Return the canonical identity of a URL."""
    parts = parse_url(text)
    if parts is None:
        return collapse_whitespace(text).casefold()
    scheme = parts.scheme.casefold()
    host = parts.host.casefold().rstrip(".")
    port = parts.port
    if port is not None and DEFAULT_PORTS.get((scheme, port), False):
        port = None
    authority = host if port is None else f"{host}:{port}"
    path = parts.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/") or "/"
    query = urlencode(
        sorted(parse_qsl(parts.query, keep_blank_values=True)),
        doseq=False,
    )
    normalized = f"{scheme}://{authority}{path}"
    if query:
        normalized = f"{normalized}?{query}"
    if parts.fragment:
        normalized = f"{normalized}#{parts.fragment}"
    return normalized


def normalize_flag(text: str) -> str:
    """Return the canonical identity of a flag token."""
    token = parse_flag(text)
    if token is None:
        return collapse_whitespace(text).casefold()
    return token.canonical


def normalize_hash(text: str) -> str:
    """Return the canonical identity of a hex digest."""
    token = parse_hash(text)
    if token is None:
        return collapse_whitespace(text).casefold()
    return f"{token.algorithm.value}:{token.value}"


def normalize_ip(text: str) -> str:
    """Return the canonical identity of an IP address."""
    token = parse_ip(text)
    if token is None:
        return collapse_whitespace(text).casefold()
    return f"v{token.version}:{token.address}"


def normalize_code(text: str) -> str:
    """Return the canonical identity of a code snippet."""
    normalized = normalize_newlines(text).expandtabs(4)
    lines = [line.rstrip() for line in normalized.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return dedent_block("\n".join(lines))


def normalize_credential(text: str) -> str:
    """Return the canonical identity of a credential without leaking it."""
    pairs = parse_credential_line(text)
    if not pairs:
        return f"raw:{sha256_hex(collapse_whitespace(text))}"
    pair = pairs[0]
    return f"{pair.identity.casefold()}:{sha256_hex(pair.secret)}"


def normalize_note(text: str) -> str:
    """Return the canonical identity of free note text."""
    return collapse_whitespace(text).casefold()


_NORMALIZERS = {
    CaptureKind.URL: normalize_url,
    CaptureKind.FLAG: normalize_flag,
    CaptureKind.HASH: normalize_hash,
    CaptureKind.IP: normalize_ip,
    CaptureKind.CODE: normalize_code,
    CaptureKind.CREDENTIAL: normalize_credential,
    CaptureKind.NOTE: normalize_note,
}


def normalize_for(kind: CaptureKind | str, text: str) -> str:
    """Normalize text according to its capture kind."""
    resolved = CaptureKind.parse(kind)
    if not isinstance(text, str):
        raise ValueError("Fingerprint text must be a string")
    if not text.strip():
        raise ValueError("Fingerprint text cannot be blank")
    return _NORMALIZERS[resolved](text)


def fingerprint_text(kind: CaptureKind | str, text: str) -> Fingerprint:
    """Build the canonical fingerprint of one piece of text."""
    resolved = CaptureKind.parse(kind)
    normalized = normalize_for(resolved, text)
    digest = sha256_hex(f"{resolved.value}\n{normalized}")
    return Fingerprint(kind=resolved, normalized=normalized, digest=digest)


def fingerprint_item(item: CaptureItem) -> Fingerprint:
    """Build the fingerprint of a stored item from its kind and text."""
    return fingerprint_text(item.kind, item.text)


def fingerprint_groups(items: Iterable[CaptureItem]) -> dict[str, tuple[str, ...]]:
    """Group item ids by fingerprint digest, preserving item order."""
    groups: dict[str, list[str]] = {}
    for item in items:
        digest = item.fingerprint or fingerprint_item(item).digest
        groups.setdefault(digest, []).append(item.id)
    return {digest: tuple(ids) for digest, ids in sorted(groups.items())}
