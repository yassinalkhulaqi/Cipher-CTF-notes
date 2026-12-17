"""Span-aware parsers that turn raw capture text into classified candidates.

Parsing runs in phases ordered by specificity: code blocks claim whole regions
first so that URLs or flags inside a snippet stay code, then flags, URLs,
credentials, hashes and IP addresses claim their spans, and finally every
unclaimed line fragment is folded into free notes. A :class:`ClaimSet` records
consumed spans so one character is never classified twice.

All parsers are pure and deterministic: no clock, no randomness, no network.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable
from urllib.parse import urlsplit

from redscribe.v6.capture_inbox.types import (
    MAX_FLAG_LENGTH,
    MAX_TEXT_LENGTH,
    MAX_URL_LENGTH,
    Candidate,
    CaptureKind,
    Classification,
    CodeSnippet,
    CredentialPair,
    FlagToken,
    HashAlgorithm,
    HashToken,
    IpScope,
    IpToken,
    ShapeScore,
    Span,
    UrlParts,
    normalize_newlines,
)

URL_SCHEMES: frozenset[str] = frozenset({"http", "https", "ftp"})
TRAILING_URL_PUNCTUATION = ".,;:!?)]}>'\"`"
MIN_NOTE_SEGMENT = 2
MAX_INDENTED_LINES = 80

KNOWN_FLAG_PREFIXES: frozenset[str] = frozenset(
    {
        "flag",
        "ctf",
        "htb",
        "thm",
        "picoctf",
        "ductf",
        "corctf",
        "dice",
        "idek",
        "buckeye",
        "uiuctf",
        "tjctf",
        "amateursctf",
        "nite",
        "sekai",
        "hxp",
        "zer0pts",
        "asis",
        "balsn",
        "justctf",
        "wctf",
        "snyk",
        "csr",
        "ping",
        "maple",
        "snake",
        "grey",
        "ecw",
        "qwb",
        "hitcon",
        "bsides",
        "irisctf",
        "lactf",
        "dctf",
        "vsctf",
        "udctf",
        "sunshine",
        "wolvctf",
        "bronco",
    }
)

_URL_PATTERN = re.compile(r"(?i)\b(?:https?|ftp)://[^\s<>\"'`]+")
_FLAG_PATTERN = re.compile(r"\b([A-Za-z][A-Za-z0-9_]{0,31})\{([^{}\r\n]{0,256})\}")
_HEX_TOKEN = re.compile(
    r"(?<![0-9A-Za-z])(?:[0-9a-fA-F]{64}|[0-9a-fA-F]{40}|[0-9a-fA-F]{32})(?![0-9A-Za-z])"
)
_IPV4_TOKEN = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_IPV6_TOKEN = re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{0,4}:){2,7}[0-9a-fA-F]{0,4}(?![\w:])")
_KV_PATTERN = re.compile(
    r"(?i)(?<![\w-])(user(?:name)?|login|pass(?:word|wd)?|pwd|secret|token|api[_-]?key)"
    r"\s*[:=]\s*([^\s,;&]+)"
)
_PAIR_PATTERN = re.compile(r"([A-Za-z0-9._@+-]{1,64}):([^\s:]{3,128})")
_FENCE_OPEN = re.compile(
    r"^(?P<indent> {0,3})(?P<fence>`{3,}|~{3,})[ \t]*(?P<info>[A-Za-z0-9_+.-]*)[ \t]*$"
)
_FENCE_CLOSE = re.compile(r"^ {0,3}(?P<fence>`{3,}|~{3,})[ \t]*$")

_CODE_KEYWORDS: tuple[str, ...] = (
    "def ",
    "class ",
    "import ",
    "from ",
    "return ",
    "function ",
    "const ",
    "let ",
    "var ",
    "#include",
    "```",
    ">>> ",
    "$ ",
    "sudo ",
    "SELECT ",
    "curl ",
    "python",
    "bash",
)


class ClaimSet:
    """Tracks character spans already consumed by a higher-priority parser."""

    def __init__(self) -> None:
        self._spans: list[Span] = []

    def spans(self) -> tuple[Span, ...]:
        """Return claimed spans sorted by start offset."""
        return tuple(sorted(self._spans, key=lambda span: span.start))

    def is_claimed(self, span: Span) -> bool:
        """Return whether a span overlaps an already claimed region."""
        return any(existing.overlaps(span) for existing in self._spans)

    def try_claim(self, span: Span) -> bool:
        """Claim a span unless it is empty or overlaps an existing claim."""
        if span.length == 0 or self.is_claimed(span):
            return False
        self._spans.append(span)
        return True


def lines_with_offsets(text: str) -> tuple[tuple[int, str], ...]:
    """Split text into lines paired with their offset in the original string."""
    result: list[tuple[int, str]] = []
    offset = 0
    for line in text.split("\n"):
        result.append((offset, line.rstrip("\r")))
        offset += len(line) + 1
    return tuple(result)


def parse_url(raw: str) -> UrlParts | None:
    """Decompose a URL, returning ``None`` when it is not a valid absolute URL."""
    text = raw.strip()
    if not text or len(text) > MAX_URL_LENGTH:
        return None
    if any(character.isspace() for character in text):
        return None
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.casefold()
    if scheme not in URL_SCHEMES:
        return None
    host = (parts.hostname or "").strip().casefold()
    if not host:
        return None
    if port is not None and not 0 < port < 65536:
        return None
    return UrlParts(
        raw=text,
        scheme=scheme,
        host=host,
        port=port,
        path=parts.path,
        query=parts.query,
        fragment=parts.fragment,
    )


def flag_issue(body: str) -> str:
    """Return a stable problem description for a flag body, or an empty string."""
    if not body:
        return "flag body is empty"
    if len(body) > MAX_FLAG_LENGTH:
        return "flag body is too long"
    if any(character.isspace() for character in body):
        return "flag body contains whitespace"
    if any(not character.isprintable() for character in body):
        return "flag body contains non-printable characters"
    return ""


def parse_flag(raw: str) -> FlagToken | None:
    """Parse a whole ``prefix{body}`` flag token, validating the body."""
    text = raw.strip()
    match = re.fullmatch(r"([A-Za-z][A-Za-z0-9_]{0,31})\{([^{}\r\n]*)\}", text)
    if match is None:
        return None
    prefix = match.group(1)
    body = match.group(2)
    lowered = prefix.casefold()
    if lowered not in KNOWN_FLAG_PREFIXES and not lowered.endswith("ctf"):
        return None
    issue = flag_issue(body)
    return FlagToken(raw=text, prefix=prefix, body=body, valid=not issue, issue=issue)


def parse_hash(raw: str) -> HashToken | None:
    """Parse a hex digest whose length identifies the algorithm."""
    text = raw.strip()
    if not text or not re.fullmatch(r"[0-9a-fA-F]+", text):
        return None
    algorithm = HashAlgorithm.for_length(len(text))
    if algorithm is None:
        return None
    return HashToken(raw=text, algorithm=algorithm, value=text)


def scope_for(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> IpScope:
    """Classify an address into a coarse scope, most specific first."""
    if address.is_loopback:
        return IpScope.LOOPBACK
    if address.is_link_local:
        return IpScope.LINK_LOCAL
    if address.is_multicast:
        return IpScope.MULTICAST
    if address.is_unspecified or address.is_reserved:
        return IpScope.RESERVED
    if address.is_private:
        return IpScope.PRIVATE
    return IpScope.PUBLIC


def parse_ip(raw: str) -> IpToken | None:
    """Parse and validate an IPv4 or IPv6 address."""
    text = raw.strip()
    if not text:
        return None
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    return IpToken(
        raw=text, address=str(address), version=address.version, scope=scope_for(address)
    )


def parse_code_block(
    raw: str, language: str = "", *, fenced: bool = True, closed: bool = True
) -> CodeSnippet:
    """Wrap already-extracted code content in a validated snippet."""
    lines = [line for line in normalize_newlines(raw).split("\n") if line.strip()]
    return CodeSnippet(
        raw=raw,
        language=language or "text",
        fenced=fenced,
        closed=closed,
        line_count=len(lines),
    )


def _is_ip_text(text: str) -> bool:
    """Return whether text parses as an IP address."""
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def parse_credential_line(line: str) -> tuple[CredentialPair, ...]:
    """Extract credential-looking pairs from one line.

    Two deterministic shapes are recognised: ``key=value`` assignments whose
    key names identity or secret fields, and a bare ``user:secret`` pair. Host
    and port combinations (``example.com:443``, ``10.0.0.1:8080``) are excluded.
    """
    text = line.strip()
    if not text or "\n" in text:
        return ()
    matches = list(_KV_PATTERN.finditer(text))
    if matches:
        identity = ""
        secret = ""
        for match in matches:
            key = match.group(1).casefold()
            value = match.group(2)
            if key.startswith("user") or key == "login":
                identity = value
            elif value:
                secret = value
        if not secret:
            return ()
        first, last = matches[0], matches[-1]
        return (
            CredentialPair(
                raw=text[first.start() : last.end()],
                identity=identity,
                secret=secret,
                source="key-value",
            ),
        )
    pair = _PAIR_PATTERN.fullmatch(text)
    if pair is None:
        return ()
    left, right = pair.group(1), pair.group(2)
    if left.casefold() in URL_SCHEMES or left.casefold() == "localhost":
        return ()
    if right.isdigit() and (_is_ip_text(left) or "." in left or len(right) <= 5):
        return ()
    return (CredentialPair(raw=text, identity=left, secret=right, source="pair"),)


def looks_like_code(line: str) -> bool:
    """Return whether a single line carries common code signals."""
    stripped = line.strip()
    if not stripped:
        return False
    if any(stripped.startswith(keyword) for keyword in _CODE_KEYWORDS):
        return True
    if re.search(r"[;{}]|=>|\(\)|\)\s*;?$", stripped):
        return True
    if re.match(r"^[\w.\[\]]+\s*\(.*\)\s*;?$", stripped):
        return True
    return bool(
        stripped.endswith(":")
        and re.match(r"^(def|class|if|for|while|else|elif|try|except|with)\b", stripped)
    )


def is_fenced_text(text: str) -> bool:
    """Return whether text begins with a Markdown fence opener."""
    first = normalize_newlines(text).split("\n", 1)[0]
    return _FENCE_OPEN.match(first) is not None


def _dedent(lines: Iterable[str]) -> str:
    """Remove the common leading indentation from non-blank lines."""
    values = list(lines)
    indents = [len(line) - len(line.lstrip()) for line in values if line.strip()]
    cut = min(indents) if indents else 0
    return "\n".join(line[cut:] if line.strip() else "" for line in values).strip("\n")


def _classification(kind: CaptureKind, score: int, evidence: Iterable[str]) -> Classification:
    """Build a classification without alternatives.

    Alternatives are filled in by :mod:`redscribe.v6.capture_inbox.classifier`
    so that the parsers never depend on the classifier.
    """
    return Classification(kind=kind, score=score, evidence=tuple(evidence))


def extract_code_blocks(text: str, claims: ClaimSet) -> tuple[Candidate, ...]:
    """Extract fenced and indented code blocks, claiming their full spans."""
    candidates: list[Candidate] = []
    lines = lines_with_offsets(text)
    index = 0
    while index < len(lines):
        offset, line = lines[index]
        opener = _FENCE_OPEN.match(line)
        if opener is None or claims.is_claimed(Span(offset, offset + len(line))):
            index += 1
            continue
        fence = opener.group("fence")
        marker = fence[0]
        language = opener.group("info") or "text"
        content: list[str] = []
        closing_index: int | None = None
        cursor = index + 1
        while cursor < len(lines):
            _, candidate_line = lines[cursor]
            closer = _FENCE_CLOSE.match(candidate_line)
            if (
                closer is not None
                and closer.group("fence")[0] == marker
                and len(closer.group("fence")) >= len(fence)
            ):
                closing_index = cursor
                break
            content.append(candidate_line)
            cursor += 1
        last_index = closing_index if closing_index is not None else len(lines) - 1
        end = lines[last_index][0] + len(lines[last_index][1])
        span = Span(offset, end)
        body = "\n".join(content).rstrip()
        if body.strip() and claims.try_claim(span):
            closed = closing_index is not None
            snippet = parse_code_block(body, language, fenced=True, closed=closed)
            score = 92 if closed else 68
            evidence = [
                f"fence:{marker}",
                f"language:{snippet.language}",
                f"lines:{snippet.line_count}",
            ]
            if not closed:
                evidence.append("unclosed")
            candidates.append(
                Candidate(
                    span=span,
                    text=body,
                    classification=_classification(CaptureKind.CODE, score, evidence),
                    metadata={
                        "language": snippet.language,
                        "fenced": "true",
                        "closed": "true" if closed else "false",
                        "lines": str(snippet.line_count),
                    },
                )
            )
        index = last_index + 1

    index = 0
    while index < len(lines):
        offset, line = lines[index]
        if claims.is_claimed(Span(offset, offset + len(line))) or not line.strip():
            index += 1
            continue
        if not (line.startswith("    ") or line.startswith("\t")):
            index += 1
            continue
        block: list[str] = []
        start = offset
        end = offset + len(line)
        cursor = index
        while cursor < len(lines) and cursor - index < MAX_INDENTED_LINES:
            candidate_offset, candidate_line = lines[cursor]
            if not candidate_line.strip():
                block.append("")
                cursor += 1
                continue
            if not (candidate_line.startswith("    ") or candidate_line.startswith("\t")):
                break
            if claims.is_claimed(Span(candidate_offset, candidate_offset + len(candidate_line))):
                break
            block.append(candidate_line)
            end = candidate_offset + len(candidate_line)
            cursor += 1
        while block and not block[-1].strip():
            block.pop()
        body = _dedent(block)
        non_blank = [entry for entry in block if entry.strip()]
        span = Span(start, end)
        if (
            body.strip()
            and (len(non_blank) >= 2 or looks_like_code(body))
            and claims.try_claim(span)
        ):
            snippet = parse_code_block(body, "", fenced=False, closed=True)
            candidates.append(
                Candidate(
                    span=span,
                    text=body,
                    classification=_classification(
                        CaptureKind.CODE,
                        60 + (4 if looks_like_code(body) else 0),
                        ["indented", f"lines:{snippet.line_count}"],
                    ),
                    metadata={
                        "language": "text",
                        "fenced": "false",
                        "closed": "true",
                        "lines": str(snippet.line_count),
                    },
                )
            )
        index = max(cursor, index + 1)
    return tuple(candidates)


def extract_flags(text: str, claims: ClaimSet) -> tuple[Candidate, ...]:
    """Extract CTF flag tokens, claiming their spans."""
    candidates: list[Candidate] = []
    for match in _FLAG_PATTERN.finditer(text):
        span = Span(match.start(), match.end())
        if claims.is_claimed(span):
            continue
        token = parse_flag(match.group(0))
        if token is None or not claims.try_claim(span):
            continue
        score = 95 if token.valid else 70
        evidence = [f"prefix:{token.prefix}", f"body:{len(token.body)}"]
        if not token.valid:
            evidence.append(token.issue)
        candidates.append(
            Candidate(
                span=span,
                text=token.raw,
                classification=_classification(CaptureKind.FLAG, score, evidence),
                metadata={
                    "prefix": token.prefix,
                    "body": token.body,
                    "valid": "true" if token.valid else "false",
                    "issue": token.issue,
                },
            )
        )
    return tuple(candidates)


def _trim_url(text: str) -> str:
    """Strip sentence punctuation that clings to the end of a URL."""
    trimmed = text
    while trimmed and trimmed[-1] in TRAILING_URL_PUNCTUATION:
        if trimmed[-1] == ")" and trimmed.count("(") >= trimmed.count(")"):
            break
        trimmed = trimmed[:-1]
    return trimmed


def extract_urls(text: str, claims: ClaimSet) -> tuple[Candidate, ...]:
    """Extract absolute URLs, claiming their spans."""
    candidates: list[Candidate] = []
    for match in _URL_PATTERN.finditer(text):
        raw = _trim_url(match.group(0))
        if not raw:
            continue
        span = Span(match.start(), match.start() + len(raw))
        if claims.is_claimed(span):
            continue
        parts = parse_url(raw)
        if parts is None or not claims.try_claim(span):
            continue
        score = 90 + (5 if parts.is_secure else 0) + (3 if parts.path not in ("", "/") else 0)
        candidates.append(
            Candidate(
                span=span,
                text=parts.raw,
                classification=_classification(
                    CaptureKind.URL,
                    min(score, 100),
                    [f"scheme:{parts.scheme}", f"host:{parts.host}"],
                ),
                metadata=dict(parts.as_dict()),
            )
        )
    return tuple(candidates)


def extract_credentials(text: str, claims: ClaimSet) -> tuple[Candidate, ...]:
    """Extract credential-looking pairs line by line, claiming their spans."""
    candidates: list[Candidate] = []
    for offset, line in lines_with_offsets(text):
        if not line.strip() or claims.is_claimed(Span(offset, offset + len(line))):
            continue
        pairs = parse_credential_line(line)
        for pair in pairs:
            position = line.find(pair.raw)
            if position < 0:
                position = len(line) - len(line.lstrip())
            span = Span(offset + position, offset + position + len(pair.raw))
            if claims.is_claimed(span) or not claims.try_claim(span):
                continue
            score = 70 if pair.source == "key-value" else 64
            candidates.append(
                Candidate(
                    span=span,
                    text=pair.raw,
                    classification=_classification(
                        CaptureKind.CREDENTIAL,
                        score,
                        [f"source:{pair.source}", f"secret:{len(pair.secret)}"],
                    ),
                    metadata=dict(pair.as_dict()),
                )
            )
    return tuple(candidates)


def extract_hashes(text: str, claims: ClaimSet) -> tuple[Candidate, ...]:
    """Extract MD5/SHA-1/SHA-256 digests, claiming their spans."""
    candidates: list[Candidate] = []
    for match in _HEX_TOKEN.finditer(text):
        span = Span(match.start(), match.end())
        if claims.is_claimed(span):
            continue
        token = parse_hash(match.group(0))
        if token is None or not claims.try_claim(span):
            continue
        score = 90 if token.algorithm is HashAlgorithm.SHA256 else 84
        candidates.append(
            Candidate(
                span=span,
                text=token.raw,
                classification=_classification(
                    CaptureKind.HASH,
                    score,
                    [f"algorithm:{token.algorithm.value}", f"length:{len(token.value)}"],
                ),
                metadata={
                    "algorithm": token.algorithm.value,
                    "value": token.value,
                    "short": token.short,
                },
            )
        )
    return tuple(candidates)


def extract_ips(text: str, claims: ClaimSet) -> tuple[Candidate, ...]:
    """Extract IPv4 and IPv6 addresses, claiming their spans."""
    candidates: list[Candidate] = []
    for pattern in (_IPV4_TOKEN, _IPV6_TOKEN):
        for match in pattern.finditer(text):
            span = Span(match.start(), match.end())
            if claims.is_claimed(span):
                continue
            token = parse_ip(match.group(0))
            if token is None or not claims.try_claim(span):
                continue
            candidates.append(
                Candidate(
                    span=span,
                    text=token.raw,
                    classification=_classification(
                        CaptureKind.IP,
                        86 if token.version == 4 else 88,
                        [f"ipv{token.version}", f"scope:{token.scope.value}"],
                    ),
                    metadata={
                        "address": token.address,
                        "version": str(token.version),
                        "scope": token.scope.value,
                    },
                )
            )
    return tuple(candidates)


def line_segments(offset: int, line: str, claims: ClaimSet) -> tuple[Span, ...]:
    """Return the unclaimed segments of one line, in order."""
    line_span = Span(offset, offset + len(line))
    cuts: list[Span] = []
    for claimed in claims.spans():
        if not claimed.overlaps(line_span):
            continue
        start = max(claimed.start, line_span.start) - offset
        end = min(claimed.end, line_span.end) - offset
        if end > start:
            cuts.append(Span(start, end))
    cuts.sort(key=lambda span: span.start)
    segments: list[Span] = []
    cursor = 0
    for cut in cuts:
        if cut.start > cursor:
            segments.append(Span(cursor, cut.start))
        cursor = max(cursor, cut.end)
    if cursor < len(line):
        segments.append(Span(cursor, len(line)))
    return tuple(segments)


def _has_content(text: str) -> bool:
    """Return whether text holds at least one letter or digit."""
    return any(character.isalnum() for character in text)


def extract_notes(text: str, claims: ClaimSet) -> tuple[Candidate, ...]:
    """Fold every unclaimed line fragment into free-note candidates.

    Notes are the residual shape: their text excludes claimed regions, so a
    note span may straddle a URL or flag on the same line. Notes therefore do
    not claim spans -- nothing is parsed after them.
    """
    note_lines: list[tuple[int, int, int, str]] = []
    for index, (offset, line) in enumerate(lines_with_offsets(text)):
        if not line.strip():
            note_lines.append((index, offset, offset, ""))
            continue
        pieces: list[str] = []
        start: int | None = None
        end = offset
        for segment in line_segments(offset, line, claims):
            raw = segment.slice(line)
            stripped = raw.strip()
            if len(stripped) < MIN_NOTE_SEGMENT or not _has_content(stripped):
                continue
            pieces.append(stripped)
            if start is None:
                start = offset + segment.start + (len(raw) - len(raw.lstrip()))
            end = offset + segment.end - (len(raw) - len(raw.rstrip()))
        if pieces and start is not None:
            note_lines.append((index, start, end, " ".join(pieces)))
        else:
            note_lines.append((index, offset, offset, ""))
    candidates: list[Candidate] = []
    group: list[tuple[int, int, int, str]] = []
    for entry in (*note_lines, (-2, 0, 0, "")):
        contiguous = bool(group) and entry[3] and entry[0] == group[-1][0] + 1
        if group and not contiguous:
            content = "\n".join(item[3] for item in group)
            span = Span(group[0][1], group[-1][2])
            candidates.append(
                Candidate(
                    span=span,
                    text=content,
                    classification=_classification(
                        CaptureKind.NOTE,
                        30 + min(10, len(group)),
                        [f"lines:{len(group)}", "fallback"],
                    ),
                    metadata={"lines": str(len(group))},
                )
            )
            group = []
        if entry[3]:
            group.append(entry)
    return tuple(candidates)


def sort_candidates(candidates: Iterable[Candidate]) -> tuple[Candidate, ...]:
    """Order candidates by position, longest first, then kind priority."""
    return tuple(
        sorted(
            candidates,
            key=lambda candidate: (
                candidate.span.start,
                -candidate.span.length,
                candidate.kind.priority,
                candidate.kind.value,
            ),
        )
    )


def extract_candidates(text: str) -> tuple[Candidate, ...]:
    """Run every parser phase and return non-overlapping candidates."""
    if not isinstance(text, str):
        raise ValueError("Capture text must be a string")
    if len(text) > MAX_TEXT_LENGTH:
        raise ValueError(f"Capture text exceeds {MAX_TEXT_LENGTH} characters")
    if not text.strip():
        return ()
    claims = ClaimSet()
    candidates: list[Candidate] = []
    candidates.extend(extract_code_blocks(text, claims))
    candidates.extend(extract_flags(text, claims))
    candidates.extend(extract_urls(text, claims))
    candidates.extend(extract_credentials(text, claims))
    candidates.extend(extract_hashes(text, claims))
    candidates.extend(extract_ips(text, claims))
    candidates.extend(extract_notes(text, claims))
    return sort_candidates(candidates)


def shape_scores(text: str) -> tuple[ShapeScore, ...]:
    """Score every shape that matches a whole piece of text.

    This is the primitive behind classification and tie-breaking: shapes are
    ranked by descending score, then by kind priority, then by kind value.
    """
    raw = text.strip()
    if not raw:
        return ()
    scores: list[ShapeScore] = []
    flag = parse_flag(raw)
    if flag is not None:
        evidence = [f"prefix:{flag.prefix}", f"body:{len(flag.body)}"]
        if not flag.valid:
            evidence.append(flag.issue)
        scores.append(ShapeScore(CaptureKind.FLAG, 95 if flag.valid else 70, tuple(evidence)))
    url = parse_url(raw)
    if url is not None:
        score = 90 + (5 if url.is_secure else 0) + (3 if url.path not in ("", "/") else 0)
        scores.append(
            ShapeScore(
                CaptureKind.URL,
                min(score, 100),
                (f"scheme:{url.scheme}", f"host:{url.host}"),
            )
        )
    hashed = parse_hash(raw)
    if hashed is not None:
        scores.append(
            ShapeScore(
                CaptureKind.HASH,
                90 if hashed.algorithm is HashAlgorithm.SHA256 else 84,
                (f"algorithm:{hashed.algorithm.value}", f"length:{len(hashed.value)}"),
            )
        )
    address = parse_ip(raw)
    if address is not None:
        scores.append(
            ShapeScore(
                CaptureKind.IP,
                86 if address.version == 4 else 88,
                (f"ipv{address.version}", f"scope:{address.scope.value}"),
            )
        )
    if is_fenced_text(raw) or looks_like_code(raw):
        scores.append(ShapeScore(CaptureKind.CODE, 84, ("code-shape",)))
    credentials = parse_credential_line(raw)
    if credentials:
        scores.append(
            ShapeScore(
                CaptureKind.CREDENTIAL,
                66,
                (f"source:{credentials[0].source}",),
            )
        )
    if not scores:
        scores.append(ShapeScore(CaptureKind.NOTE, 30, ("fallback",)))
    return rank_shapes(scores)


def rank_shapes(shapes: Iterable[ShapeScore]) -> tuple[ShapeScore, ...]:
    """Rank shapes deterministically: score, priority, then kind name."""
    return tuple(
        sorted(
            shapes,
            key=lambda shape: (-shape.score, shape.kind.priority, shape.kind.value),
        )
    )
