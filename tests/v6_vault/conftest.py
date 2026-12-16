from __future__ import annotations

from pathlib import Path

import pytest

from redscribe.v6.vault.store import VaultStore
from redscribe.v6.vault.types import DocumentKind, RetentionPolicy


@pytest.fixture
def vault_root(tmp_path: Path) -> Path:
    root = tmp_path / "vault"
    root.mkdir()
    return root


@pytest.fixture
def store(vault_root: Path) -> VaultStore:
    return VaultStore(vault_root)


@pytest.fixture
def small_store(vault_root: Path) -> VaultStore:
    policy = RetentionPolicy(
        max_revisions=3, max_snapshot_age_ticks=100, keep_snapshots=2, max_bytes=4096
    )
    return VaultStore(vault_root, retention_policy=policy)


def make_doc(
    store: VaultStore,
    value: str = "doc-1",
    *,
    tick: int = 1,
    body: str = "body",
    kind: DocumentKind = DocumentKind.NOTE,
):
    return store.put(
        kind=kind,
        value=value,
        title=f"Title {value}",
        body=body,
        created_tick=tick,
        updated_tick=tick,
        tags=("alpha",),
        note="init",
    )
