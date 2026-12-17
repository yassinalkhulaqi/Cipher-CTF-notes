"""Tests for the evidence lab service."""

from __future__ import annotations

import pytest

from redscribe.v6.evidence_lab.service import (
    EvidenceError,
    EvidenceService,
    InspectionOptions,
    create_service,
    decode_preview,
    decode_source,
    digest_text,
    encode_source,
    printable_ratio,
    shannon_entropy,
)
from redscribe.v6.evidence_lab.types import (
    BundleDiff,
    EvidenceBundle,
    EvidenceKind,
    HexRow,
    SecretRule,
)


@pytest.fixture
def service() -> EvidenceService:
    return create_service()


class TestEntropyAndText:
    def test_shannon_entropy(self) -> None:
        assert shannon_entropy(b"") == 0.0
        assert shannon_entropy(b"\x00" * 16) == 0.0
        assert shannon_entropy(bytes(range(256))) == pytest.approx(8.0)
        assert shannon_entropy(b"ab" * 32) == pytest.approx(1.0)
        assert shannon_entropy(b"abcd") == pytest.approx(2.0)

    def test_printable_ratio(self) -> None:
        assert printable_ratio(b"") == 0.0
        assert printable_ratio(b"hello world\n") == 1.0
        assert printable_ratio(b"\x00\x01\x02\x03") == 0.0
        assert printable_ratio(b"ab\x00\x01") == pytest.approx(0.5)

    def test_decode_preview(self) -> None:
        assert decode_preview(b"hi\nthere\t!") == "hi\\nthere\\t!"
        assert decode_preview(b"\x00\xff") == "\\x00\\xff"
        assert decode_preview(b"abcdef", 3) == "abc..."
        assert decode_preview(b"abcdef", 6) == "abcdef"
        with pytest.raises(EvidenceError):
            decode_preview(b"x", 0)


class TestHexDump:
    def test_full_rows(self, service: EvidenceService) -> None:
        data = bytes(range(0x41, 0x41 + 33))
        dump = service.hex_dump(data)
        assert dump.total == 33
        assert dump.width == 16
        assert len(dump.rows) == 3
        assert dump.rows[0].offset == 0
        assert dump.rows[1].offset == 16
        assert dump.rows[2].offset == 32
        assert dump.rows[2].data == b"a"
        assert dump.base_offset == 0
        assert dump.end == 33
        rendered = dump.render().splitlines()
        assert rendered[0].startswith("00000000  41 42 43")
        assert rendered[0].endswith("|ABCDEFGHIJKLMNOP|")

    def test_slice_and_base_offset(self, service: EvidenceService) -> None:
        data = b"0123456789abcdef" * 2
        dump = service.hex_dump(data, offset=4, length=10, width=8)
        assert dump.base_offset == 4
        assert dump.span == 10
        assert [row.offset for row in dump.rows] == [4, 12]
        assert dump.rows[0].data == b"456789ab"
        assert dump.rows[1].data == b"cd"
        assert dump.byte_at(13) == ord("d")
        assert dump.byte_at(99) is None

    def test_empty_and_out_of_bounds(self, service: EvidenceService) -> None:
        assert service.hex_dump(b"").rows == ()
        assert service.hex_dump(b"abc", offset=3).rows == ()
        with pytest.raises(EvidenceError):
            service.hex_dump(b"abc", offset=4)
        with pytest.raises(EvidenceError):
            service.hex_dump(b"abc", offset=2, length=4)
        with pytest.raises(EvidenceError):
            service.hex_dump(b"abc", width=0)

    def test_row_widths(self, service: EvidenceService) -> None:
        for width in (1, 4, 8, 16, 32, 64):
            dump = service.hex_dump(b"abcdef", width=width)
            assert all(isinstance(row, HexRow) for row in dump.rows)
            assert sum(len(row.data) for row in dump.rows) == 6


class TestStrings:
    def test_extracts_runs_with_offsets(self, service: EvidenceService) -> None:
        data = b"\x00hello\x00world!!\x00ab"
        hits = service.strings(data, min_length=4)
        assert [(hit.offset, hit.text) for hit in hits] == [
            (1, "hello"),
            (7, "world!!"),
        ]

    def test_min_length_and_cap(self, service: EvidenceService) -> None:
        data = b"aa\x00bbbb\x00ccccc"
        assert [hit.text for hit in service.strings(data, min_length=2)] == [
            "aa",
            "bbbb",
            "ccccc",
        ]
        assert [hit.text for hit in service.strings(data, min_length=4)] == [
            "bbbb",
            "ccccc",
        ]
        capped = service.strings(data, min_length=2, max_strings=2)
        assert [hit.text for hit in capped] == ["aa", "bbbb"]

    def test_utf8_mode(self, service: EvidenceService) -> None:
        data = "héllo".encode()
        hits = service.strings(data, min_length=4, encoding="utf8")
        assert len(hits) == 1
        assert hits[0].offset == 0
        assert hits[0].text == "héllo"
        assert hits[0].byte_length == 6

    def test_trailing_run_and_validation(self, service: EvidenceService) -> None:
        hits = service.strings(b"abcd", min_length=4)
        assert [hit.text for hit in hits] == ["abcd"]
        with pytest.raises(EvidenceError):
            service.strings(b"abcd", min_length=1)
        with pytest.raises(EvidenceError):
            service.strings(b"abcd", encoding="utf16")


class TestEntropyReport:
    def test_windows_and_overall(self, service: EvidenceService) -> None:
        data = b"\x00" * 32 + bytes(range(32))
        report = service.entropy(data, window_size=16)
        assert report.size == 64
        assert report.window_size == 16
        assert report.window_count == 4
        assert report.windows[0].entropy == 0.0
        assert report.windows[3].entropy == 4.0
        assert report.overall > 0.0
        assert report.peak_window is not None
        assert report.peak_window.entropy == 4.0
        assert report.floor_window is not None
        assert report.floor_window.entropy == 0.0

    def test_empty_and_invalid(self, service: EvidenceService) -> None:
        report = service.entropy(b"")
        assert report.overall == 0.0
        assert report.window_count == 0
        with pytest.raises(EvidenceError):
            service.entropy(b"x", window_size=1)


class TestSniff:
    @pytest.mark.parametrize(
        ("payload", "kind"),
        [
            (b"\x89PNG\r\n\x1a\nrest", EvidenceKind.PNG),
            (b"\xff\xd8\xff\xe0rest", EvidenceKind.JPEG),
            (b"%PDF-1.7\n", EvidenceKind.PDF),
            (b"\x7fELF\x02\x01", EvidenceKind.ELF),
            (b"PK\x03\x04rest", EvidenceKind.ZIP),
            (b"PK\x05\x06" + b"\x00" * 18, EvidenceKind.ZIP),
            (b"\x1f\x8b\x08rest", EvidenceKind.GZIP),
            (b"SQLite format 3\x00rest", EvidenceKind.SQLITE),
        ],
    )
    def test_known_signatures(
        self, service: EvidenceService, payload: bytes, kind: EvidenceKind
    ) -> None:
        match = service.sniff(payload)
        assert match.kind is kind
        assert match.is_known
        assert match.offset == 0
        assert match.description

    def test_pe_text_and_unknown(self, service: EvidenceService) -> None:
        pe = b"MZ" + b"\x00" * 58 + b"PE\x00\x00" + b"\x00" * 8
        assert service.sniff(pe).kind is EvidenceKind.PE
        assert service.sniff(b"MZshort").description == "DOS MZ stub"
        text = service.sniff(b"plain text\n")
        assert text.kind is EvidenceKind.TEXT
        assert "ASCII" in text.description
        unknown = service.sniff(b"\x00\x01\x02\x03", "blob.bin")
        assert unknown.kind is EvidenceKind.UNKNOWN
        assert "blob.bin" in unknown.description
        assert service.sniff(b"").kind is EvidenceKind.UNKNOWN


class TestDigests:
    def test_known_vectors(self, service: EvidenceService) -> None:
        digests = service.digest(b"abc")
        assert digests.sha256 == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        assert digests.sha1 == "a9993e364706816aba3e25717850c26c9cd0d89d"
        assert digests.md5 == "900150983cd24fb0d6963f7d28e17f72"
        assert digests.size == 3

    def test_empty_and_custody_digest(self, service: EvidenceService) -> None:
        empty = service.digest(b"")
        assert empty.sha256 == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        assert service.custody_digest(b"abc") == service.digest(b"abc").sha256


class TestPreviewAndRedaction:
    def test_redacts_secrets(self, service: EvidenceService) -> None:
        text = (
            b"aws AKIAIOSFODNN7EXAMPLE\n"
            b"auth: Bearer abcdefghijklmnop\n"
            b"api_key = supersecretvalue123\n"
        )
        preview, hits = service.preview(text)
        assert "AKIAIOSFODNN7EXAMPLE" not in preview
        assert "abcdefghijklmnop" not in preview
        assert "supersecretvalue123" not in preview
        assert "[redacted]" in preview
        rules = {hit.rule for hit in hits}
        assert "aws_access_key" in rules
        assert "bearer_token" in rules
        starts = [hit.start for hit in hits]
        assert starts == sorted(starts)

    def test_can_disable_redaction(self, service: EvidenceService) -> None:
        text, hits = service.preview(b"AKIAIOSFODNN7EXAMPLE", redact=False)
        assert text == "AKIAIOSFODNN7EXAMPLE"
        assert hits == ()

    def test_find_secrets_span_and_preview(self, service: EvidenceService) -> None:
        hits = service.find_secrets("x AKIAIOSFODNN7EXAMPLE y")
        assert len(hits) == 1
        assert hits[0].start == 2
        assert hits[0].end == 22
        assert hits[0].preview == "AKIAIOSFODNN7EXAMPLE"

    def test_custom_rules(self) -> None:
        lab = EvidenceService(rules=(SecretRule(name="ticket", pattern=r"TCK-\d{4}"),))
        assert lab.redact("id TCK-1234") == "id [redacted]"
        assert lab.find_secrets("TCK-1234")[0].rule == "ticket"

    def test_private_key_and_jwt(self, service: EvidenceService) -> None:
        key = "-----BEGIN RSA PRIVATE KEY-----"
        assert "redacted" in service.redact(key)
        jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop"
        assert "eyJhbGciOiJIUzI1NiJ9" not in service.redact(jwt)

    def test_long_secret_is_shortened_in_hit_preview(self, service: EvidenceService) -> None:
        long_token = "a" * 80
        hits = service.find_secrets(f"token={long_token}")
        assert hits
        assert hits[0].preview.endswith("...")

    def test_invalid_preview_limit(self, service: EvidenceService) -> None:
        with pytest.raises(EvidenceError):
            service.preview(b"x", limit=0)


class TestInspection:
    def test_default_inspection(self, service: EvidenceService) -> None:
        data = b"\x89PNG\r\n\x1a\n" + b"hello world\x00" * 4
        inspection = service.inspect(data)
        assert inspection.name == "evidence"
        assert inspection.size == len(data)
        assert inspection.kind is EvidenceKind.PNG
        assert inspection.string_count >= 1
        assert inspection.hex_dump.total == len(data)
        assert inspection.digests.size == len(data)
        assert inspection.entropy.overall > 0.0
        assert inspection.preview.startswith("\\x89PNG")
        summary = inspection.summary()
        assert summary["kind"] == "png"
        assert summary["size"] == len(data)

    def test_inspection_with_options(self, service: EvidenceService) -> None:
        data = b"offset-target-0123456789"
        options = InspectionOptions(
            name="sample.txt",
            offset=14,
            length=10,
            width=8,
            string_min=4,
            entropy_window=16,
            preview_limit=10,
        )
        inspection = service.inspect(data, options)
        assert inspection.name == "sample.txt"
        assert inspection.hex_dump.base_offset == 14
        assert inspection.hex_dump.span == 10
        assert inspection.hex_dump.rows[0].offset == 14
        assert inspection.entropy.window_size == 16

    def test_options_validation(self) -> None:
        with pytest.raises(ValueError):
            InspectionOptions(name="  ")
        with pytest.raises(ValueError):
            InspectionOptions(offset=-1)
        with pytest.raises(ValueError):
            InspectionOptions(length=-1)
        with pytest.raises(ValueError):
            InspectionOptions(width=0)
        with pytest.raises(ValueError):
            InspectionOptions(entropy_window=1)
        options = InspectionOptions()
        moved = options.with_range(2, 3)
        assert moved.offset == 2
        assert moved.length == 3
        assert moved.width == options.width

    def test_range_beyond_buffer_raises(self, service: EvidenceService) -> None:
        with pytest.raises(EvidenceError):
            service.inspect(b"abc", InspectionOptions(offset=4))


class TestBundles:
    def test_make_item_and_build(self, service: EvidenceService) -> None:
        item = service.make_item("sample.txt", b"hello")
        assert item.kind is EvidenceKind.TEXT
        assert item.size == 5
        assert item.digest == service.digest(b"hello").sha256
        explicit = service.make_item("blob.bin", b"\x00\x01", EvidenceKind.PDF)
        assert explicit.kind is EvidenceKind.PDF
        bundle = service.build_bundle("case", {"a.bin": b"one", "b.bin": b"two"})
        assert bundle.name == "case"
        assert bundle.names == ("a.bin", "b.bin")
        rebuilt = service.build_bundle("case", bundle.items)
        assert rebuilt.manifest_digest == bundle.manifest_digest
        with pytest.raises(EvidenceError):
            service.build_bundle("case", {"a": b"x", "a ": b"y"})

    def test_diff_bundles(self, service: EvidenceService) -> None:
        before = service.build_bundle(
            "before", {"gone.bin": b"gone", "kept.bin": b"kept", "changed.bin": b"v1"}
        )
        after = service.build_bundle(
            "after", {"new.bin": b"new", "kept.bin": b"kept", "changed.bin": b"v2-longer"}
        )
        diff = service.diff_bundles(before, after)
        assert isinstance(diff, BundleDiff)
        assert [item.name for item in diff.added] == ["new.bin"]
        assert [item.name for item in diff.removed] == ["gone.bin"]
        assert [change.name for change in diff.changed] == ["changed.bin"]
        assert diff.changed[0].changed_fields == ("digest", "size")
        assert diff.total == 3

    def test_diff_identical(self, service: EvidenceService) -> None:
        bundle = service.build_bundle("same", {"a": b"a"})
        assert service.diff_bundles(bundle, bundle).is_empty
        assert service.diff_bundles(EvidenceBundle(name="x"), EvidenceBundle(name="y")).is_empty


class TestSourceCodecs:
    def test_round_trip(self) -> None:
        payload = bytes(range(16))
        encoded = encode_source(payload)
        assert encoded["sha256"] == create_service().digest(payload).sha256
        assert decode_source(encoded) == payload
        assert decode_source({"hex": "0x" + payload.hex()}) == payload
        assert decode_source({"hex": " ".join(f"{b:02x}" for b in payload)}) == payload
        assert decode_source({"text": "héllo"}) == "héllo".encode()
        assert decode_source({"data": "text"}) == b"text"
        assert decode_source({"data": bytearray(b"xy")}) == b"xy"

    def test_errors(self) -> None:
        with pytest.raises(EvidenceError):
            decode_source({})
        with pytest.raises(EvidenceError):
            decode_source({"hex": "zz"})
        with pytest.raises(EvidenceError):
            decode_source({"base64": "!!!"})
        with pytest.raises(EvidenceError):
            decode_source("nope")  # type: ignore[arg-type]

    def test_digest_text_is_deterministic(self) -> None:
        assert digest_text({"a": 1, "b": 2}) == digest_text({"b": 2, "a": 1})
        assert digest_text({"a": 1}) != digest_text({"a": 2})
        assert len(digest_text(())) == 64
