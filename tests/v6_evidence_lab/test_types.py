"""Tests for the evidence lab value models."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from redscribe.v6.evidence_lab.types import (
    DEFAULT_SECRET_RULES,
    GENESIS_CHAIN,
    KIND_LABELS,
    KIND_MIME,
    BundleDiff,
    BundleItem,
    ByteRange,
    CustodyAction,
    CustodyEvent,
    CustodyVerification,
    DigestSet,
    EntropyReport,
    EntropyWindow,
    EvidenceBundle,
    EvidenceInspection,
    EvidenceKind,
    HexDump,
    HexRow,
    ItemChange,
    MagicMatch,
    RedactionHit,
    SecretRule,
    StringHit,
    ValidationIssue,
    canonical_json,
    entropy_label,
    entropy_tone,
    sha256_hex,
)

SHA256_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
SHA1_ABC = "a9993e364706816aba3e25717850c26c9cd0d89d"
MD5_ABC = "900150983cd24fb0d6963f7d28e17f72"
DIGEST = "a" * 64


def make_item(name: str = "sample.bin", digest: str = DIGEST, size: int = 4) -> BundleItem:
    return BundleItem(name=name, digest=digest, size=size, kind=EvidenceKind.UNKNOWN)


class TestEnums:
    def test_kind_parse_and_labels(self) -> None:
        assert EvidenceKind.parse("PNG") is EvidenceKind.PNG
        assert EvidenceKind.parse(EvidenceKind.ELF) is EvidenceKind.ELF
        assert set(KIND_LABELS) == set(EvidenceKind)
        assert set(KIND_MIME) == set(EvidenceKind)
        for kind in EvidenceKind:
            assert kind.label == KIND_LABELS[kind]
            assert kind.mime == KIND_MIME[kind]
        with pytest.raises(ValueError, match="Unknown evidence kind"):
            EvidenceKind.parse("nope")

    def test_kind_binary_classification(self) -> None:
        assert EvidenceKind.PNG.is_binary
        assert EvidenceKind.PDF.is_binary
        assert not EvidenceKind.TEXT.is_binary
        assert not EvidenceKind.UNKNOWN.is_binary
        assert EvidenceKind.PNG.as_dict() == "png"

    def test_action_parse_labels_and_values(self) -> None:
        assert CustodyAction.parse("Registered") is CustodyAction.REGISTERED
        assert CustodyAction.parse("sealed") is CustodyAction.SEALED
        assert CustodyAction.parse("EXPORTED") is CustodyAction.EXPORTED
        for action in CustodyAction:
            assert action.label
            assert action.as_dict() == action.value
        with pytest.raises(ValueError, match="Unknown custody action"):
            CustodyAction.parse("teleported")


class TestHelpers:
    def test_sha256_and_canonical_json(self) -> None:
        assert sha256_hex(b"abc") == SHA256_ABC
        assert canonical_json({"b": 1, "a": [EvidenceKind.PNG]}) == '{"a":["png"],"b":1}'
        assert canonical_json({"s": {3, 1, 2}}) == '{"s":[1,2,3]}'
        assert canonical_json(ApiFake()) == '{"value":"x"}'

    def test_entropy_labels_and_tones(self) -> None:
        assert entropy_label(0.0) == "very low"
        assert entropy_label(3.0) == "low"
        assert entropy_label(4.5) == "moderate"
        assert entropy_label(6.0) == "high"
        assert entropy_label(7.0) == "very high"
        assert entropy_label(7.9) == "near random"
        assert entropy_tone(1.0) == "low"
        assert entropy_tone(5.0) == "medium"
        assert entropy_tone(7.0) == "high"


class ApiFake:
    """A tiny model exposing ``as_dict`` for canonical rendering."""

    def as_dict(self) -> dict[str, str]:
        return {"value": "x"}


class TestValidationIssue:
    def test_fields_and_helpers(self) -> None:
        issue = ValidationIssue(code="bad", message="Bad value", path="a.b")
        assert issue.is_error
        assert issue.at("c").path == "c"
        assert issue.as_dict() == {
            "code": "bad",
            "message": "Bad value",
            "path": "a.b",
            "severity": "error",
        }
        warning = ValidationIssue(code="w", message="Careful", severity="warning")
        assert not warning.is_error

    def test_rejects_blank_and_unknown_severity(self) -> None:
        with pytest.raises(ValueError):
            ValidationIssue(code="", message="x")
        with pytest.raises(ValueError):
            ValidationIssue(code="x", message="")
        with pytest.raises(ValueError, match="severity"):
            ValidationIssue(code="x", message="y", severity="fatal")


class TestByteRange:
    def test_resolution_and_clamping(self) -> None:
        window = ByteRange(offset=4, length=8)
        assert window.end == 12
        assert window.resolve(10) == (4, 10)
        assert window.resolve(100) == (4, 12)
        assert window.clamped(10) == ByteRange(offset=4, length=6)
        assert ByteRange(offset=50).resolve(10) == (10, 10)
        assert ByteRange(offset=2).resolve(10) == (2, 10)

    def test_contains_overlaps_and_slice(self) -> None:
        window = ByteRange(offset=2, length=3)
        assert window.contains(2)
        assert window.contains(4)
        assert not window.contains(5)
        assert not window.contains(1)
        assert window.overlaps(ByteRange(offset=4, length=1))
        assert not window.overlaps(ByteRange(offset=5, length=1))
        assert window.slice(b"abcdefgh") == b"cde"
        assert ByteRange(offset=1, length=2).overlaps(ByteRange(offset=0, length=5))

    def test_shift_and_validation(self) -> None:
        assert ByteRange(offset=2, length=1).shifted(3) == ByteRange(offset=5, length=1)
        with pytest.raises(ValueError):
            ByteRange(offset=1).shifted(-2)
        with pytest.raises(ValueError):
            ByteRange(offset=-1)
        with pytest.raises(ValueError):
            ByteRange(offset=0, length=-1)
        with pytest.raises(ValueError):
            ByteRange().resolve(-1)
        assert ByteRange(offset=1, length=0).is_empty
        assert ByteRange(offset=1, length=2).as_dict() == {"offset": 1, "length": 2}


class TestHexRowAndDump:
    def test_row_rendering(self) -> None:
        row = HexRow(offset=16, data=b"Hi\x00", width=8)
        assert row.hex_pairs == ("48", "69", "00")
        assert row.ascii == "Hi."
        assert row.end == 19
        assert row.byte_at(1) == 0x69
        assert row.byte_at(9) is None
        rendered = row.render()
        assert rendered.startswith("00000010  48 69 00")
        assert rendered.endswith("|Hi.     |")
        assert row.as_dict()["hex"] == "48 69 00"

    def test_row_validation(self) -> None:
        with pytest.raises(ValueError):
            HexRow(offset=-1, data=b"a")
        with pytest.raises(ValueError):
            HexRow(offset=0, data=b"")
        with pytest.raises(ValueError):
            HexRow(offset=0, data=b"abc", width=2)
        with pytest.raises(ValueError):
            HexRow(offset=0, data="text")  # type: ignore[arg-type]

    def test_dump_contiguity_and_lookup(self) -> None:
        rows = (
            HexRow(offset=0, data=b"0123456789abcdef", width=16),
            HexRow(offset=16, data=b"xy", width=16),
        )
        dump = HexDump(rows=rows, total=18, width=16)
        assert dump.start == 0
        assert dump.end == 18
        assert dump.span == 18
        assert not dump.is_empty
        assert dump.row_at(3) is rows[0]
        assert dump.row_at(17) is rows[1]
        assert dump.row_at(99) is None
        assert dump.byte_at(16) == ord("x")
        assert dump.byte_at(99) is None
        assert len(dump.render().splitlines()) == 2
        assert dump.as_dict()["width"] == 16

    def test_dump_rejects_gaps(self) -> None:
        with pytest.raises(ValueError, match="contiguous"):
            HexDump(
                rows=(
                    HexRow(offset=0, data=b"abcd", width=4),
                    HexRow(offset=8, data=b"efgh", width=4),
                ),
                total=12,
                width=4,
            )
        with pytest.raises(ValueError, match="exceed"):
            HexDump(rows=(HexRow(offset=0, data=b"abcd", width=4),), total=2, width=4)
        with pytest.raises(ValueError):
            HexDump(rows=(), total=-1)
        with pytest.raises(ValueError):
            HexDump(rows=(HexRow(offset=0, data=b"ab", width=2),), width=4)

    def test_empty_dump(self) -> None:
        dump = HexDump(total=0)
        assert dump.is_empty
        assert dump.render() == ""
        assert dump.end == 0


class TestStringHit:
    def test_ascii_and_utf8_lengths(self) -> None:
        ascii_hit = StringHit(offset=4, text="hello")
        assert ascii_hit.byte_length == 5
        assert ascii_hit.end == 9
        utf8_hit = StringHit(offset=0, text="héllo", encoding="utf8")
        assert utf8_hit.byte_length == 6
        assert utf8_hit.as_dict()["encoding"] == "utf8"

    def test_validation(self) -> None:
        with pytest.raises(ValueError):
            StringHit(offset=-1, text="x")
        with pytest.raises(ValueError):
            StringHit(offset=0, text="")
        with pytest.raises(ValueError):
            StringHit(offset=0, text="x", encoding="utf16")


class TestEntropyModels:
    def test_window(self) -> None:
        window = EntropyWindow(offset=16, length=32, entropy=4.0)
        assert window.end == 48
        assert window.label == "moderate"
        assert window.as_dict() == {"offset": 16, "length": 32, "entropy": 4.0}
        with pytest.raises(ValueError):
            EntropyWindow(offset=0, length=1, entropy=9.0)

    def test_report_aggregates(self) -> None:
        windows = (
            EntropyWindow(offset=0, length=4, entropy=1.0),
            EntropyWindow(offset=4, length=4, entropy=5.0),
            EntropyWindow(offset=8, length=4, entropy=5.0),
        )
        report = EntropyReport(size=12, overall=4.0, window_size=4, windows=windows)
        assert report.window_count == 3
        assert report.mean_window == pytest.approx(11 / 3)
        assert report.peak_window is windows[1]
        assert report.floor_window is windows[0]
        assert not report.uniform
        assert report.buckets() == {"low": 1, "medium": 2, "high": 0}
        assert report.label == "moderate"
        assert report.tone == "medium"
        assert report.as_dict()["label"] == "moderate"

    def test_uniform_and_empty(self) -> None:
        report = EntropyReport(size=0, overall=0.0)
        assert report.mean_window == 0.0
        assert report.peak_window is None
        assert report.floor_window is None
        assert report.uniform
        same = EntropyReport(
            size=2,
            overall=1.0,
            windows=(
                EntropyWindow(offset=0, length=1, entropy=1.0),
                EntropyWindow(offset=1, length=1, entropy=1.0),
            ),
        )
        assert same.uniform
        with pytest.raises(ValueError):
            EntropyReport(size=-1, overall=0.0)
        with pytest.raises(ValueError):
            EntropyReport(size=1, overall=9.0)


class TestMagicAndDigests:
    def test_magic_match(self) -> None:
        match = MagicMatch(kind="png", signature="89504e47", description="PNG")
        assert match.kind is EvidenceKind.PNG
        assert match.is_known
        assert match.label == "PNG image"
        assert match.as_dict()["kind"] == "png"
        unknown = MagicMatch(kind=EvidenceKind.UNKNOWN, signature="unknown")
        assert not unknown.is_known
        with pytest.raises(ValueError):
            MagicMatch(kind="png", signature="")
        with pytest.raises(ValueError):
            MagicMatch(kind="png", signature="x", offset=-1)

    def test_digest_set(self) -> None:
        digests = DigestSet(sha256=SHA256_ABC, sha1=SHA1_ABC, md5=MD5_ABC, size=3)
        assert digests.get("sha256") == SHA256_ABC
        assert digests.get("SHA-1") == SHA1_ABC
        assert digests.get("md5") == MD5_ABC
        assert digests.short(8) == SHA256_ABC[:8]
        assert digests.as_dict()["size"] == 3
        with pytest.raises(ValueError):
            digests.get("crc32")
        with pytest.raises(ValueError):
            digests.short(0)
        with pytest.raises(ValueError):
            DigestSet(sha256="bad", sha1=SHA1_ABC, md5=MD5_ABC, size=3)
        with pytest.raises(ValueError):
            DigestSet(sha256=SHA256_ABC, sha1=SHA1_ABC, md5=MD5_ABC, size=-1)


class TestCustodyEvent:
    def test_chain_is_deterministic(self) -> None:
        event = CustodyEvent(
            sequence=1,
            actor="analyst",
            action=CustodyAction.REGISTERED,
            digest=DIGEST,
            note="collected",
        )
        expected = event.expected_chain()
        assert len(expected) == 64
        assert event.expected_chain() == expected
        assert not event.chained
        chained = event.with_chain(expected)
        assert chained.chained
        assert chained.linked_to(None)
        assert chained.payload()["previous"] == GENESIS_CHAIN
        assert replace(chained, note="changed").expected_chain() != expected

    def test_linking(self) -> None:
        first = CustodyEvent(sequence=1, actor="a", action="registered", digest=DIGEST).with_chain(
            "1" * 64
        )
        second = CustodyEvent(
            sequence=2,
            actor="a",
            action="inspected",
            digest=DIGEST,
            previous=first.chain,
        )
        assert second.linked_to(first)
        assert not second.linked_to(None)

    def test_validation(self) -> None:
        with pytest.raises(ValueError):
            CustodyEvent(sequence=0, actor="a", action="registered", digest=DIGEST)
        with pytest.raises(ValueError):
            CustodyEvent(sequence=1, actor="  ", action="registered", digest=DIGEST)
        with pytest.raises(ValueError):
            CustodyEvent(sequence=1, actor="a", action="registered", digest="xyz")
        with pytest.raises(ValueError):
            CustodyEvent(sequence=1, actor="a", action="registered", digest=DIGEST, note="x" * 5000)
        with pytest.raises(ValueError):
            CustodyEvent(
                sequence=1,
                actor="a",
                action="registered",
                digest=DIGEST,
                note="bell\x07",
            )
        with pytest.raises(ValueError):
            CustodyEvent(
                sequence=1, actor="a", action="registered", digest=DIGEST, previous="short"
            )

    def test_verification_rejects_bad_counts(self) -> None:
        ok = CustodyVerification(ok=True, checked=3, head="f" * 64)
        assert not ok.is_broken
        assert ok.as_dict()["checked"] == 3
        broken = CustodyVerification(ok=False, checked=1, broken_at=2, reason="mismatch")
        assert broken.is_broken
        with pytest.raises(ValueError):
            CustodyVerification(ok=True, checked=-1)
        with pytest.raises(ValueError):
            CustodyVerification(ok=False, checked=0, broken_at=0)


class TestBundleItem:
    def test_normalization(self) -> None:
        item = BundleItem(name="  capture.pcap  ", digest=DIGEST.upper(), size=10, kind="text")
        assert item.name == "capture.pcap"
        assert item.digest == DIGEST
        assert item.kind is EvidenceKind.TEXT
        assert item.short_digest == DIGEST[:12]
        assert item.as_dict()["kind"] == "text"

    def test_comparisons(self) -> None:
        base = make_item(size=4)
        same = make_item(size=4)
        other = make_item(name="other.bin", size=5)
        assert base.same_content(same)
        assert not base.same_content(other)
        assert base.changed_fields(other) == ("size",)
        assert base.changed_fields(
            BundleItem(name=base.name, digest="b" * 64, size=4, kind=EvidenceKind.PNG)
        ) == ("digest", "kind")

    def test_validation_and_decoding(self) -> None:
        with pytest.raises(ValueError):
            BundleItem(name="", digest=DIGEST, size=1)
        with pytest.raises(ValueError):
            BundleItem(name="bad name!", digest=DIGEST, size=1)
        with pytest.raises(ValueError):
            BundleItem(name="ok", digest="xyz", size=1)
        with pytest.raises(ValueError):
            BundleItem(name="ok", digest=DIGEST, size=-1)
        with pytest.raises(ValueError):
            BundleItem(name="ok", digest=DIGEST, size=1, kind="nope")
        decoded = BundleItem.from_dict(
            {"name": "a.bin", "digest": DIGEST, "size": 2, "kind": "elf"}
        )
        assert decoded.kind is EvidenceKind.ELF
        with pytest.raises(ValueError, match="missing field"):
            BundleItem.from_dict({"name": "a.bin"})


class TestEvidenceBundle:
    def test_sorting_lookup_and_stats(self) -> None:
        bundle = EvidenceBundle(
            name="case-1",
            items=(make_item("b.bin", size=2), make_item("a.bin", size=3)),
        )
        assert bundle.names == ("a.bin", "b.bin")
        assert bundle.count == 2
        assert bundle.total_size == 5
        assert bundle.item("a.bin") is not None
        assert bundle.item("zzz") is None
        assert bundle.require("a.bin").size == 3
        with pytest.raises(KeyError):
            bundle.require("zzz")
        assert bundle.kind_counts() == {"unknown": 2}
        assert not bundle.is_empty

    def test_manifest_digest_is_content_addressed(self) -> None:
        items = (make_item("a.bin", size=1),)
        first = EvidenceBundle(name="one", items=items)
        renamed = EvidenceBundle(name="two", items=items)
        changed = EvidenceBundle(name="one", items=(make_item("a.bin", digest="b" * 64, size=1),))
        assert first.manifest_digest == renamed.manifest_digest
        assert first.manifest_digest != changed.manifest_digest
        assert first.manifest()["schema"] == 1
        assert first.as_dict()["name"] == "one"

    def test_mutation_helpers(self) -> None:
        bundle = EvidenceBundle(name="case", items=(make_item("a.bin"),))
        updated = bundle.with_item(make_item("b.bin"))
        assert updated.names == ("a.bin", "b.bin")
        replaced = updated.with_item(make_item("a.bin", size=99))
        assert replaced.require("a.bin").size == 99
        assert replaced.without(["b.bin"]).names == ("a.bin",)
        assert replaced.renamed("other").name == "other"
        assert replaced.renamed("other").items == replaced.items

    def test_validation_and_round_trip(self) -> None:
        with pytest.raises(ValueError):
            EvidenceBundle(name="")
        with pytest.raises(ValueError):
            EvidenceBundle(name="x", items=(make_item("dup"), make_item("dup")))
        bundle = EvidenceBundle(name="case", items=(make_item("a.bin", size=4),))
        decoded = EvidenceBundle.from_dict(bundle.as_dict())
        assert decoded == bundle
        with pytest.raises(ValueError):
            EvidenceBundle.from_dict({"name": "x", "items": "nope"})
        empty = EvidenceBundle(name="empty")
        assert empty.is_empty
        assert empty.total_size == 0


class TestBundleDiff:
    def test_counts_and_names(self) -> None:
        before_item = make_item("gone.bin", size=1)
        changed_before = make_item("changed.bin", size=3)
        changed_after = make_item("changed.bin", size=4)
        added = make_item("new.bin", size=5)
        diff = BundleDiff(
            added=(added,),
            removed=(before_item,),
            changed=(ItemChange(name="changed.bin", before=changed_before, after=changed_after),),
        )
        assert diff.total == 3
        assert diff.counts() == {"added": 1, "removed": 1, "changed": 1}
        assert diff.names() == ("changed.bin", "gone.bin", "new.bin")
        assert not diff.is_empty
        assert diff.as_dict()["counts"] == {"added": 1, "removed": 1, "changed": 1}
        assert BundleDiff().is_empty

    def test_change_fields(self) -> None:
        change = ItemChange(
            name="a.bin", before=make_item("a.bin", size=1), after=make_item("a.bin", size=2)
        )
        assert change.changed_fields == ("size",)
        assert change.as_dict()["fields"] == ["size"]
        with pytest.raises(ValueError):
            ItemChange(name="a", before=make_item("a"), after=make_item("b"))


class TestSecretRules:
    def test_matching_and_redaction(self) -> None:
        rule = SecretRule(name="key", pattern=r"AKIA[0-9A-Z]{4}", replacement="[key]")
        text = "id=AKIAB12C next"
        assert rule.matches(text) == ((3, 11),)
        assert rule.redact(text) == "id=[key] next"
        assert rule.as_dict()["name"] == "key"

    def test_default_rules_cover_common_secrets(self) -> None:
        names = {rule.name for rule in DEFAULT_SECRET_RULES}
        assert {"aws_access_key", "bearer_token", "jwt", "private_key"} <= names

    def test_validation(self) -> None:
        with pytest.raises(ValueError):
            SecretRule(name="Bad Name", pattern="x")
        with pytest.raises(ValueError):
            SecretRule(name="ok", pattern="")
        with pytest.raises(ValueError):
            SecretRule(name="ok", pattern="(")
        with pytest.raises(ValueError):
            SecretRule(name="ok", pattern="x", replacement="")

    def test_redaction_hit(self) -> None:
        hit = RedactionHit(rule="jwt", start=3, end=10, preview="eyJ...")
        assert hit.length == 7
        assert hit.as_dict()["rule"] == "jwt"
        with pytest.raises(ValueError):
            RedactionHit(rule="", start=0, end=1, preview="x")
        with pytest.raises(ValueError):
            RedactionHit(rule="r", start=4, end=1, preview="x")


class TestEvidenceInspection:
    def test_summary(self) -> None:
        digests = DigestSet(sha256=SHA256_ABC, sha1=SHA1_ABC, md5=MD5_ABC, size=3)
        inspection = EvidenceInspection(
            name="sample",
            size=3,
            magic=MagicMatch(kind="text", signature="text"),
            digests=digests,
            entropy=EntropyReport(size=3, overall=1.5),
            strings=(StringHit(offset=0, text="abc"),),
            preview="abc",
            redactions=(RedactionHit(rule="r", start=0, end=1, preview="a"),),
        )
        assert inspection.kind is EvidenceKind.TEXT
        assert inspection.string_count == 1
        assert inspection.redaction_count == 1
        summary = inspection.summary()
        assert summary["sha256"] == SHA256_ABC
        assert summary["strings"] == 1
        assert inspection.as_dict()["summary"] == summary
        with pytest.raises(ValueError):
            EvidenceInspection(
                name="x",
                size=-1,
                magic=MagicMatch(kind="text", signature="text"),
                digests=digests,
                entropy=EntropyReport(size=0, overall=0.0),
            )


class TestImmutability:
    def test_models_are_frozen(self) -> None:
        item = make_item()
        with pytest.raises(FrozenInstanceError):
            item.name = "other"  # type: ignore[misc]
        window = ByteRange()
        with pytest.raises(FrozenInstanceError):
            window.offset = 2  # type: ignore[misc]
