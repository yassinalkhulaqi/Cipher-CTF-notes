"""Shared fixtures for the v6 security and privacy tests.

Services use a deterministic byte source and the minimum KDF work factor so
tests are fast while staying fully reproducible.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from redscribe.v6.security import (
    DeterministicByteSource,
    PrivacyMode,
    SecurityService,
)

PASSPHRASE = "correct horse battery staple!"
NEW_PASSPHRASE = "a brand new passphrase 42!"
TEST_ITERATIONS = 10_000


@pytest.fixture
def source() -> DeterministicByteSource:
    """A fresh deterministic byte source."""
    return DeterministicByteSource(seed=b"v6-security-tests")


@pytest.fixture
def make_service(source: DeterministicByteSource) -> Callable[..., SecurityService]:
    """Build a deterministic service with optional overrides."""

    def factory(
        *,
        mode: PrivacyMode | str = PrivacyMode.NORMAL,
        iterations: int = TEST_ITERATIONS,
        byte_source: DeterministicByteSource | None = None,
    ) -> SecurityService:
        return SecurityService(
            byte_source=source if byte_source is None else byte_source,
            mode=mode,
            iterations=iterations,
        )

    return factory


@pytest.fixture
def service(make_service: Callable[..., SecurityService]) -> SecurityService:
    """A fresh deterministic service."""
    return make_service()
