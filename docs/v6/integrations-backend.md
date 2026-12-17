# RedScribe v6 — Integrations backend

This document describes the Python half of the `dev/v6-22-integrations`
branch. It owns the package `src/redscribe/v6/integrations/` and the test
package `tests/v6_integrations/`. The JavaScript feature in
`frontend/src/features/v6-integrations/` mirrors the models, codes and routes
defined here.

## Purpose

The integrations framework lets RedScribe describe local tool adapters,
broker their capabilities behind explicit user consent, and hand data to them
through a validated protocol. It is deliberately inert:

- installing an adapter only stores a manifest — no code runs;
- a capability is only usable after a consent record and a grant;
- invocation dispatches to a **pure Python handler** registered in-process;
- input and output are checked against the manifest schemas;
- secret configuration values stay in memory and never enter snapshots or
  audit fields.

There is no subprocess spawning, no network access, no dynamic import and no
`eval`/`exec` anywhere in the package.

## Design rules

- Deterministic by construction: no wall-clock time, no randomness. Identity
  strings (`consent-000001`, `handoff-000012`) come from monotonic integer
  sequences, and audit entries are numbered from one.
- All public models are frozen slotted dataclasses. Collections are returned
  as immutable tuples or fresh dictionaries.
- JSON always uses sorted keys and compact separators (`canonical_json` from
  the foundation), so checksums and snapshots are reproducible.
- Validators report structured `ValidationIssue` values with stable codes and
  dotted paths instead of raising from deep helpers.
- Errors raised by services carry a stable `code` and optional `details`, so
  the API can map them to HTTP statuses without string matching.

## Module map

### types.py

The shared vocabulary and immutable models:

- `AdapterCapability`: `read`, `write`, `export`, `import` (the capability
  allow-list).
- `FieldType`: `string`, `text`, `integer`, `number`, `boolean`, `enum`,
  `secret`, `json`.
- `ConsentDecision`: `granted`, `denied`, `revoked`.
- `AuditAction` and `AuditOutcome`: the audit-log taxonomy.
- `HandoffStatus`: `ok`, `denied`, `invalid_input`, `invalid_output`,
  `failed`, `unknown_adapter`, `unknown_command`, `disabled`.
- `SemanticVersion` and `VersionRange`: strict `major.minor.patch` versions
  and inclusive/exclusive intervals with `contains`, `intersects`, `describe`.
- `SchemaField` / `SchemaSpec`: typed data fields and named schemas.
- `ConfigField`: a configuration field with `required`, `default`, `secret`,
  `choices` and numeric bounds. Secret fields cannot declare a default.
- `AdapterCommand`: one exposed command with optional input/output schemas,
  required capabilities and a handler name.
- `AdapterManifest`: the declarative adapter description. It validates ids,
  names, versions, unique commands/config fields and the least-privilege rule
  that a command may only require capabilities the manifest declares.
- `ConsentRecord`, `GrantRecord`, `CapabilityDecision`: consent and grant
  history.
- `AuditEntry`: an append-only, checksummable audit record.
- `HandoffRequest` / `HandoffResponse`: the request/response envelope.
  Requests render config **keys only** in `as_dict`; responses carry issues,
  an error code and the adapter revision.
- `AdapterInstallation` and `AdapterSummary`: registry metadata and gallery
  cards.

Helpers include `sequence_id`, `parse_capability_set`, `capability_values`,
`redact_value`, `manifest_checksum`, `requires_consent` and the enum name
tables used by the frontend.

### validation.py

Deterministic validators built on `ValidationReport`:

- `validate_manifest_payload` checks the schema of the manifest itself:
  required/unknown keys, ids, versions, capability allow-list, schema
  sections, config fields, commands, protocol range and limits.
- `validate_manifest` checks a constructed model against the protocol range
  and an optional capability allow-list.
- `validate_manifest_roundtrip` combines both, constructing the model only
  when the payload is structurally valid.
- `validate_protocol_compatibility` verifies the manifest's
  `protocol_range` accepts the running protocol.
- `validate_schema_field`, `validate_schema_spec`, `validate_config_field`,
  `validate_command` validate individual pieces (secret fields are rejected
  in output schemas).
- `validate_schema_value` checks a payload against a `SchemaSpec`.
- `validate_config_values`, `resolve_config`, `redact_config`,
  `split_secrets` implement configuration handling: defaults are applied,
  unknown keys are rejected, secret values are separated from persistable
  values.
- `validate_consent_payload`, `validate_grant_payload`,
  `validate_invoke_payload` validate API request bodies.

Stable codes include `invalid_id`, `invalid_version`, `invalid_capability`,
`capability_not_allowed`, `missing_field`, `unknown_field`, `duplicate`,
`too_many`, `out_of_range`, `not_in_choices`, `secret_default`,
`incompatible_version` and `invalid_schema`.

### storage.py

`IntegrationStore` is the deterministic state container:

- manifests, installations, consent records, grants and audit entries;
- monotonic counters for general sequences, consent ids, grant revisions and
  handoff ids;
- an in-memory `_SecretVault` for secret values that is **excluded** from
  snapshots (only secret names are persisted as `secret_refs`);
- `snapshot()` / `restore()` with a canonical-JSON checksum;
- `integrity_check()` which verifies audit and consent sequence continuity,
  dangling grant references, manifest/installation checksum agreement and
  warns when a referenced secret is not loaded.

`StoreError` signals invalid operations; `validate_snapshot`, `encode_snapshot`
and `decode_snapshot` are the snapshot codecs. Digest helpers
(`audit_digest`, `consent_digest`, `grant_map`, `consent_counts`) summarize
state without exposing secrets.

### service.py

The orchestration layer:

- `CapabilityBroker` enforces least privilege against the adapter's declared
  capabilities, records explicit consent (`record_consent`), materializes
  grants (`apply_consent`, `grant`), revokes them (`revoke`, `revoke_all`) and
  answers checks (`check`, `granted`, `pending`, `summary`). A grant is only
  valid while the latest covering consent is granted.
- `AdapterRegistry` installs manifests with validated configuration and
  secrets, tracks revisions on enable/disable/configure, supports uninstall
  and lookup by id or capability (`by_capability`).
- `AdapterRuntime` binds commands to pure handlers and executes the handoff
  protocol: adapter lookup → enabled check → command lookup → capability
  checks → input validation → config resolution → handler call → output
  validation → audit. Failures map to `HandoffStatus` plus a stable error
  code; handler exceptions are captured, never propagated.
- `IntegrationService` is the facade: consent, grant, revoke, invoke,
  snapshot/restore, `health_report()` and `validate()`.
- Example adapters prove the protocol: `markdown-exporter` (read/export),
  `json-transformer` (read/write) and `csv-importer` (read/import), with
  `example_manifests()`, `example_handlers()` and
  `build_example_service()`.

All runtime audit fields pass through `redact_config`, so secret values never
reach the audit log.

### api.py

`IntegrationsApi` exposes 15 typed routes through
`handle(route, payload)` and returns the foundation `ApiReply` with an
`ApiEnvelope` or `ApiError` body:

| Route | Purpose |
| --- | --- |
| `integrations.list` | List installed adapters (filters: enabled, capability) |
| `integrations.get` | Read one adapter with broker state and handlers |
| `integrations.install` | Validate and install a manifest |
| `integrations.uninstall` | Revoke capabilities and remove an adapter |
| `integrations.enable` / `integrations.disable` | Toggle an adapter |
| `integrations.configure` | Patch public config and secrets |
| `integrations.consent` | Record a consent decision and apply grants |
| `integrations.grant` / `integrations.revoke` | Manage one capability |
| `integrations.invoke` | Run the handoff protocol |
| `integrations.audit` | Read the audit log |
| `integrations.health` / `integrations.validate` | Diagnostics |
| `integrations.snapshot` | Export state |

Request ids are monotonic (`ireq-000001`, …); ETags are SHA-256 based. Error
mapping: unknown adapter → 404, duplicate adapter → 409, capability/consent
failures → 403, invalid payloads → 400/422, storage conflicts → 409.

### cli.py

`CliRunner` parses `list`, `show`, `install`, `enable`, `disable`, `consent`,
`revoke`, `invoke`, `audit`, `health`, `validate` and `snapshot`. It never
prints: it returns a `CliOutcome` with an exit code, rendered lines and a
structured payload, which `render_outcome` turns into text.

### __init__.py

Re-exports the public surface in an explicitly sorted `__all__`.

## Invariants

1. **No execution on install.** A manifest is data; handlers are bound
   separately, after installation.
2. **Least privilege.** A consent or grant for a capability the manifest never
   requested is rejected with `capability_denied`.
3. **Consent precedes grants.** `grant` fails with `consent_required` unless a
   covering consent record is granted.
4. **Latest consent wins.** A later denied or revoked consent invalidates
   older grants even if the grant record is still present.
5. **Secrets never persist.** `snapshot()`, audit fields and `HandoffRequest`
   renderings contain secret names or `[REDACTED]`, never values.
6. **Monotonic identity.** Consent ids, audit sequences and handoff ids are
   contiguous integers rendered with six digits.
7. **Validated handoff.** Input is checked before the handler runs and output
   before it is returned; a handler can only produce `ok` through both.
8. **Deterministic snapshots.** `checksum_state` is a SHA-256 over canonical
   JSON, and restoring a tampered snapshot fails.
9. **Inert failure.** Handler exceptions become `failed` responses with an
   error code; the runtime never raises them to callers.
10. **Protocol compatibility.** A manifest only installs when its
    `protocol_range` contains the running protocol version.

## Usage

```python
from redscribe.v6.integrations import (
    IntegrationService,
    build_example_service,
    grant_all,
)

service = build_example_service()
grant_all(service, "markdown-exporter")
response = service.invoke_command(
    "markdown-exporter",
    "export",
    {"title": "Hello", "body": "World", "tags": ["demo"]},
)
assert response.ok
print(response.output["markdown"])
```

API facade:

```python
from redscribe.v6.integrations import IntegrationsApi, IntegrationService

api = IntegrationsApi(IntegrationService())
reply = api.handle("integrations.health")
assert reply.ok
```

## Verification

From the worktree root:

```bash
python3 -m ruff check .
python3 -m ruff format --check .
PYTHONPATH=src python3 -m mypy src
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_integrations/
```
