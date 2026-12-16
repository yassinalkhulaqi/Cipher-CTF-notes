# RedScribe v6 — Evidence lab (backend)

This document describes the Python half of the `dev/v6-05-evidence-lab`
branch. It owns the package `src/redscribe/v6/evidence_lab/` and the test
package `tests/v6_evidence_lab/`. The TypeScript client mirrors the enums,
routes and invariants defined here.

## Design rules

- No wall-clock values. Custody sequences, API request ids and bundle ordering
  are monotonic integers or stable sort keys.
- Every public model is a frozen slotted dataclass. Raw evidence bytes are
  never embedded in custody or bundle models — only SHA-256 digests.
- JSON is always encoded with sorted keys and compact separators, so a
  manifest digest is reproducible across processes.
- Validators return structured `ValidationIssue` values with stable codes and
  paths instead of raising from deep helpers. The service converts a failed
  report into `EvidenceError`, and the API adapter converts that into an error
  envelope.
- The package is self-contained: it imports only the standard library and its
  own modules, mirroring the other v6 delivery branches.

## Module map

### `types.py`

Vocabulary and immutable value objects:

- `EvidenceKind` (`png`, `jpeg`, `pdf`, `elf`, `pe`, `zip`, `gzip`, `sqlite`,
  `text`, `unknown`) with `label`, `mime` and `is_binary`.
- `CustodyAction` (`registered`, `inspected`, `hashed`, `redacted`, `bundled`,
  `exported`, `verified`, `transferred`, `sealed`).
- `ValidationIssue(code, message, path, severity)`.
- `ByteRange(offset, length)` with `resolve`, `clamped`, `contains`,
  `overlaps`, `slice`, `shifted`.
- `HexRow(offset, data, width)` and `HexDump(rows, total, width, base_offset)`
  with contiguity validation and `render()`.
- `StringHit(offset, text, encoding)`.
- `EntropyWindow(offset, length, entropy)` and `EntropyReport(size, overall,
  window_size, windows)` with `peak_window`, `floor_window`, `buckets`.
- `MagicMatch(kind, signature, offset, description)`.
- `DigestSet(sha256, sha1, md5, size)`.
- `CustodyEvent(sequence, actor, action, digest, note, previous, chain)` and
  `CustodyVerification(ok, checked, broken_at, reason, head)`.
- `BundleItem(name, digest, size, kind)`, `EvidenceBundle(name, items)` with
  `manifest()` / `manifest_digest`, `ItemChange` and `BundleDiff`.
- `SecretRule(name, pattern, replacement)`, `RedactionHit` and
  `EvidenceInspection`.
- Helpers: `canonical_json`, `sha256_hex`, `entropy_label`, `entropy_tone`.

### `validation.py`

`ValidationReport` accumulates issues (`error`, `warning`, `check`, `merge`,
`first_error`, `as_dict`). Validators cover row widths, byte ranges, strings
options, entropy windows, preview limits, digests, actors, notes, custody
actions, evidence kinds, custody events and logs, bundle items/bundles/pairs,
secret rules and the inspect request. Codes are constants (`CODE_INVALID_TYPE`,
`CODE_OUT_OF_RANGE`, `CODE_MISSING_FIELD`, …).

### `service.py`

`EvidenceService` is deterministic and stateless:

- `hex_dump(data, offset, length, width)` renders 16-byte rows by default,
  clamps the window and caps a page at 64 KiB.
- `strings(data, min_length, max_strings, encoding)` extracts printable runs
  with byte offsets (`ascii` or `utf8`).
- `entropy(data, window_size)` returns overall and non-overlapping window
  Shannon entropy.
- `sniff(data, name)` matches the signature table (PNG, JPEG, PDF, ELF, PE,
  ZIP, GZIP, SQLite), falls back to a printable-text heuristic and finally to
  `unknown`.
- `digest(data)` returns MD5/SHA-1/SHA-256 plus size.
- `preview(data, limit)` renders escaped text and redacts secret-looking
  values with `DEFAULT_SECRET_RULES`; `find_secrets` and `redact` expose the
  pieces.
- `inspect(data, options)` aggregates the above into `EvidenceInspection`.
- `make_item`, `build_bundle` and `diff_bundles` implement manifests.

`InspectionOptions` validates every option up front. `EvidenceError` carries
`code`, `message` and `issues`. `encode_source` / `decode_source` move buffers
as `data`, `hex`, `base64` or `text`.

### `storage.py`

- `CustodyLog(events)` is an immutable hash chain. Each event's chain digest is
  `sha256(canonical_json({sequence, actor, action, digest, note, previous}))`.
  `append` returns a new log; `verify()` walks the chain and reports the first
  broken sequence with a reason and the last valid head. The constructor
  enforces contiguous sequences and previous-link agreement, while `verify`
  additionally recomputes every digest. `to_json` / `from_json` round-trip the
  chain and `from_json` refuses a tampered log.
- `EvidenceStore` pairs one custody log with a name-addressed bundle registry:
  `record`, `register`, `bundle`, `bundles`, `verify`, `snapshot`,
  `from_snapshot`.
- Helpers: `custody_from_items`, `bundle_items_by_name`.

### `api.py`

`EvidenceApi.handle(route, payload)` dispatches dotted routes and always
returns an `ApiReply(status, body)`. Success bodies are `ApiEnvelope`
(`{"data": …, "meta": {request_id, route, version, etag}}`); failures are
`{"error": {code, message, details}, "meta": …}`. Request ids are monotonic
(`req-000001`). Routes:

| Route | Purpose |
| --- | --- |
| `evidence.health` | Counts, custody head and verification |
| `evidence.inspect` | Full pipeline (`data`/`hex`/`base64`/`text` source) |
| `evidence.hexdump` | Hex page plus rendered text |
| `evidence.strings` | Printable runs |
| `evidence.entropy` | Overall and windowed entropy |
| `evidence.digest` | MD5/SHA-1/SHA-256 |
| `evidence.sniff` | Signature table |
| `evidence.preview` | Redacted preview |
| `custody.append` | Append an event (201) |
| `custody.log` | Chain plus verification |
| `custody.verify` | Verify the store or a supplied log |
| `bundle.build` | Build and register a bundle (201) |
| `bundle.get` / `bundle.list` | Read registered bundles |
| `bundle.diff` | Diff two bundles by name or inline |
| `evidence.validate` | Validate a domain payload |

Status codes: 200/201 success, 400 bad value, 404 unknown route/bundle, 409
custody integrity, 422 validation, 500 unexpected error (never leaked as a
traceback).

### `cli.py`

`redscribe-evidence FILE --format inspect|hex|strings|entropy|digest|sniff|preview`
renders one buffer from a file or stdin. `render(data, ...)` is pure and
returns text; `main` writes to stdout and returns a stable exit code.

## Invariants

1. `HexDump` rows are contiguous, share the dump width and never exceed
   `total`.
2. Entropy is always in `[0, 8]`; digests are lowercase hex of fixed length.
3. Bundle items are unique and sorted by name; the manifest digest covers
   `{schema, items}` only, so identically named bundles with the same content
   share a digest.
4. Custody events are numbered from 1, link to the previous chain (genesis is
   64 zeros) and are append-only; verification returns the first failure.
5. The API never raises past `handle`: every failure becomes an error
   envelope with a request id.

## Usage

```python
from redscribe.v6.evidence_lab import EvidenceApi, ROUTE_INSPECT, ROUTE_DIGEST

api = EvidenceApi()
reply = api.handle(ROUTE_INSPECT, {"text": "hello evidence", "name": "note.txt"})
assert reply.ok
inspection = reply.data()
print(inspection["summary"]["kind"])  # text

digest = api.handle(ROUTE_DIGEST, {"hex": "616263"})
print(digest.data()["sha256"])
# ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad
```

Custody:

```python
from redscribe.v6.evidence_lab import CustodyLog, sha256_hex

log = CustodyLog.empty().append("analyst", "registered", sha256_hex(b"loot"))
log = log.append("reviewer", "verified", sha256_hex(b"loot"), "spot check")
assert log.verify().ok
assert CustodyLog.from_json(log.to_json()) == log
```

## Testing

`tests/v6_evidence_lab/` covers types, validation, service, storage and API
with importlib import mode and no warnings:

```bash
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_evidence_lab/
```
