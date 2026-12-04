from __future__ import annotations

from pathlib import Path

import pytest

from redscribe.v6.vault.atomic import (
    AtomicError,
    AtomicWriter,
    LockError,
    append_journal,
    exclusive_lock,
    journal_checksum,
    read_journal,
    read_json,
    recover_journal,
    rewrite_journal,
    write_bytes_atomic,
    write_json_atomic,
    write_text_atomic,
)
from redscribe.v6.vault.types import JournalEntry


def test_write_read_json_atomic(tmp_path: Path) -> None:
    p = tmp_path / "data.json"
    write_json_atomic(p, {"a": 1})
    assert read_json(p) == {"a": 1}
    write_text_atomic(tmp_path / "t.txt", "hi")
    assert (tmp_path / "t.txt").read_text(encoding="utf-8") == "hi"
    write_bytes_atomic(tmp_path / "b.bin", b"abc")
    assert (tmp_path / "b.bin").read_bytes() == b"abc"


def test_atomic_writer_commit_and_abort(tmp_path: Path) -> None:
    target = tmp_path / "x.bin"
    with AtomicWriter(target) as writer:
        writer.write(b"ok")
    assert target.read_bytes() == b"ok"

    target2 = tmp_path / "y.bin"
    with pytest.raises(RuntimeError), AtomicWriter(target2):
        raise RuntimeError("boom")
    assert not target2.exists()


def test_exclusive_lock(tmp_path: Path) -> None:
    lock = tmp_path / "lock"
    with exclusive_lock(lock) as p:
        assert p.exists()
        with pytest.raises(LockError), exclusive_lock(lock):
            pass
    assert not lock.exists()


def test_journal_roundtrip_and_recover(tmp_path: Path) -> None:
    p = tmp_path / "journal.log"
    e1 = JournalEntry(1, "put", "objects/a/1.json", "aaa", 1)
    e2 = JournalEntry(2, "put", "objects/a/2.json", "bbb", 2)
    append_journal(p, e2)
    append_journal(p, e1)
    entries = read_journal(p)
    assert len(entries) == 2
    recovered = recover_journal(p)
    assert [e.sequence for e in recovered] == [1, 2]
    rewrite_journal(p, recovered)
    assert [e.sequence for e in read_journal(p)] == [1, 2]
    assert journal_checksum(e1)


def test_read_json_errors(tmp_path: Path) -> None:
    p = tmp_path / "bad.json"
    p.write_text("{", encoding="utf-8")
    with pytest.raises(AtomicError):
        read_json(p)
