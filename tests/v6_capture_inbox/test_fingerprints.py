"""Tests for canonical inbox fingerprints."""

from __future__ import annotations

import pytest

from redscribe.v6.capture_inbox.fingerprints import (
    dedent_block,
    fingerprint_groups,
    fingerprint_item,
    fingerprint_text,
    normalize_code,
    normalize_credential,
    normalize_flag,
    normalize_for,
    normalize_hash,
    normalize_ip,
    normalize_note,
    normalize_url,
)
from redscribe.v6.capture_inbox.types import CaptureItem, CaptureKind


class TestUrlNormalization:
    def test_case_and_scheme(self) -> None:
        assert normalize_url("HTTPS://Example.COM/Path") == "https://example.com/Path"

    def test_default_ports_are_dropped(self) -> None:
        assert normalize_url("http://example.com:80/x") == "http://example.com/x"
        assert normalize_url("https://example.com:443/x") == "https://example.com/x"
        assert normalize_url("ftp://example.com:21/x") == "ftp://example.com/x"
        assert normalize_url("https://example.com:8443/x") == "https://example.com:8443/x"

    def test_empty_path_becomes_root(self) -> None:
        assert normalize_url("https://example.com") == "https://example.com/"
        assert normalize_url("https://example.com/") == "https://example.com/"
        assert normalize_url("https://example.com/a/") == "https://example.com/a"

    def test_query_is_sorted(self) -> None:
        assert normalize_url("https://x/?b=2&a=1") == normalize_url("https://x/?a=1&b=2")

    def test_fragment_is_preserved(self) -> None:
        assert normalize_url("https://x/#a") != normalize_url("https://x/#b")

    def test_invalid_url_falls_back_to_text(self) -> None:
        assert normalize_url("Not A URL") == "not a url"


class TestOtherNormalizers:
    def test_flag_prefix_case_insensitive_but_body_is_not(self) -> None:
        assert normalize_flag("FLAG{AbC}") == normalize_flag("flag{AbC}")
        assert normalize_flag("flag{AbC}") != normalize_flag("flag{abc}")

    def test_hash_case(self) -> None:
        assert normalize_hash("A" * 32) == f"md5:{'a' * 32}"
        assert normalize_hash("g" * 32) == "g" * 32

    def test_ip_canonical_form(self) -> None:
        assert normalize_ip("2001:0db8:0000:0000:0000:0000:0000:0001") == "v6:2001:db8::1"
        assert normalize_ip("10.0.0.1") == "v4:10.0.0.1"

    def test_code_dedent_and_whitespace(self) -> None:
        left = normalize_code("    x = 1\n    y = 2\n\n")
        right = normalize_code("x = 1\ny = 2")
        assert left == right
        assert normalize_code("a\n\tb") == "a\n    b"

    def test_credential_never_contains_secret(self) -> None:
        normalized = normalize_credential("admin:hunter2")
        assert "hunter2" not in normalized
        assert normalized.startswith("admin:")
        assert normalized == normalize_credential("admin:hunter2")
        assert normalized != normalize_credential("admin:hunter3")

    def test_credential_fallback_hashes_raw_text(self) -> None:
        normalized = normalize_credential("no pair here")
        assert normalized.startswith("raw:")
        assert "no pair here" not in normalized

    def test_note_collapses_and_casefolds(self) -> None:
        assert normalize_note("  Hello \n  World ") == "hello world"

    def test_dedent_block(self) -> None:
        assert dedent_block("    a\n      b") == "a\n  b"
        assert dedent_block("") == ""


class TestFingerprintDispatch:
    def test_normalize_for_each_kind(self) -> None:
        assert normalize_for("url", "https://X/") == "https://x/"
        assert normalize_for(CaptureKind.NOTE, "A  b") == "a b"

    def test_normalize_for_rejects_bad_input(self) -> None:
        with pytest.raises(ValueError, match="Unknown capture kind"):
            normalize_for("banner", "x")
        with pytest.raises(ValueError, match="blank"):
            normalize_for("note", "   ")
        with pytest.raises(ValueError, match="string"):
            normalize_for("note", 5)  # type: ignore[arg-type]

    def test_fingerprint_is_stable_and_kind_scoped(self) -> None:
        first = fingerprint_text("note", "Hello  World")
        second = fingerprint_text("note", "hello world")
        assert first.digest == second.digest
        assert first.short == first.digest[:12]
        assert len(first.digest) == 64
        assert first.digest != fingerprint_text("url", "hello world").digest
        assert first.kind is CaptureKind.NOTE
        assert first.normalized == "hello world"

    def test_fingerprint_item_matches_text(self) -> None:
        item = CaptureItem(
            id="cap-000001",
            kind="hash",
            text="d41d8cd98f00b204e9800998ecf8427e",
            sequence=1,
        )
        assert fingerprint_item(item).digest == fingerprint_text("hash", item.text).digest

    def test_fingerprint_groups(self) -> None:
        a = CaptureItem(id="cap-000001", kind="note", text="A", sequence=1, fingerprint="a" * 64)
        b = CaptureItem(id="cap-000002", kind="note", text="a", sequence=2, fingerprint="a" * 64)
        c = CaptureItem(id="cap-000003", kind="url", text="https://x", sequence=3)
        groups = fingerprint_groups((a, b, c))
        assert groups["a" * 64] == ("cap-000001", "cap-000002")
        assert len(groups) == 2
