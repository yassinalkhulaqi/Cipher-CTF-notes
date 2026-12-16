from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .store import VaultConflictError, VaultNotFoundError, VaultStore, VaultStoreError
from .types import Document, DocumentId, SnapshotKind, validate_kind


class VaultFailureError(Exception):
    def __init__(
        self, code: str, message: str, *, status: int = 400, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}


VaultFailure = VaultFailureError


@dataclass(frozen=True, slots=True)
class ApiMeta:
    request_id: str
    page: int
    per_page: int
    total: int
    etag: str
    version: str = "v6"

    def as_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "page": self.page,
            "per_page": self.per_page,
            "total": self.total,
            "etag": self.etag,
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class ApiReply:
    status: int
    body: dict[str, Any]

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


def success_envelope(
    data: Any,
    *,
    request_id: str,
    page: int = 1,
    per_page: int = 50,
    total: int = 0,
    etag: str = "",
    version: str = "v6",
) -> dict[str, Any]:
    meta = ApiMeta(
        request_id=request_id,
        page=page,
        per_page=per_page,
        total=total,
        etag=etag,
        version=version,
    )
    return {"data": data, "meta": meta.as_dict()}


def error_envelope(
    code: str, message: str, details: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or {}}}


@dataclass(slots=True)
class VaultApi:
    store: VaultStore
    version: str = "v6"
    _request_counter: int = field(default=0, init=False, repr=False)

    def _next_request_id(self) -> str:
        self._request_counter += 1
        return f"vault-{self._request_counter:06d}"

    def _etag_for_doc(self, doc: Document) -> str:
        return f"{doc.id.text}@{doc.revision}:{doc.checksum}"

    def _etag_for_list(self, docs: list[Document]) -> str:
        if not docs:
            return "empty"
        parts = "|".join(f"{doc.id.text}:{doc.revision}" for doc in docs)
        return str(abs(hash(parts)))

    def _reply(
        self,
        status: int,
        data: Any,
        *,
        total: int = 0,
        page: int = 1,
        per_page: int = 50,
        etag: str = "",
    ) -> ApiReply:
        request_id = self._next_request_id()
        return ApiReply(
            status=status,
            body=success_envelope(
                data,
                request_id=request_id,
                page=page,
                per_page=per_page,
                total=total,
                etag=etag,
                version=self.version,
            ),
        )

    def _failure(self, exc: Exception) -> ApiReply:
        if isinstance(exc, VaultFailure):
            return ApiReply(exc.status, error_envelope(exc.code, exc.message, exc.details))
        if isinstance(exc, VaultNotFoundError):
            return ApiReply(404, error_envelope("not_found", str(exc)))
        if isinstance(exc, VaultConflictError):
            return ApiReply(409, error_envelope("conflict", str(exc)))
        if isinstance(exc, (VaultStoreError, ValueError)):
            return ApiReply(400, error_envelope("bad_request", str(exc)))
        return ApiReply(500, error_envelope("internal_error", str(exc)))

    def list_documents(
        self,
        *,
        kind: str | None = None,
        page: int = 1,
        per_page: int = 50,
    ) -> ApiReply:
        try:
            if page < 1 or per_page < 1:
                raise VaultFailure(
                    "invalid_pagination", "page and per_page must be >= 1", status=400
                )
            offset = (page - 1) * per_page
            docs = self.store.list(kind=kind, limit=per_page, offset=offset)
            all_docs = self.store.list(kind=kind)
            data = [doc.as_dict() for doc in docs]
            return self._reply(
                200,
                data,
                total=len(all_docs),
                page=page,
                per_page=per_page,
                etag=self._etag_for_list(docs),
            )
        except Exception as exc:
            return self._failure(exc)

    def get_document(self, doc_id: str, *, revision: int | None = None) -> ApiReply:
        try:
            did = DocumentId.parse(doc_id)
            doc = self.store.get(did, revision=revision)
            if doc is None:
                raise VaultNotFoundError(f"document not found: {did.text}")
            return self._reply(200, doc.as_dict(), total=1, etag=self._etag_for_doc(doc))
        except Exception as exc:
            return self._failure(exc)

    def put_document(self, payload: dict[str, Any]) -> ApiReply:
        try:
            kind_raw = payload.get("kind")
            value = payload.get("value") or payload.get("id")
            title = payload.get("title")
            body = payload.get("body")
            created_tick = payload.get("created_tick", 0)
            updated_tick = payload.get("updated_tick", created_tick)
            tags = payload.get("tags", [])
            note = payload.get("note", "")
            expected_revision = payload.get("expected_revision")
            if not isinstance(kind_raw, str):
                raise VaultFailure("invalid_payload", "kind must be a string")
            if not isinstance(value, str):
                raise VaultFailure("invalid_payload", "value/id must be a string")
            if not isinstance(title, str):
                raise VaultFailure("invalid_payload", "title must be a string")
            if not isinstance(body, str):
                raise VaultFailure("invalid_payload", "body must be a string")
            if not isinstance(created_tick, int) or isinstance(created_tick, bool):
                raise VaultFailure("invalid_payload", "created_tick must be an int")
            if not isinstance(updated_tick, int) or isinstance(updated_tick, bool):
                raise VaultFailure("invalid_payload", "updated_tick must be an int")
            if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
                raise VaultFailure("invalid_payload", "tags must be a list of strings")
            if not isinstance(note, str):
                raise VaultFailure("invalid_payload", "note must be a string")
            if expected_revision is not None and (
                not isinstance(expected_revision, int) or isinstance(expected_revision, bool)
            ):
                raise VaultFailure("invalid_payload", "expected_revision must be an int")
            doc = self.store.put(
                kind=validate_kind(kind_raw),
                value=value,
                title=title,
                body=body,
                created_tick=created_tick,
                updated_tick=updated_tick,
                tags=tuple(tags),
                note=note,
                expected_revision=expected_revision,
            )
            return self._reply(201, doc.as_dict(), total=1, etag=self._etag_for_doc(doc))
        except Exception as exc:
            return self._failure(exc)

    def delete_document(self, doc_id: str, *, tick: int) -> ApiReply:
        try:
            did = DocumentId.parse(doc_id)
            deleted = self.store.delete(did, tick=tick)
            if not deleted:
                raise VaultNotFoundError(f"document not found: {did.text}")
            return self._reply(200, {"deleted": did.text, "tick": tick}, total=1, etag=did.text)
        except Exception as exc:
            return self._failure(exc)

    def list_revisions(self, doc_id: str) -> ApiReply:
        try:
            did = DocumentId.parse(doc_id)
            if self.store.get(did) is None and not self.store._revision_store.has_document(did):
                raise VaultNotFoundError(f"document not found: {did.text}")
            revisions = self.store.revisions(did)
            return self._reply(200, revisions, total=len(revisions), etag=f"{did.text}:revisions")
        except Exception as exc:
            return self._failure(exc)

    def create_snapshot(self, payload: dict[str, Any]) -> ApiReply:
        try:
            snapshot_id = payload.get("id")
            kind = payload.get("kind", SnapshotKind.MANUAL.value)
            label = payload.get("label", "")
            created_tick = payload.get("created_tick", 0)
            if not isinstance(snapshot_id, str) or not snapshot_id.strip():
                raise VaultFailure("invalid_payload", "id must be a non-empty string")
            if not isinstance(kind, str):
                raise VaultFailure("invalid_payload", "kind must be a string")
            if not isinstance(label, str):
                raise VaultFailure("invalid_payload", "label must be a string")
            if not isinstance(created_tick, int) or isinstance(created_tick, bool):
                raise VaultFailure("invalid_payload", "created_tick must be an int")
            snap = self.store.snapshot(
                snapshot_id.strip(), kind=kind, label=label, created_tick=created_tick
            )
            return self._reply(201, snap.as_dict(), total=1, etag=snap.checksum)
        except Exception as exc:
            return self._failure(exc)

    def list_snapshots(self) -> ApiReply:
        try:
            snaps = self.store.snapshots()
            data = [snap.as_dict() for snap in snaps]
            etag = snaps[-1].checksum if snaps else "empty"
            return self._reply(200, data, total=len(data), etag=etag)
        except Exception as exc:
            return self._failure(exc)

    def restore_snapshot(self, snapshot_id: str, *, tick: int) -> ApiReply:
        try:
            snap = self.store.restore(snapshot_id, tick=tick)
            return self._reply(200, snap.as_dict(), total=1, etag=snap.checksum)
        except Exception as exc:
            return self._failure(exc)

    def diff_snapshot(self, snapshot_id: str) -> ApiReply:
        try:
            diff = self.store.diff(snapshot_id)
            return self._reply(200, diff.as_dict(), total=1, etag=f"{snapshot_id}:diff")
        except Exception as exc:
            return self._failure(exc)

    def verify(self) -> ApiReply:
        try:
            report = self.store.verify()
            return self._reply(
                200, report.as_dict(), total=report.checked, etag=f"verify:{report.checked}"
            )
        except Exception as exc:
            return self._failure(exc)

    def stats(self) -> ApiReply:
        try:
            stats = self.store.stats()
            return self._reply(
                200, stats.as_dict(), total=stats.document_count, etag=f"stats:{stats.total_bytes}"
            )
        except Exception as exc:
            return self._failure(exc)

    def retention(self, *, now_tick: int) -> ApiReply:
        try:
            from .retention import evaluate_policy

            revisions = []
            for doc in self.store.list():
                revisions.extend(self.store._revision_store.history(doc.id))
            decision = evaluate_policy(
                revisions,
                self.store.snapshots(),
                self.store.retention_policy,
                now_tick=now_tick,
                used_bytes=self.store.stats().total_bytes,
            )
            return self._reply(200, decision.as_dict(), total=1, etag=f"retention:{now_tick}")
        except Exception as exc:
            return self._failure(exc)
