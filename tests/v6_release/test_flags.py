"""Tests for feature flags and deterministic rollout buckets."""

from __future__ import annotations

import pytest

from redscribe.v6.release.flags import (
    BUCKET_COUNT,
    DEFAULT_FLAGS,
    FNV_OFFSET_BASIS,
    FlagDefinition,
    FlagEvaluation,
    FlagSet,
    bucket_distribution,
    changed_keys,
    default_flag_set,
    evaluate_definition,
    evaluation_table,
    fnv1a32,
    rollout_bucket,
    rollout_share,
)
from redscribe.v6.release.types import FlagReason


def make_definition(**kwargs: object) -> FlagDefinition:
    values: dict[str, object] = {"key": "release.tour"}
    values.update(kwargs)
    return FlagDefinition(**values)  # type: ignore[arg-type]


class TestHashing:
    def test_fnv1a32_is_deterministic(self) -> None:
        assert fnv1a32("a") == 0xE40C292C
        assert fnv1a32("") == FNV_OFFSET_BASIS
        assert fnv1a32("hello") == fnv1a32("hello")
        assert fnv1a32("hello") != fnv1a32("hellp")

    def test_bucket_range_and_stability(self) -> None:
        bucket = rollout_bucket("release.tour", "user-42")
        assert 0 <= bucket < BUCKET_COUNT
        assert bucket == rollout_bucket("release.tour", "user-42")
        assert bucket == 72
        assert rollout_bucket("release.skeletons", "user-42") == 70

    def test_bucket_normalizes_inputs(self) -> None:
        assert rollout_bucket(" Release.Tour ", " user-42 ") == rollout_bucket(
            "release.tour", "user-42"
        )

    def test_bucket_invalid_subject(self) -> None:
        with pytest.raises(ValueError, match="subject"):
            rollout_bucket("release.tour", " ")

    def test_bucket_distribution(self) -> None:
        subjects = [f"user-{index}" for index in range(50)]
        counts = bucket_distribution("release.tour", subjects)
        assert sum(counts.values()) == 50
        assert list(counts) == sorted(counts)

    def test_rollout_share(self) -> None:
        subjects = [f"user-{index}" for index in range(200)]
        share = rollout_share("release.tour", subjects, 50)
        assert 0.2 <= share <= 0.8
        assert rollout_share("release.tour", subjects, 0) == 0.0
        assert rollout_share("release.tour", subjects, 100) == 1.0
        assert rollout_share("release.tour", [], 50) == 0.0


class TestFlagDefinition:
    def test_defaults(self) -> None:
        definition = make_definition()
        assert definition.key == "release.tour"
        assert definition.rollout == 0
        assert definition.rollout_ratio == 0.0
        assert not definition.fully_rolled_out
        assert not definition.archived

    def test_key_normalization(self) -> None:
        assert make_definition(key=" Release.Tour ").key == "release.tour"

    @pytest.mark.parametrize(
        "key",
        ["", "1flag", "flag..x", "flag.", "flag with space", "flag!"],
    )
    def test_invalid_key(self, key: str) -> None:
        with pytest.raises(ValueError):
            make_definition(key=key)

    @pytest.mark.parametrize("rollout", [-1, 101, True, "50"])
    def test_invalid_rollout(self, rollout: object) -> None:
        with pytest.raises(ValueError):
            make_definition(rollout=rollout)

    def test_overlap_rejected(self) -> None:
        with pytest.raises(ValueError, match="both allowed and denied"):
            make_definition(allowlist=frozenset({"u1"}), denylist=frozenset({"u1"}))

    def test_full_rollout(self) -> None:
        definition = make_definition(rollout=100)
        assert definition.fully_rolled_out
        assert definition.rollout_ratio == 1.0

    def test_helpers(self) -> None:
        definition = make_definition()
        assert definition.with_rollout(50).rollout == 50
        assert definition.with_default(True).default_enabled
        allowed = definition.allow("u1")
        assert "u1" in allowed.allowlist
        assert "u1" not in definition.allowlist
        denied = definition.deny("u2")
        assert "u2" in denied.denylist
        assert definition.archive().archived

    def test_round_trip(self) -> None:
        definition = make_definition(rollout=25, allowlist=frozenset({"a"}))
        assert FlagDefinition.from_dict(definition.as_dict()) == definition
        with pytest.raises(ValueError, match="sequence"):
            FlagDefinition.from_dict({"key": "x", "allowlist": "nope"})

    def test_defaults_are_valid(self) -> None:
        for definition in DEFAULT_FLAGS:
            assert not definition.allowlist & definition.denylist


class TestEvaluation:
    def test_archived(self) -> None:
        evaluation = evaluate_definition(make_definition(archived=True), "u1")
        assert not evaluation.enabled
        assert evaluation.reason is FlagReason.DISABLED

    def test_denylist_wins(self) -> None:
        definition = make_definition(
            allowlist=frozenset({"u1"}),
            denylist=frozenset({"u2"}),
            rollout=100,
        )
        assert evaluate_definition(definition, "u2").reason is FlagReason.DENYLIST
        assert not evaluate_definition(definition, "u2").enabled

    def test_allowlist(self) -> None:
        evaluation = evaluate_definition(make_definition(allowlist=frozenset({"u1"})), "u1")
        assert evaluation.enabled
        assert evaluation.reason is FlagReason.ALLOWLIST

    def test_rollout_zero_uses_default(self) -> None:
        off = evaluate_definition(make_definition(), "u1")
        assert not off.enabled
        assert off.reason is FlagReason.DEFAULT
        on = evaluate_definition(make_definition(default_enabled=True), "u1")
        assert on.enabled
        assert on.reason is FlagReason.DEFAULT

    def test_rollout_full(self) -> None:
        evaluation = evaluate_definition(make_definition(rollout=100), "u1")
        assert evaluation.enabled
        assert evaluation.reason is FlagReason.ROLLOUT_FULL

    def test_rollout_bucket(self) -> None:
        partial = make_definition(rollout=50)
        bucket = rollout_bucket(partial.key, "user-42")
        evaluation = evaluate_definition(partial, "user-42")
        assert evaluation.bucket == bucket
        expected = FlagReason.ROLLOUT_INCLUDED if bucket < 50 else FlagReason.ROLLOUT_EXCLUDED
        assert evaluation.reason is expected
        assert evaluation.enabled is (bucket < 50)

    def test_explanation(self) -> None:
        evaluation = evaluate_definition(make_definition(rollout=100), "u1")
        assert evaluation.explanation == FlagReason.ROLLOUT_FULL.explanation
        assert evaluation.as_dict()["enabled"] is True

    def test_evaluation_validation(self) -> None:
        with pytest.raises(ValueError):
            FlagEvaluation(key="a", subject="s", enabled=True, reason="nope", bucket=1)
        with pytest.raises(ValueError):
            FlagEvaluation(key="bad key", subject="s", enabled=True, reason="default", bucket=1)


class TestFlagSet:
    def test_default(self) -> None:
        flags = default_flag_set()
        assert len(flags) == len(DEFAULT_FLAGS)
        assert flags.keys() == tuple(sorted(flags.keys()))
        assert "release.polish" in flags
        assert "nope" not in flags
        assert flags.get("release.polish") is not None
        assert flags.get("missing") is None

    def test_require(self) -> None:
        with pytest.raises(KeyError):
            default_flag_set().require("missing")

    def test_iteration(self) -> None:
        flags = default_flag_set()
        assert [definition.key for definition in flags] == list(flags.keys())

    def test_evaluate(self) -> None:
        flags = FlagSet((make_definition(rollout=100),))
        evaluation = flags.evaluate("release.tour", "u1")
        assert evaluation.enabled
        assert flags.enabled_keys("u1") == ("release.tour",)
        assert len(flags.evaluate_all("u1")) == 1

    def test_mutation_helpers(self) -> None:
        flags = FlagSet((make_definition(),))
        updated = flags.with_rollout("release.tour", 75)
        assert flags.get("release.tour").rollout == 0  # type: ignore[union-attr]
        assert updated.get("release.tour").rollout == 75  # type: ignore[union-attr]
        added = updated.with_definition(make_definition(key="other.flag"))
        assert added.keys() == ("other.flag", "release.tour")
        removed = added.without("other.flag")
        assert removed.keys() == ("release.tour",)
        with pytest.raises(KeyError):
            removed.without("other.flag")

    def test_duplicate_keys_rejected(self) -> None:
        definition = make_definition()
        with pytest.raises(ValueError, match="unique"):
            FlagSet((definition, definition))

    def test_validate(self) -> None:
        assert default_flag_set().validate() == ()
        issues = FlagSet((make_definition(archived=True, rollout=50),)).validate()
        assert [issue.code for issue in issues] == ["release.flags.archived_rollout"]
        assert FlagSet().validate()[0].code == "release.flags.empty_set"

    def test_round_trip(self) -> None:
        flags = default_flag_set()
        assert FlagSet.from_dict(flags.as_dict()) == flags
        with pytest.raises(ValueError, match="sequence"):
            FlagSet.from_dict({"definitions": "nope"})

    def test_changed_keys(self) -> None:
        before = default_flag_set()
        after = before.with_rollout("release.tour", 99)
        assert changed_keys(before, after) == ("release.tour",)
        assert changed_keys(before, before) == ()

    def test_evaluation_table(self) -> None:
        rows = evaluation_table(default_flag_set().evaluate_all("user-42"))
        assert len(rows) == len(DEFAULT_FLAGS)
        assert all(state in {"on", "off"} for _, state, _ in rows)
