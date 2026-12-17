# v6 security & privacy — Python backend

This document covers the Python half of the `dev/v6-15-security-privacy`
branch. It owns `src/redscribe/v6/security/` and `tests/v6_security/`. The
TypeScript half lives in `frontend/src/features/v6-security-privacy/` and is
documented in `security-privacy-frontend.md`.

The layer is an **educational privacy toolbox**: it shows how passphrase
wrapping, sealed envelopes, key rotation, single-use recovery codes, secret
scanning, redaction and capability-gated privacy modes fit together using only
the Python standard library. It is not a production KMS.

## Scope and ground rules

- Python 3.10+, standard library only. No network calls, no telemetry, no
  external crypto packages.
- Every public model is a frozen slotted dataclass. Mutable collaborators
  (`SecretStore`, `AuditLog`) are documented classes that never store
  plaintext secrets or passphrases.
- No wall-clock time and no random identifiers in stored data: a single
  monotonic integer sequence orders slots, records, recovery codes and audit
  entries. Entropy comes from an injectable `ByteSource`, so tests and demos
  are reproducible.
- Canonical JSON (`sort_keys=True`, compact separators) backs every checksum,
  digest and snapshot.
- Validators return structured `ValidationIssue` values instead of raising
  from deep helpers.
- Nothing logs a secret. Previews are produced by `maskSecret`-style masking,
  and audit details are scanned for secrets before they are accepted.

## Crypto disclaimer

`crypto.py` composes `hashlib.pbkdf2_hmac`, `hmac` and `secrets`. The
construction is PBKDF2-HMAC-SHA256 for key derivation, an HMAC-SHA256
counter-mode XOR keystream for encryption, and HMAC-SHA256 encrypt-then-MAC for
authentication. It is a **demo construction**:

- PBKDF2 is not memory-hard; Argon2id is the modern default for passphrases.
- The scheme is not an audited AEAD and offers no key commitment.
- Python cannot guarantee that plaintext or key bytes are erased from memory.

Use a vetted AEAD (AES-GCM, ChaCha20-Poly1305) from a maintained library for
real systems.

## Module map

### `errors.py`

`SecurityError` is the base and carries `code` plus a secret-free `details`
mapping. Subclasses: `PassphraseError`, `WeakPassphraseError`,
`EnvelopeIntegrityError`, `UnsupportedEnvelopeError`, `PrivacyLockedError`,
`CapabilityDeniedError`, `RecoveryCodeError`, `KeyringError`,
`RecordNotFoundError`, `ConflictError`, `StorageIntegrityError`.

### `types.py`

Closed vocabularies and value objects:

- `PrivacyMode`: `normal`, `redacted`, `locked`.
- `PrivacyCapability`: `secret.read`, `secret.write`, `secret.list`, `scan`,
  `redact`, `key.rotate`, `recovery.manage`, `mode.change`, `audit.view`,
  `export`.
- `SecretKind`: `api_key`, `private_key`, `jwt`, `password`, `token`,
  `recovery_code`, `high_entropy`, `generic`.
- `Confidence`: `low`, `medium`, `high`, ordered by `rank`.
- `AuditKind`: fourteen dotted event names (`mode.changed`, `scan.run`, ...).
- `RecoveryStatus`: `consumed`, `unknown`, `already_used`.

Models: `SealedEnvelope` (versioned header, salt, nonce, ciphertext, tag),
`DataKey` (material excluded from `repr` and `as_dict`), `KeySlot`,
`KeySlotSummary`, `SealedRecord`, `SealedRecordSummary`, `RecoveryRecord`,
`RecoverySummary`, `RecoveryIssue`, `RecoveryOutcome`, `ScanFinding`,
`ScanSummary`, `ScanResult`, `RedactionSpan`, `RedactionResult`,
`PrivacyPolicy`, `PrivacyState`, `SecretAccess`, `RotationResult` and
`PrivacyPosture`.

Helpers: `mask_secret`, `group_recovery_code`, `normalize_recovery_code`,
`redact_recovery_code`, `encode_bytes`/`decode_bytes` (strict unpadded
base64url), `fingerprint`, `canonical_digest`, `severity_for_confidence`,
`highest_confidence`, `count_by`, `line_of`.

Wire envelope form (canonical JSON, short keys):

```json
{"alg":"hmac-sha256-ctr","ct":"<b64url>","i":120000,
 "kdf":"pbkdf2-hmac-sha256","nonce":"<b64url>","salt":"<b64url>",
 "tag":"<b64url>","v":1}
```

### `crypto.py`

- `ByteSource` protocol with `SecretsSource` (production) and
  `DeterministicByteSource` (tests/docs).
- `passphrase_bytes` (UTF-8, 12–256 bytes), `derive_key` (PBKDF2-HMAC-SHA256,
  32-byte output), `keystream` (HMAC counter mode, domain-separated),
  `xor_bytes`.
- `seal(secret, plaintext, salt=..., nonce=..., iterations=...)` and
  `open_sealed(secret, envelope)`. The MAC covers the header, salt, nonce and
  ciphertext; tampering raises `EnvelopeIntegrityError`.
- `uniform_symbols` performs rejection sampling so recovery code symbols are
  unbiased, `generate_recovery_code` groups them, and `digest_code` hashes a
  normalized code with an optional pepper.

### `scanning.py`

`DetectionRule(id, kind, pattern, confidence, secret_group, replacement)`
compiles and validates its regex once. `DEFAULT_RULES` covers AWS keys, GitHub
and Slack tokens, Stripe keys, PEM private keys, JWTs, password assignments,
generic API keys, bearer tokens and grouped recovery codes.
`scan_secrets` resolves overlaps by confidence, then span length, then rule id,
and returns findings in document order. `shannon_entropy`,
`looks_high_entropy` and `high_entropy_candidates` add a conservative entropy
heuristic. `summarize_findings`, `contains_secret` and `redact_preview` round
out the module.

### `redaction.py`

`RedactionRule(id, pattern, replacement, group)` plus `RedactionPolicy` and
`DEFAULT_REDACTION_RULES`. `redact_text` returns a `RedactionResult` carrying
the rewritten text, one `RedactionSpan` per replacement and per-rule counts;
overlaps resolve leftmost-first with declaration order as the tie-breaker.
`redact_value`/`redact_fields` walk nested JSON-like structures and
`make_preview` produces a truncated, log-safe `RedactionPreview`.

### `audit.py`

`AuditEntry` is a frozen hash-chain link: its SHA-256 checksum covers the
sequence, kind, subject, details, severity and the previous checksum.
`AuditLog.append` allocates the next sequence, `verify_chain` checks
contiguity, linkage and per-entry checksums, and `digest` returns counts plus
the chain head. `normalize_details` rejects nested values, oversized strings,
sensitive key names and anything the scanner considers a secret.

### `validation.py`

Structured validators for passphrases (length, common-list, distinct
characters, digit-only, score), wire envelopes, secret names and values, seal
and open payloads, rotation (distinct passphrases), mode changes, scan and
redact requests, recovery issue/consume payloads, detection and redaction
rule definitions, and audit queries. The module also exposes
`passphrase_score`, `passphrase_notes`, `issues_at`, `first_code` and
`summarize_report`.

### `storage.py`

`SecretStore` keeps key slots, sealed records, hashed recovery codes and the
`AuditLog`. `SequenceAllocator` and `IdAllocator` provide deterministic
monotonic identifiers (`ks-000001`, `sec-000001`, `rc-000001`, `dk-000001`).
`put_record` keeps record names unique and bumps the revision on rewrite.
`consume_recovery` marks a code consumed exactly once. `integrity_check`
verifies slot generation continuity, a single active slot per data key, record
references, unique names and digests, sequence drift and the audit chain.
`snapshot`/`restore` round-trip the store with a checksum over canonical JSON;
the snapshot holds only sealed envelopes, digests and counters.

### `service.py`

`SecurityService` is the facade:

- `create_keyring(passphrase)` generates a data key and wraps it under the
  passphrase-derived key.
- `seal_secret`, `open_secret`, `records`, `record_by_name`.
- `rotate_keyring(old, new)` re-wraps the data key under a new passphrase and
  salt, retires the old slot, and verifies that every record envelope digest is
  unchanged. Payloads are never rewritten.
- `issue_recovery_codes(count)` returns plaintext codes exactly once; only
  peppered digests are stored. `consume_recovery_code` reports `consumed`,
  `already_used` or `unknown`. `verify_recovery_code` checks without consuming.
- `set_mode(mode, reason="", proof=None)` applies the policy. Leaving `locked`
  requires a passphrase that unwraps the active slot or an unused recovery
  code; the proof never consumes the code.
- `scan_text`, `redact_text`, `preview`, `posture`, `audit_entries`,
  `audit_digest`, `verify_integrity`, `snapshot`, `restore`, `reset`,
  `describe`.

Privacy gating: in `redacted` mode `open_secret` returns the fixed marker
`[redacted]` without decrypting; in `locked` mode it raises
`PrivacyLockedError` and records `secret.denied` in the audit log.

### `api.py`

`SecurityApi` mirrors the foundation router. Routes:

| Route | Purpose |
| --- | --- |
| `security.describe` | policy, rules and store description |
| `security.posture` | posture and counts |
| `security.mode` / `security.mode.set` | read/change mode |
| `security.keyring.create` / `.rotate` | keyring lifecycle |
| `security.secret.seal` / `.open` / `.list` | sealed records |
| `security.recovery.issue` / `.consume` / `.list` | recovery codes |
| `security.scan` / `security.redact` | scanning and redaction |
| `security.audit.query` | audit entries plus digest |
| `security.integrity` / `security.validate` | verification |
| `security.snapshot` / `security.snapshot.restore` | export/import |

Replies reuse the foundation `ApiReply`, `ApiMeta`, `ApiEnvelope` and
`ApiError`. Error mapping: `403` for locked/denied, `400` for weak or malformed
input, `409` for conflicts, integrity failures and consumed codes, `404` for
unknown records, `422` for snapshot corruption. Request ids are monotonic
(`sec-000001`).

### `cli.py`

`SecurityCli` / `run_cli` expose `posture`, `describe`, `mode [get|set|unlock]`,
`scan`, `redact`, `audit`, `integrity`, `secrets`, `recovery` and `help`.
Passphrases, recovery codes and text to scan are read from **stdin**, never
from argv. Exit codes: `0` ok, `1` failed, `2` usage.

## Invariants

1. No model, audit entry or snapshot contains a passphrase, data key or
   recovery code in plaintext.
2. `SealedEnvelope` decoding is strict: unknown keys, wrong lengths and
   unsupported versions are rejected.
3. Envelope authentication runs before decryption; a modified header, salt,
   nonce, ciphertext or tag raises `EnvelopeIntegrityError`.
4. Rotation changes only the wrapping envelope. Record envelope digests are
   compared before and after.
5. Recovery codes are stored as salted/peppered digests and consumed once.
6. The audit chain is append-only and verifiable; entries cannot carry secrets.
7. Sequences are monotonic integers; snapshots round-trip deterministically.
8. Privacy mode determines the capability set, and locked mode denies every
   operation except mode changes and audit access.

## Usage

```python
from redscribe.v6.security import PrivacyMode, SecurityService

service = SecurityService()
service.create_keyring("correct horse battery staple!")
record = service.seal_secret(
    "correct horse battery staple!", "aws-access-key", "AKIAIOSFODNN7EXAMPLE"
)
print(service.open_secret("correct horse battery staple!", record.id).value)

service.rotate_keyring("correct horse battery staple!", "a brand new passphrase 42!")
issued = service.issue_recovery_codes(5)  # show once, store nothing
service.consume_recovery_code(issued.codes[0])

scan = service.scan_text("token ghp_...")
print(scan.summary.as_dict(), scan.redacted_preview)

service.set_mode(PrivacyMode.LOCKED)
service.set_mode(PrivacyMode.NORMAL, proof="a brand new passphrase 42!")
```

API facade:

```python
from redscribe.v6.security import SecurityApi

api = SecurityApi(service)
reply = api.scan("password=hunter2hunter2")
assert reply.ok
print(reply.data())
```

## Tests

`tests/v6_security/` contains ten modules (types, crypto, scanning,
redaction, audit, validation, storage, service, api, cli) plus `conftest.py`.
They run with importlib import mode and use `DeterministicByteSource` plus the
minimum KDF work factor for speed. Run them with:

```
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_security/
```
