"""Atomic filesystem primitives and the vault write-ahead journal.

The storage engine never writes a vault object in place.  It writes into a
temporary file in the destination directory, flushes and fsyncs the contents,
and then atomically replaces the target with :func:`os.replace`.  Mutating
operations are serialized with an exclusive lock file created using
``O_CREAT | O_EXCL``.

The journal is an append-only sequence of canonical JSON lines.  It is used for
diagnostics and crash recovery; the authoritative state always lives in the
object and metadata files.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

from .checksum import digest_bytes
from .codec import canonical_json
from .types import JournalEntry, ensure_tick, normalize_path


class AtomicError(RuntimeError):
    """Raised when an atomic write or journal operation fails."""


class LockError(AtomicError):
    """Raised when an exclusive lock cannot be acquired."""


class AtomicWriter:
    """Write a file through a temporary sibling and atomic replacement."""

    def __init__(self, target: str | Path, mode: str = "wb") -> None:
        if mode not in {"wb", "w"}:
            raise AtomicError(f"unsupported atomic writer mode: {mode!r}")
        self.target = Path(target)
        self.mode = mode
        self._handle: Any = None
        self._temp_path: Path | None = None
        self._closed = False
        self._committed = False

    def __enter__(self) -> AtomicWriter:
        self.target.parent.mkdir(parents=True, exist_ok=True)
        temp_name = f".{self.target.name}.tmp-{os.getpid()}-{id(self):x}"
        self._temp_path = self.target.parent / temp_name
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        fd = os.open(self._temp_path, flags, 0o644)
        self._handle = os.fdopen(fd, self.mode)
        return self

    def write(self, data: Any) -> int:
        """Write data to the temporary file."""

        if self._handle is None or self._closed:
            raise AtomicError("atomic writer is not open")
        written = self._handle.write(data)
        if not isinstance(written, int):
            raise AtomicError("atomic writer did not return a byte count")
        return written

    def writelines(self, lines: Any) -> None:
        """Write several chunks to the temporary file."""

        if self._handle is None or self._closed:
            raise AtomicError("atomic writer is not open")
        self._handle.writelines(lines)

    def flush(self) -> None:
        """Flush userspace buffers and fsync the temporary file."""

        if self._handle is None or self._closed:
            raise AtomicError("atomic writer is not open")
        self._handle.flush()
        os.fsync(self._handle.fileno())

    def commit(self) -> Path:
        """Close the temporary file and atomically replace the target."""

        if self._handle is None or self._temp_path is None:
            raise AtomicError("atomic writer not initialized")
        if self._closed:
            if self._committed:
                return self.target
            raise AtomicError("atomic writer was already closed")
        self.flush()
        self._handle.close()
        self._closed = True
        os.replace(self._temp_path, self.target)
        fsync_directory(self.target.parent)
        self._committed = True
        return self.target

    def abort(self) -> None:
        """Close and remove the temporary file without touching the target."""

        if self._handle is not None and not self._closed:
            self._handle.close()
            self._closed = True
        if self._temp_path is not None:
            with suppress(FileNotFoundError):
                self._temp_path.unlink()

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if exc_type is None:
            self.commit()
        else:
            self.abort()

    @property
    def temp_path(self) -> Path | None:
        """Return the temporary path while the writer is active."""

        return self._temp_path


def fsync_directory(path: str | Path) -> None:
    """Best-effort fsync of a directory entry on platforms that support it."""

    directory = Path(path)
    try:
        fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        return
    finally:
        os.close(fd)


def write_bytes_atomic(path: str | Path, data: bytes) -> Path:
    """Atomically write bytes to ``path``."""

    target = Path(path)
    with AtomicWriter(target, "wb") as writer:
        writer.write(bytes(data))
    return target


def write_text_atomic(
    path: str | Path,
    text: str,
    encoding: str = "utf-8",
    *,
    newline: str | None = None,
) -> Path:
    """Atomically write text to ``path``."""

    if newline is not None:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if newline != "\n":
            text = text.replace("\n", newline)
    target = Path(path)
    with AtomicWriter(target, "wb") as writer:
        writer.write(text.encode(encoding))
    return target


def write_json_atomic(path: str | Path, data: Any, *, newline: bool = True) -> Path:
    """Atomically write canonical JSON to ``path``."""

    suffix = "\n" if newline else ""
    return write_text_atomic(path, canonical_json(data) + suffix)


def read_bytes(path: str | Path) -> bytes:
    """Read bytes from ``path`` with a consistent error type."""

    target = Path(path)
    try:
        return target.read_bytes()
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise AtomicError(f"failed to read bytes from {target}: {exc}") from exc


def read_text(path: str | Path, encoding: str = "utf-8") -> str:
    """Read text from ``path`` with a consistent error type."""

    target = Path(path)
    try:
        return target.read_text(encoding=encoding)
    except FileNotFoundError:
        raise
    except (OSError, UnicodeDecodeError) as exc:
        raise AtomicError(f"failed to read text from {target}: {exc}") from exc


def read_json(path: str | Path) -> Any:
    """Read and parse JSON from ``path``."""

    target = Path(path)
    raw = read_text(target)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise AtomicError(f"invalid json in {target}: {exc}") from exc


def read_json_object(path: str | Path, *, label: str = "json document") -> dict[str, Any]:
    """Read JSON and require the top-level value to be an object."""

    value = read_json(path)
    if not isinstance(value, dict):
        raise AtomicError(f"{label} must be a JSON object: {path}")
    return value


def _read_lock_owner(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except (FileNotFoundError, OSError, UnicodeDecodeError):
        return ""


def is_stale_lock(lock_path: str | Path, stale_after_seconds: float | None) -> bool:
    """Return whether a lock file is older than the configured threshold."""

    if stale_after_seconds is None:
        return False
    path = Path(lock_path)
    try:
        stat = path.stat()
    except FileNotFoundError:
        return True
    age = time.time() - stat.st_mtime
    return age >= stale_after_seconds


@contextmanager
def exclusive_lock(
    lock_path: str | Path,
    *,
    timeout: float = 10.0,
    poll_interval: float = 0.02,
    stale_after_seconds: float | None = 30.0,
    owner: str = "",
) -> Iterator[Path]:
    """Acquire an exclusive lock file for the duration of a context.

    The lock is created with ``O_CREAT | O_EXCL``.  When the file already
    exists the caller waits up to ``timeout`` seconds, polling at
    ``poll_interval``.  Locks older than ``stale_after_seconds`` are removed
    automatically; pass ``None`` to disable stale recovery.
    """

    if timeout < 0:
        raise ValueError("timeout must be non-negative")
    if poll_interval <= 0:
        raise ValueError("poll_interval must be positive")
    path = Path(lock_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    token = f"{os.getpid()}:{id(path):x}:{time.monotonic_ns()}"
    if owner:
        token = f"{token}:{owner}"
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    deadline = time.monotonic() + timeout
    acquired = False
    while True:
        try:
            fd = os.open(str(path), flags, 0o644)
            acquired = True
            break
        except FileExistsError:
            if is_stale_lock(path, stale_after_seconds):
                with suppress(FileNotFoundError):
                    path.unlink()
                continue
            if time.monotonic() >= deadline:
                current = _read_lock_owner(path)
                raise LockError(
                    f"lock already held: {path} ({current or 'unknown owner'})"
                ) from None
            time.sleep(poll_interval)
        except OSError as exc:
            raise LockError(f"failed to create lock {path}: {exc}") from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        yield path
    finally:
        if acquired:
            current = _read_lock_owner(path)
            if current == token:
                with suppress(FileNotFoundError):
                    path.unlink()


def lock_info(lock_path: str | Path) -> dict[str, Any]:
    """Return diagnostic information about a lock file."""

    path = Path(lock_path)
    try:
        stat = path.stat()
    except FileNotFoundError:
        return {"exists": False, "owner": "", "age_seconds": 0.0, "size": 0}
    return {
        "exists": True,
        "owner": _read_lock_owner(path),
        "age_seconds": max(0.0, time.time() - stat.st_mtime),
        "size": stat.st_size,
    }


def append_journal(path: str | Path, entry: JournalEntry) -> Path:
    """Append one journal entry and fsync it before returning."""

    if not isinstance(entry, JournalEntry):
        raise TypeError("entry must be a JournalEntry")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    line = canonical_json(entry.as_dict()) + "\n"
    with target.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())
    return target


def _journal_entry_from_payload(payload: dict[str, Any]) -> JournalEntry:
    try:
        sequence = payload["sequence"]
        action = payload["action"]
        path = payload["path"]
        checksum = payload["checksum"]
        tick = payload["tick"]
    except KeyError as exc:
        raise AtomicError(f"journal entry missing key: {exc.args[0]}") from exc
    if not isinstance(sequence, int) or isinstance(sequence, bool):
        raise AtomicError("journal sequence must be int")
    if not isinstance(action, str):
        raise AtomicError("journal action must be str")
    if not isinstance(path, str):
        raise AtomicError("journal path must be str")
    if not isinstance(checksum, str):
        raise AtomicError("journal checksum must be str")
    if not isinstance(tick, int) or isinstance(tick, bool):
        raise AtomicError("journal tick must be int")
    try:
        return JournalEntry(
            sequence=sequence,
            action=action,
            path=normalize_path(path),
            checksum=checksum,
            tick=ensure_tick(tick, "tick"),
        )
    except (TypeError, ValueError) as exc:
        raise AtomicError(str(exc)) from exc


def parse_journal_line(line: str, *, line_number: int = 0) -> JournalEntry | None:
    """Parse a single journal line, returning ``None`` for blank lines."""

    if not line.strip():
        return None
    try:
        payload = json.loads(line)
    except json.JSONDecodeError as exc:
        location = f" line {line_number}" if line_number else ""
        raise AtomicError(f"invalid journal{location}: {exc}") from exc
    if not isinstance(payload, dict):
        raise AtomicError("journal entry must be a JSON object")
    return _journal_entry_from_payload(payload)


def journal_entry_from_dict(payload: dict[str, Any]) -> JournalEntry:
    """Build a journal entry from a serialized mapping."""

    return _journal_entry_from_payload(payload)


def read_journal(path: str | Path, *, strict: bool = True) -> list[JournalEntry]:
    """Read all journal entries from ``path``.

    When ``strict`` is false, malformed lines are skipped instead of raising.
    Blank lines are always ignored.
    """

    target = Path(path)
    if not target.exists():
        return []
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise AtomicError(f"failed to read journal {target}: {exc}") from exc
    entries: list[JournalEntry] = []
    for index, line in enumerate(lines, start=1):
        try:
            entry = parse_journal_line(line, line_number=index)
        except AtomicError:
            if strict:
                raise
            continue
        if entry is not None:
            entries.append(entry)
    return entries


def recover_journal(path: str | Path, *, strict: bool = False) -> list[JournalEntry]:
    """Return journal entries sorted and de-duplicated by sequence number."""

    entries = read_journal(path, strict=strict)
    by_sequence: dict[int, JournalEntry] = {}
    for entry in entries:
        current = by_sequence.get(entry.sequence)
        if current is None or entry.tick >= current.tick:
            by_sequence[entry.sequence] = entry
    return [by_sequence[sequence] for sequence in sorted(by_sequence)]


def journal_checksum(entry: JournalEntry) -> str:
    """Return a content checksum for a journal entry."""

    return digest_bytes(canonical_json(entry.as_dict()).encode("utf-8"))


def next_journal_sequence(path: str | Path) -> int:
    """Return the next sequence number to use for a journal."""

    entries = read_journal(path, strict=False)
    if not entries:
        return 1
    return max(entry.sequence for entry in entries) + 1


def rewrite_journal(path: str | Path, entries: list[JournalEntry]) -> Path:
    """Atomically replace a journal with ``entries``."""

    ordered = sorted(entries, key=lambda entry: entry.sequence)
    content = "".join(canonical_json(entry.as_dict()) + "\n" for entry in ordered)
    return write_text_atomic(path, content)


def compact_journal(path: str | Path, *, keep_last: int = 1000) -> list[JournalEntry]:
    """Keep only the newest ``keep_last`` journal entries."""

    if keep_last < 0:
        raise ValueError("keep_last must be non-negative")
    entries = recover_journal(path)
    if keep_last == 0:
        retained: list[JournalEntry] = []
    else:
        retained = entries[-keep_last:]
    rewrite_journal(path, retained)
    return retained


def journal_size(path: str | Path) -> int:
    """Return the journal file size in bytes."""

    target = Path(path)
    try:
        return target.stat().st_size
    except FileNotFoundError:
        return 0


def ensure_directory(path: str | Path) -> Path:
    """Create a directory tree and return the directory path."""

    directory = Path(path)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def remove_file(path: str | Path) -> bool:
    """Remove a file, returning whether it existed."""

    target = Path(path)
    try:
        target.unlink()
    except FileNotFoundError:
        return False
    return True


def remove_tree(path: str | Path) -> int:
    """Remove a directory tree and return the number of files removed."""

    import shutil

    root = Path(path)
    if not root.exists():
        return 0
    removed = 0
    for child in root.rglob("*"):
        if child.is_file() or child.is_symlink():
            removed += 1
    shutil.rmtree(root)
    return removed


def file_size(path: str | Path) -> int:
    """Return the size of a regular file, or zero when it is missing."""

    target = Path(path)
    try:
        if target.is_file():
            return target.stat().st_size
    except OSError:
        return 0
    return 0
