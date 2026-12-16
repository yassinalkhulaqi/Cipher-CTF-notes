from __future__ import annotations

from pathlib import Path

from redscribe.v6.vault.checksum import digest_bytes
from redscribe.v6.vault.integrity import IntegrityScanner, ScanTarget


def test_scan_missing_and_corrupt(tmp_path: Path) -> None:
    good = tmp_path / "objects" / "a.json"
    good.parent.mkdir(parents=True)
    data = b"hello"
    good.write_bytes(data)
    target_good = ScanTarget("objects/a.json", digest_bytes(data), len(data))
    target_missing = ScanTarget("objects/missing.json", "abc", 1)
    bad = tmp_path / "objects" / "bad.json"
    bad.write_bytes(b"tampered")
    target_bad = ScanTarget("objects/bad.json", digest_bytes(b"original"), len(b"original"))

    scanner = IntegrityScanner(tmp_path)
    report = scanner.scan([target_good, target_missing, target_bad])
    assert not report.healthy
    codes = {issue.code for issue in report.issues}
    assert "missing" in codes
    assert "checksum_mismatch" in codes or "size_mismatch" in codes
    assert "objects/missing.json" in scanner.missing([target_good, target_missing])
    assert scanner.corrupt([target_good, target_bad])


def test_orphans_repair_plan_and_repair(tmp_path: Path) -> None:
    obj = tmp_path / "objects"
    obj.mkdir()
    p = obj / "keep.json"
    p.write_bytes(b"ok")
    orphan = obj / "orphan.json"
    orphan.write_bytes(b"orphan")
    target = ScanTarget("objects/keep.json", digest_bytes(b"ok"), 2)
    scanner = IntegrityScanner(tmp_path)
    orphans = scanner.orphans([target])
    assert "objects/orphan.json" in orphans

    bad = obj / "bad.json"
    bad.write_bytes(b"bad")
    bad_target = ScanTarget("objects/bad.json", digest_bytes(b"good"), 4)
    plan = scanner.repair_plan([bad_target])
    assert plan
    assert plan[0]["action"] == "quarantine"
    repaired = scanner.repair([bad_target])
    assert "objects/bad.json" in repaired.repaired
    assert (tmp_path / "quarantine" / "objects" / "bad.json").exists()
