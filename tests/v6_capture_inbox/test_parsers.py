"""Tests for span-aware capture parsers."""

from __future__ import annotations

import pytest

from redscribe.v6.capture_inbox.parsers import (
    ClaimSet,
    extract_candidates,
    extract_code_blocks,
    extract_notes,
    flag_issue,
    is_fenced_text,
    line_segments,
    lines_with_offsets,
    looks_like_code,
    parse_code_block,
    parse_credential_line,
    parse_flag,
    parse_hash,
    parse_ip,
    parse_url,
    scope_for,
    sort_candidates,
)
from redscribe.v6.capture_inbox.types import (
    MAX_TEXT_LENGTH,
    CaptureKind,
    HashAlgorithm,
    IpScope,
    Span,
)

SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


class TestLineHelpers:
    def test_lines_with_offsets(self) -> None:
        lines = lines_with_offsets("ab\r\ncd\n")
        assert lines == ((0, "ab"), (4, "cd"), (7, ""))

    def test_claim_set(self) -> None:
        claims = ClaimSet()
        assert claims.spans() == ()
        assert claims.try_claim(Span(2, 5)) is True
        assert claims.try_claim(Span(3, 4)) is False
        assert claims.try_claim(Span(5, 9)) is True
        assert claims.try_claim(Span(8, 8)) is False
        assert claims.spans() == (Span(2, 5), Span(5, 9))
        assert claims.is_claimed(Span(0, 2)) is False

    def test_line_segments(self) -> None:
        claims = ClaimSet()
        claims.try_claim(Span(3, 10))
        segments = line_segments(0, "ab https://x", claims)
        assert [segment.slice("ab https://x") for segment in segments] == ["ab ", "/x"]


class TestUrlParser:
    @pytest.mark.parametrize(
        "raw",
        [
            "https://example.com",
            "http://example.com:8080/a/b?x=1#frag",
            "ftp://files.example.com/pub",
            "https://127.0.0.1:443/",
        ],
    )
    def test_valid_urls(self, raw: str) -> None:
        parts = parse_url(raw)
        assert parts is not None
        assert parts.host
        assert parts.scheme in {"http", "https", "ftp"}

    def test_parts_are_decomposed(self) -> None:
        parts = parse_url("HTTPS://Example.COM:8443/a/b?x=1&y=2#frag")
        assert parts is not None
        assert parts.scheme == "https"
        assert parts.host == "example.com"
        assert parts.port == 8443
        assert parts.path == "/a/b"
        assert parts.query == "x=1&y=2"
        assert parts.fragment == "frag"
        assert parts.has_query is True

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "example.com",
            "file:///etc/passwd",
            "http://",
            "http://example.com:bad",
            "http://exa mple.com",
        ],
    )
    def test_invalid_urls(self, raw: str) -> None:
        assert parse_url(raw) is None


class TestFlagParser:
    def test_known_prefixes(self) -> None:
        token = parse_flag("HTB{abc_123}")
        assert token is not None
        assert token.prefix == "HTB"
        assert token.valid is True
        assert parse_flag("picoCTF{ok}") is not None
        assert parse_flag("flag{ok}") is not None

    def test_ctf_suffix_is_generic(self) -> None:
        assert parse_flag("AcmeCTF{ok}") is not None

    def test_unknown_prefix_rejected(self) -> None:
        assert parse_flag("if{condition}") is None
        assert parse_flag("json{data}") is None

    def test_invalid_body_is_reported(self) -> None:
        token = parse_flag("flag{}")
        assert token is not None
        assert token.valid is False
        assert token.issue == "flag body is empty"
        spaced = parse_flag("flag{two words}")
        assert spaced is not None
        assert spaced.valid is False

    def test_flag_issue(self) -> None:
        assert flag_issue("ok-body") == ""
        assert flag_issue("") == "flag body is empty"
        assert "whitespace" in flag_issue("a b")


class TestHashAndIpParsers:
    @pytest.mark.parametrize(
        ("raw", "algorithm"),
        [
            ("d41d8cd98f00b204e9800998ecf8427e", HashAlgorithm.MD5),
            ("da39a3ee5e6b4b0d3255bfef95601890afd80709", HashAlgorithm.SHA1),
            (SHA256, HashAlgorithm.SHA256),
        ],
    )
    def test_hash_lengths(self, raw: str, algorithm: HashAlgorithm) -> None:
        token = parse_hash(raw)
        assert token is not None
        assert token.algorithm is algorithm
        assert token.value == raw

    def test_hash_rejects_other_lengths(self) -> None:
        assert parse_hash("abcd") is None
        assert parse_hash("g" * 32) is None
        assert parse_hash("a" * 33) is None

    @pytest.mark.parametrize(
        ("raw", "scope"),
        [
            ("127.0.0.1", IpScope.LOOPBACK),
            ("10.1.2.3", IpScope.PRIVATE),
            ("192.168.0.1", IpScope.PRIVATE),
            ("169.254.1.1", IpScope.LINK_LOCAL),
            ("224.0.0.1", IpScope.MULTICAST),
            ("0.0.0.0", IpScope.RESERVED),
            ("8.8.8.8", IpScope.PUBLIC),
        ],
    )
    def test_ipv4_scopes(self, raw: str, scope: IpScope) -> None:
        token = parse_ip(raw)
        assert token is not None
        assert token.version == 4
        assert token.scope is scope

    def test_ipv6(self) -> None:
        token = parse_ip("::1")
        assert token is not None
        assert token.version == 6
        assert token.scope is IpScope.LOOPBACK
        compressed = parse_ip("2001:0db8:0000:0000:0000:0000:0000:0001")
        assert compressed is not None
        assert compressed.address == "2001:db8::1"

    def test_ip_rejects_invalid(self) -> None:
        assert parse_ip("999.1.1.1") is None
        assert parse_ip("example.com") is None
        assert scope_for(__import__("ipaddress").ip_address("8.8.8.8")) is IpScope.PUBLIC


class TestCodeAndCredentials:
    def test_parse_code_block(self) -> None:
        snippet = parse_code_block("a = 1\n\nb = 2\n", "Python", fenced=False, closed=False)
        assert snippet.language == "python"
        assert snippet.fenced is False
        assert snippet.closed is False
        assert snippet.line_count == 2

    def test_looks_like_code(self) -> None:
        assert looks_like_code("def solve():") is True
        assert looks_like_code("const x = () => 1;") is True
        assert looks_like_code("x = 1") is False
        assert looks_like_code("just a note") is False
        assert looks_like_code("if (x) {") is True

    def test_is_fenced_text(self) -> None:
        assert is_fenced_text("```python\nx\n```") is True
        assert is_fenced_text("~~~\nx\n~~~") is True
        assert is_fenced_text("plain") is False

    def test_credential_key_value(self) -> None:
        pairs = parse_credential_line("user=admin password=hunter2")
        assert len(pairs) == 1
        assert pairs[0].identity == "admin"
        assert pairs[0].secret == "hunter2"
        assert pairs[0].source == "key-value"
        assert pairs[0].raw == "user=admin password=hunter2"

    def test_credential_secret_only(self) -> None:
        pairs = parse_credential_line("token=abc123")
        assert pairs[0].identity == ""
        assert pairs[0].secret == "abc123"

    def test_credential_pair(self) -> None:
        pairs = parse_credential_line("admin:hunter2")
        assert pairs[0].identity == "admin"
        assert pairs[0].source == "pair"
        numeric = parse_credential_line("admin:123456")
        assert numeric
        assert numeric[0].secret == "123456"

    @pytest.mark.parametrize(
        "line",
        [
            "https://example.com",
            "example.com:443",
            "10.0.0.1:8080",
            "localhost:8080",
            "12:30",
            "username=admin",
            "",
        ],
    )
    def test_credential_negatives(self, line: str) -> None:
        assert parse_credential_line(line) == ()


class TestCandidateExtraction:
    def test_blank_text(self) -> None:
        assert extract_candidates("") == ()
        assert extract_candidates("   \n ") == ()

    def test_text_limit(self) -> None:
        with pytest.raises(ValueError, match="exceeds"):
            extract_candidates("x" * (MAX_TEXT_LENGTH + 1))

    def test_mixed_capture_has_disjoint_spans(self) -> None:
        text = (
            f"https://example.com/a 10.0.0.5\nflag{{hello}}\n{SHA256}\nadmin:hunter2\na free note\n"
        )
        candidates = extract_candidates(text)
        kinds = [candidate.kind for candidate in candidates]
        assert kinds == [
            CaptureKind.URL,
            CaptureKind.IP,
            CaptureKind.FLAG,
            CaptureKind.HASH,
            CaptureKind.CREDENTIAL,
            CaptureKind.NOTE,
        ]
        spans = [candidate.span for candidate in candidates]
        assert spans == sorted(spans, key=lambda span: span.start)
        for position, left in enumerate(spans):
            for right in spans[position + 1 :]:
                assert not left.overlaps(right)
        for candidate in candidates:
            assert candidate.span.start <= len(text)

    def test_code_fence_claims_embedded_url(self) -> None:
        text = "```python\nprint('https://example.com')\n```"
        candidates = extract_candidates(text)
        assert len(candidates) == 1
        assert candidates[0].kind is CaptureKind.CODE
        assert candidates[0].metadata["language"] == "python"

    def test_unclosed_fence(self) -> None:
        text = "```python\nx = 1\ny = 2\n"
        candidates = extract_candidates(text)
        assert len(candidates) == 1
        assert candidates[0].kind is CaptureKind.CODE
        assert candidates[0].metadata["closed"] == "false"

    def test_indented_code(self) -> None:
        text = "intro\n    x = 1\n    y = 2\noutro"
        candidates = extract_candidates(text)
        code = [candidate for candidate in candidates if candidate.kind is CaptureKind.CODE]
        notes = [candidate for candidate in candidates if candidate.kind is CaptureKind.NOTE]
        assert len(code) == 1
        assert code[0].text == "x = 1\ny = 2"
        assert [note.text for note in notes] == ["intro", "outro"]

    def test_url_trailing_punctuation(self) -> None:
        candidates = extract_candidates("Visit https://example.com.")
        url = [candidate for candidate in candidates if candidate.kind is CaptureKind.URL]
        assert len(url) == 1
        assert url[0].text == "https://example.com"

    def test_url_host_is_not_reparsed_as_ip(self) -> None:
        candidates = extract_candidates("http://10.0.0.5:8080/x")
        assert [candidate.kind for candidate in candidates] == [CaptureKind.URL]

    def test_credential_secret_is_not_reparsed_as_hash(self) -> None:
        text = "password=d41d8cd98f00b204e9800998ecf8427e"
        candidates = extract_candidates(text)
        assert [candidate.kind for candidate in candidates] == [CaptureKind.CREDENTIAL]

    def test_note_merges_consecutive_lines(self) -> None:
        candidates = extract_candidates("alpha\nbeta\ngamma")
        assert len(candidates) == 1
        assert candidates[0].kind is CaptureKind.NOTE
        assert candidates[0].text == "alpha\nbeta\ngamma"

    def test_note_around_claimed_span(self) -> None:
        candidates = extract_candidates("see https://example.com now")
        kinds = [candidate.kind for candidate in candidates]
        assert kinds == [CaptureKind.NOTE, CaptureKind.URL]
        assert candidates[0].text == "see now"

    def test_punctuation_only_yields_nothing(self) -> None:
        assert extract_candidates("---\n===") == ()

    def test_sort_candidates_is_stable(self) -> None:
        text = "https://a.example and https://b.example"
        candidates = extract_candidates(text)
        ordered = sort_candidates(candidates)
        assert ordered == candidates

    def test_extract_code_and_notes_directly(self) -> None:
        claims = ClaimSet()
        code = extract_code_blocks("```\nx\n```\nnote", claims)
        assert len(code) == 1
        notes = extract_notes("```\nx\n```\nnote", claims)
        assert [note.text for note in notes] == ["note"]
