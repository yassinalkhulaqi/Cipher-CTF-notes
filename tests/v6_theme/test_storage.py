"""Tests for the checksummed theme registry."""

from __future__ import annotations

import json

import pytest

from redscribe.v6.theme.service import build_theme
from redscribe.v6.theme.storage import (
    MAX_THEMES,
    STORE_SCHEMA,
    StorageError,
    StoredTheme,
    ThemeStore,
    decode_theme,
    encode_theme,
    theme_checksum,
    validate_store_payload,
)
from redscribe.v6.theme.types import ChangeKind, ThemeMode


@pytest.fixture
def theme():  # type: ignore[no-untyped-def]
    return build_theme("theme-dark-3366ff", "Registry", "#3366ff", ThemeMode.DARK)


@pytest.fixture
def store() -> ThemeStore:
    return ThemeStore()


class TestStoredTheme:
    def test_checksum_is_verified(self, theme) -> None:  # type: ignore[no-untyped-def]
        stored = StoredTheme(theme=theme, revision=1, checksum=theme_checksum(theme))
        assert stored.theme_id == theme.theme_id
        assert stored.summary().token_count == len(theme.tokens)
        with pytest.raises(StorageError, match="Checksum mismatch"):
            StoredTheme(theme=theme, revision=1, checksum="sha256:0000")

    def test_requires_checksum(self, theme) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(ValueError, match="requires a checksum"):
            StoredTheme(theme=theme, revision=1, checksum="")

    def test_requires_positive_revision(self, theme) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(ValueError, match="positive"):
            StoredTheme(theme=theme, revision=0, checksum=theme_checksum(theme))

    def test_round_trip(self, theme) -> None:  # type: ignore[no-untyped-def]
        stored = StoredTheme(theme=theme, revision=2, checksum=theme_checksum(theme), label="two")
        rebuilt = StoredTheme.from_dict(stored.as_dict())
        assert rebuilt == stored

    def test_from_dict_defaults_checksum(self, theme) -> None:  # type: ignore[no-untyped-def]
        payload = {"theme": theme.as_dict(), "revision": 1}
        rebuilt = StoredTheme.from_dict(payload)
        assert rebuilt.checksum == theme_checksum(theme)

    def test_from_dict_rejects(self) -> None:
        with pytest.raises(StorageError, match="requires a theme payload"):
            StoredTheme.from_dict({})
        with pytest.raises(StorageError, match="Invalid stored theme"):
            StoredTheme.from_dict({"theme": {"id": "nope"}})
        with pytest.raises(StorageError, match="Invalid stored revision"):
            StoredTheme.from_dict(
                {
                    "theme": build_theme(
                        "theme-dark-3366ff", "X", "#3366ff", ThemeMode.DARK
                    ).as_dict(),
                    "revision": "not-a-number",
                }
            )

    def test_as_revision(self, theme) -> None:  # type: ignore[no-untyped-def]
        stored = StoredTheme(theme=theme, revision=3, checksum=theme_checksum(theme), label="x")
        revision = stored.as_revision()
        assert revision.revision == 3
        assert revision.checksum == stored.checksum
        assert revision.as_dict()["label"] == "x"


class TestThemeStore:
    def test_put_and_get(self, store: ThemeStore, theme) -> None:  # type: ignore[no-untyped-def]
        stored = store.put(theme, label="first")
        assert stored.revision == 1
        assert len(store) == 1
        assert theme.theme_id in store
        assert store.theme_ids == (theme.theme_id,)
        assert store.get(theme.theme_id) == stored
        assert store.get(theme.theme_id, 1) == stored
        assert store.get(theme.theme_id, 9) is None
        assert store.get("missing") is None
        summaries = store.list()
        assert len(summaries) == 1
        assert summaries[0].theme_id == theme.theme_id

    def test_put_bumps_revision(self, store: ThemeStore, theme) -> None:  # type: ignore[no-untyped-def]
        store.put(theme)
        changed = theme.with_tokens(theme.tokens.merged({"spacing.4": "20px"}))
        second = store.put(changed, label="second")
        assert second.revision == 2
        assert store.get(theme.theme_id) == second
        assert store.get(theme.theme_id, 1) is not None
        assert store.get(theme.theme_id, 1).theme.token_value("spacing.4") == "16px"  # type: ignore[union-attr]

    def test_revisions(self, store: ThemeStore, theme) -> None:  # type: ignore[no-untyped-def]
        store.put(theme)
        store.put(theme.with_tokens(theme.tokens.merged({"spacing.4": "20px"})))
        revisions = store.revisions(theme.theme_id)
        assert [revision.revision for revision in revisions] == [1, 2]
        assert revisions[0].changes == ()
        assert revisions[1].changes[0].kind is ChangeKind.CHANGED
        assert revisions[1].changes[0].name == "spacing.4"
        assert store.revisions("missing") == ()

    def test_require(self, store: ThemeStore, theme) -> None:  # type: ignore[no-untyped-def]
        store.put(theme)
        assert store.require(theme.theme_id).revision == 1
        with pytest.raises(KeyError, match="missing"):
            store.require("missing")
        with pytest.raises(KeyError, match="r9"):
            store.require(theme.theme_id, 9)

    def test_rollback(self, store: ThemeStore, theme) -> None:  # type: ignore[no-untyped-def]
        store.put(theme)
        changed = theme.with_tokens(theme.tokens.merged({"spacing.4": "20px"}))
        store.put(changed)
        rolled = store.rollback(theme.theme_id, 1)
        assert rolled.revision == 3
        assert rolled.theme.token_value("spacing.4") == "16px"
        assert rolled.label == "rollback to r1"
        with pytest.raises(KeyError):
            store.rollback(theme.theme_id, 42)

    def test_diff(self, store: ThemeStore, theme) -> None:  # type: ignore[no-untyped-def]
        other = build_theme("theme-light-2563eb", "Other", "#2563eb", ThemeMode.LIGHT)
        store.put(theme)
        store.put(other)
        diff = store.diff(theme.theme_id, other.theme_id)
        assert not diff.identical
        assert diff.base_id == theme.theme_id
        assert diff.counts()["changed"] > 0
        with pytest.raises(KeyError):
            store.diff(theme.theme_id, "missing")

    def test_delete(self, store: ThemeStore, theme) -> None:  # type: ignore[no-untyped-def]
        store.put(theme)
        assert store.delete(theme.theme_id)
        assert not store.delete(theme.theme_id)
        assert len(store) == 0
        assert store.revisions(theme.theme_id) != ()

    def test_integrity_check(self, store: ThemeStore, theme) -> None:  # type: ignore[no-untyped-def]
        store.put(theme)
        assert store.integrity_check() == ()

    def test_history_is_bounded(self, theme) -> None:  # type: ignore[no-untyped-def]
        store = ThemeStore(max_revisions=2)
        for index in range(4):
            store.put(theme.with_tokens(theme.tokens.merged({"spacing.4": f"{index + 10}px"})))
        revisions = store.revisions(theme.theme_id)
        assert [revision.revision for revision in revisions] == [3, 4]

    def test_max_themes(self, store: ThemeStore) -> None:
        for index in range(MAX_THEMES):
            store.put(build_theme(f"theme-{index}", f"T{index}", "#3366ff", ThemeMode.DARK))
        with pytest.raises(StorageError, match="at most"):
            store.put(build_theme("theme-extra", "Extra", "#3366ff", ThemeMode.DARK))

    def test_max_revisions_must_be_positive(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            ThemeStore(max_revisions=0)


class TestSnapshots:
    def test_round_trip(self, store: ThemeStore, theme) -> None:  # type: ignore[no-untyped-def]
        store.put(theme, label="one")
        store.put(theme.with_tokens(theme.tokens.merged({"spacing.4": "20px"})))
        snapshot = store.snapshot()
        assert snapshot["schema"] == STORE_SCHEMA
        text = store.snapshot_json()
        assert text == store.snapshot_json()
        assert text == json.dumps(
            snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        )
        other = ThemeStore()
        other.restore(json.loads(text))
        assert other.snapshot() == snapshot
        assert other.get(theme.theme_id) is not None

    def test_restore_rejects(self, store: ThemeStore) -> None:
        with pytest.raises(StorageError, match="Cannot restore"):
            store.restore("nope")
        with pytest.raises(StorageError, match="Cannot restore"):
            store.restore({"schema": STORE_SCHEMA, "themes": "nope"})
        with pytest.raises(StorageError, match="Cannot restore"):
            store.restore({"schema": STORE_SCHEMA, "themes": [1]})

    def test_validate_payload(self, store: ThemeStore, theme) -> None:  # type: ignore[no-untyped-def]
        store.put(theme)
        assert validate_store_payload(store.snapshot()).ok
        assert not validate_store_payload("nope").ok
        assert validate_store_payload({"themes": []}).ok
        assert not validate_store_payload({"themes": "nope"}).ok
        bad_schema = validate_store_payload({"schema": "other/1", "themes": []})
        assert not bad_schema.ok
        assert not validate_store_payload({"schema": STORE_SCHEMA, "themes": "nope"}).ok
        too_many = {
            "schema": STORE_SCHEMA,
            "themes": [store.snapshot()["themes"][0]] * (MAX_THEMES + 1),
        }
        assert not validate_store_payload(too_many).ok
        entry = store.snapshot()["themes"][0]  # type: ignore[index]
        duplicated = {"schema": STORE_SCHEMA, "themes": [entry, entry]}
        report = validate_store_payload(duplicated)
        assert any(issue.code == "duplicate" for issue in report.issues)
        tampered = json.loads(json.dumps(entry))
        tampered["checksum"] = "sha256:0000"
        report = validate_store_payload({"schema": STORE_SCHEMA, "themes": [tampered]})
        assert any(issue.code == "invalid_checksum" for issue in report.issues)


class TestDocumentCodecs:
    def test_encode_decode(self, theme) -> None:  # type: ignore[no-untyped-def]
        text = encode_theme(theme)
        assert text == encode_theme(theme)
        assert decode_theme(text).as_dict() == theme.as_dict()

    def test_decode_rejects(self) -> None:
        with pytest.raises(StorageError, match="Invalid theme JSON"):
            decode_theme("{")
        with pytest.raises(StorageError, match="Invalid theme JSON"):
            decode_theme("{}")
