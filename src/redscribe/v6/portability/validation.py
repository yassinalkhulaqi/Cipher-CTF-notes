"""Deterministic validators for archives, plans and merges.

Every validator returns a :class:`ValidationReport` with structured
``ValidationIssue`` values instead of raising from deep helpers, mirroring the
v6 foundation. Codes are stable tokens so the API and the JavaScript client can
branch on them without matching message text.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import (
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    ValidationReport,
    validate_payload,
    validate_payload_size,
)
from redscribe.v6.portability.types import (
    FORMAT_NAME,
    VAULT_SCHEMA,
    Archive,
    ArchiveEntry,
    DiffKind,
    ExportOptions,
    LocalDocument,
    MergeResult,
    MergeStrategy,
    RedactionOptions,
    ResolutionStrategy,
    RestoreEntry,
    RestorePlan,
    body_digest,
    body_size,
    is_sha256,
    manifest_checksum,
    normalize_archive_path,
    parse_schema_generation,
)

CODE_INVALID_PATH = "invalid_path"
CODE_DUPLICATE_PATH = "duplicate_path"
CODE_MISSING_DOCUMENT = "missing_document"
CODE_ORPHAN_DOCUMENT = "orphan_document"
CODE_INVALID_DIGEST = "invalid_digest"
CODE_SIZE_MISMATCH = "size_mismatch"
CODE_MANIFEST_MISMATCH = "manifest_mismatch"
CODE_INCOMPATIBLE_SCHEMA = "incompatible_schema"
CODE_UNSUPPORTED_FORMAT = "unsupported_format"
CODE_INVALID_FORMAT = "invalid_format"
CODE_DUPLICATE_DOCUMENT = "duplicate_document"
CODE_UNRESOLVED_CONFLICT = "unresolved_conflict"
CODE_DUPLICATE_TARGET = "duplicate_target"
CODE_EMPTY_ARCHIVE = "empty_archive"
CODE_INVALID_ENTRY = "invalid_entry"
CODE_EMPTY_SELECTION = "empty_selection"
CODE_UNKNOWN_COLLECTION = "unknown_collection"


def validate_archive_path(raw: object, path: str = "path") -> tuple[ValidationIssue, ...]:
    """Validate an archive path without raising."""
    if not isinstance(raw, str):
        return (ValidationIssue(CODE_INVALID_TYPE, "Archive path must be text", path),)
    try:
        normalize_archive_path(raw)
    except ValueError as error:
        return (ValidationIssue(CODE_INVALID_PATH, str(error), path),)
    return ()


def validate_sha256(raw: object, path: str = "sha256") -> tuple[ValidationIssue, ...]:
    """Validate a lowercase SHA-256 digest."""
    if not isinstance(raw, str):
        return (ValidationIssue(CODE_INVALID_TYPE, "Digest must be text", path),)
    if not is_sha256(raw):
        return (
            ValidationIssue(
                CODE_INVALID_DIGEST, "Digest must be 64 lowercase hex characters", path
            ),
        )
    return ()


def validate_schema_label(raw: object, path: str = "schema") -> tuple[ValidationIssue, ...]:
    """Validate a vault schema label such as ``v8``."""
    if not isinstance(raw, str):
        return (ValidationIssue(CODE_INVALID_TYPE, "Schema must be text", path),)
    try:
        parse_schema_generation(raw)
    except ValueError as error:
        return (ValidationIssue(CODE_INVALID_VALUE, str(error), path),)
    return ()


def validate_body(body: object, path: str = "body") -> ValidationReport:
    """Validate a JSON document body for archival."""
    report = ValidationReport()
    if not isinstance(body, Mapping):
        return report.error(CODE_INVALID_TYPE, "Document body must be a mapping", path)
    if not body:
        return report.error(CODE_INVALID_VALUE, "Document body cannot be empty", path)
    report.merge(validate_payload(dict(body), path=path))
    report.merge(validate_payload_size(dict(body), path))
    # A vault is a security notebook: sensitive field names are expected, so
    # only hard errors (unsupported types, oversize payloads) are reported.
    return ValidationReport.of(report.errors)


def validate_entry_payload(raw: object, path: str = "entry") -> ValidationReport:
    """Validate one decoded manifest entry."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Entry must be a mapping", path)
    for name in ("path", "sha256", "size"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing entry field: {name}", f"{path}.{name}")
    if "path" in raw:
        report.extend(validate_archive_path(raw["path"], f"{path}.path"))
    if "sha256" in raw:
        report.extend(validate_sha256(raw["sha256"], f"{path}.sha256"))
    size = raw.get("size")
    if size is not None and (not isinstance(size, int) or isinstance(size, bool) or size < 0):
        report.error(CODE_INVALID_VALUE, "Entry size must be a non-negative integer", path)
    try:
        ArchiveEntry.from_dict(raw)
    except (KeyError, TypeError, ValueError) as error:
        report.error(CODE_INVALID_ENTRY, str(error), path)
    return report


def validate_archive_payload(raw: object, path: str = "archive") -> ValidationReport:
    """Validate a decoded v3 archive payload before it is trusted."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Archive payload must be a mapping", path)
    fmt = raw.get("format", FORMAT_NAME)
    if fmt != FORMAT_NAME:
        report.error(CODE_INVALID_FORMAT, f"Unknown archive format: {fmt}", f"{path}.format")
    manifest = raw.get("manifest")
    if not isinstance(manifest, Mapping):
        report.error(CODE_MISSING_FIELD, "Archive requires a manifest", f"{path}.manifest")
    else:
        entries = manifest.get("entries")
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence):
            report.error(
                CODE_INVALID_TYPE,
                "Manifest entries must be a sequence",
                f"{path}.manifest.entries",
            )
        else:
            seen: set[str] = set()
            for position, entry in enumerate(entries):
                child = f"{path}.manifest.entries[{position}]"
                report.merge(validate_entry_payload(entry, child))
                if isinstance(entry, Mapping) and isinstance(entry.get("path"), str):
                    if entry["path"] in seen:
                        report.error(
                            CODE_DUPLICATE_PATH,
                            f"Duplicate manifest path: {entry['path']}",
                            child,
                        )
                    seen.add(entry["path"])
        checksum = manifest.get("checksum")
        if checksum is not None:
            report.extend(validate_sha256(checksum, f"{path}.manifest.checksum"))
        if "schema" in manifest:
            report.extend(validate_schema_label(manifest["schema"], f"{path}.manifest.schema"))
    documents = raw.get("documents")
    if isinstance(documents, (str, bytes)) or not isinstance(documents, Sequence):
        report.error(
            CODE_INVALID_TYPE,
            "Archive documents must be a sequence",
            f"{path}.documents",
        )
    else:
        seen_documents: set[str] = set()
        for position, document in enumerate(documents):
            child = f"{path}.documents[{position}]"
            if not isinstance(document, Mapping):
                report.error(CODE_INVALID_TYPE, "Document must be a mapping", child)
                continue
            document_path = document.get("path")
            report.extend(validate_archive_path(document_path, f"{child}.path"))
            if isinstance(document_path, str):
                if document_path in seen_documents:
                    report.error(
                        CODE_DUPLICATE_DOCUMENT,
                        f"Duplicate archive document: {document_path}",
                        child,
                    )
                seen_documents.add(document_path)
            body = document.get("body")
            if not isinstance(body, Mapping):
                report.error(
                    CODE_INVALID_TYPE,
                    "Document body must be a mapping",
                    f"{child}.body",
                )
            else:
                report.merge(validate_body(body, f"{child}.body"))
    return report


def check_schema_compatibility(
    schema: object,
    target: str = VAULT_SCHEMA,
    *,
    allow_upgrade: bool = True,
) -> ValidationReport:
    """Compare an archive schema with the vault schema.

    A newer archive is always rejected: the vault cannot know what future
    documents mean. An older archive is a warning by default (the import path
    upgrades it) and an error when upgrades are disabled.
    """
    report = ValidationReport()
    if not isinstance(schema, str):
        return report.error(CODE_INVALID_TYPE, "Schema must be text", "schema")
    try:
        source_generation = parse_schema_generation(schema)
        target_generation = parse_schema_generation(target)
    except ValueError as error:
        return report.error(CODE_INVALID_VALUE, str(error), "schema")
    if source_generation > target_generation:
        report.error(
            CODE_INCOMPATIBLE_SCHEMA,
            f"Archive schema {schema} is newer than vault schema {target}",
            "schema",
        )
    elif source_generation < target_generation:
        message = f"Archive schema {schema} will be upgraded to {target}"
        if allow_upgrade:
            report.warning(message, "schema")
        else:
            report.error(CODE_INCOMPATIBLE_SCHEMA, message, "schema")
    return report


def verify_archive(archive: Archive, *, target_schema: str = VAULT_SCHEMA) -> ValidationReport:
    """Cross-check a manifest against its documents.

    Checks entry/document coverage both ways, per-document digest and size,
    manifest checksum, schema compatibility and body validity.
    """
    report = ValidationReport()
    manifest = archive.manifest
    documents = archive.documents_by_path()
    entries = archive.entries_by_path()
    for entry in manifest.entries:
        document = documents.get(entry.path)
        if document is None:
            report.error(
                CODE_MISSING_DOCUMENT,
                f"Manifest entry has no document: {entry.path}",
                entry.path,
            )
            continue
        if body_digest(document.body) != entry.sha256:
            report.error(
                CODE_INVALID_DIGEST,
                f"Document digest does not match the manifest: {entry.path}",
                entry.path,
            )
        if body_size(document.body) != entry.size:
            report.error(
                CODE_SIZE_MISMATCH,
                f"Document size does not match the manifest: {entry.path}",
                entry.path,
            )
        report.merge(validate_body(document.body, f"{entry.path}.body"))
    for document in archive.documents:
        if document.path not in entries:
            report.error(
                CODE_ORPHAN_DOCUMENT,
                f"Document is not listed in the manifest: {document.path}",
                document.path,
            )
    expected = manifest_checksum(manifest.version, manifest.schema, manifest.entries)
    if manifest.checksum != expected:
        report.error(
            CODE_MANIFEST_MISMATCH,
            "Manifest checksum does not match its entries",
            "manifest.checksum",
        )
    report.merge(check_schema_compatibility(manifest.schema, target_schema))
    if not manifest.entries:
        report.warning("Archive contains no entries", "manifest.entries")
    return report


def validate_export_selection(
    documents: Sequence[LocalDocument],
    options: ExportOptions,
) -> ValidationReport:
    """Warn when an export selection matches nothing or names unknown collections."""
    report = ValidationReport()
    available = {document.collection for document in documents}
    for collection in options.collections:
        if collection not in available:
            report.error(
                CODE_UNKNOWN_COLLECTION,
                f"Unknown collection: {collection}",
                f"collections.{collection}",
            )
    selected = [document for document in documents if options.selects(document.collection)]
    if documents and not selected:
        report.error(CODE_EMPTY_SELECTION, "No documents match the export selection", "collections")
    return report


def validate_restore_plan(plan: RestorePlan) -> ValidationReport:
    """Validate a restore plan before it is applied."""
    report = ValidationReport()
    targets: dict[str, str] = {}
    source_paths = {entry.path for entry in plan.entries}
    for entry in plan.entries:
        report.merge(_validate_restore_entry(entry, source_paths))
        target = entry.target_path
        if target in targets and targets[target] != entry.path:
            report.error(
                CODE_DUPLICATE_TARGET,
                f"Two entries target the same path: {target}",
                entry.path,
            )
        targets[target] = entry.path
    for entry in plan.pending():
        report.error(
            CODE_UNRESOLVED_CONFLICT,
            f"Conflict requires a resolution: {entry.path}",
            entry.path,
        )
    return report


def _validate_restore_entry(entry: RestoreEntry, source_paths: set[str]) -> ValidationReport:
    """Validate one restore row's shape and resolution."""
    report = ValidationReport()
    if entry.kind is DiffKind.ADDED and not (entry.has_archive and not entry.has_local):
        report.error(CODE_INVALID_VALUE, "Added rows need an archive digest only", entry.path)
    if entry.kind is DiffKind.REMOVED and not (entry.has_local and not entry.has_archive):
        report.error(CODE_INVALID_VALUE, "Removed rows need a local digest only", entry.path)
    if entry.kind in {DiffKind.CHANGED, DiffKind.UNCHANGED, DiffKind.CONFLICT} and not (
        entry.has_local and entry.has_archive
    ):
        report.error(CODE_INVALID_VALUE, "Compared rows need both digests", entry.path)
    if entry.resolution is not None and entry.kind is not DiffKind.CONFLICT:
        report.error(CODE_INVALID_VALUE, "Only conflicts carry a resolution", entry.path)
    if (
        entry.resolution is ResolutionStrategy.RENAME_BOTH
        and entry.target_path in source_paths
        and entry.target_path != entry.path
    ):
        report.error(
            CODE_DUPLICATE_TARGET,
            f"Rename target collides with a plan path: {entry.target_path}",
            entry.path,
        )
    return report


def validate_merge_result(result: MergeResult) -> ValidationReport:
    """Validate conflict records produced by a merge."""
    report = ValidationReport()
    seen: set[str] = set()
    for conflict in result.conflicts:
        if conflict.path in seen:
            report.error(CODE_DUPLICATE_PATH, f"Duplicate conflict: {conflict.path}", conflict.path)
        seen.add(conflict.path)
        if conflict.resolution is MergeStrategy.PREFER_LEFT and (
            conflict.left_path != conflict.path or conflict.right_path
        ):
            report.error(
                CODE_INVALID_VALUE,
                "Prefer-left conflicts drop the right document",
                conflict.path,
            )
        if conflict.resolution is MergeStrategy.PREFER_RIGHT and (
            conflict.right_path != conflict.path or conflict.left_path
        ):
            report.error(
                CODE_INVALID_VALUE,
                "Prefer-right conflicts drop the left document",
                conflict.path,
            )
        if conflict.resolution is MergeStrategy.KEEP_BOTH and not conflict.kept_both:
            report.error(
                CODE_INVALID_VALUE,
                "Keep-both conflicts must preserve both documents",
                conflict.path,
            )
    return report


def redact_body(
    body: Mapping[str, Any],
    options: RedactionOptions,
) -> dict[str, Any]:
    """Return a deep copy of a body with sensitive values masked.

    Matching is by field name: a key that contains any configured token is
    replaced wholesale, at any depth. When redaction is disabled the body is
    still copied so callers never share mutable state with the archive.
    """
    if not options.enabled:
        return dict(body)
    rendered = _redact_value(dict(body), options)
    return rendered if isinstance(rendered, dict) else {}


def _redact_value(value: object, options: RedactionOptions) -> object:
    """Recursively mask sensitive mapping values."""
    if isinstance(value, Mapping):
        result: dict[str, object] = {}
        for key, entry in value.items():
            name = str(key)
            if options.matches(name):
                result[name] = options.replacement
            else:
                result[name] = _redact_value(entry, options)
        return result
    if isinstance(value, (list, tuple)):
        return [_redact_value(entry, options) for entry in value]
    return value


def collection_names(documents: Sequence[LocalDocument]) -> tuple[str, ...]:
    """Return the sorted collections present in a document sequence."""
    return tuple(sorted({document.collection for document in documents}))


def summarize_report(report: ValidationReport) -> dict[str, object]:
    """Return a compact JSON-safe view of a report."""
    return {
        "ok": not report.errors,
        "errors": len(report.errors),
        "warnings": len(report.warnings),
        "codes": sorted({issue.code for issue in report.issues}),
    }
