"""Tests for the public harness namespace."""

from __future__ import annotations

import redscribe.v6.harness as harness


class TestPackage:
    def test_all_is_unique_and_resolvable(self) -> None:
        assert len(set(harness.__all__)) == len(harness.__all__)
        for name in harness.__all__:
            assert hasattr(harness, name), name

    def test_all_covers_public_names(self) -> None:
        public = {
            name
            for name in dir(harness)
            if not name.startswith("_")
            and name
            not in {
                "annotations",
                "api",
                "service",
                "storage",
                "types",
                "validation",
            }
        }
        assert public <= set(harness.__all__)

    def test_key_symbols_are_exported(self) -> None:
        for name in (
            "HarnessService",
            "HarnessApi",
            "HarnessRunner",
            "PropertyRunner",
            "FixtureFactory",
            "GoldenFileManager",
            "SnapshotAsserter",
            "CoverageBudget",
            "ReportFormat",
            "PrngState",
            "IntRange",
            "build_demo_service",
        ):
            assert name in harness.__all__

    def test_subpackage_does_not_leak_state(self) -> None:
        assert harness.__all__
        assert harness.API_VERSION == "6.0"
        assert harness.DEFAULT_SEED > 0
