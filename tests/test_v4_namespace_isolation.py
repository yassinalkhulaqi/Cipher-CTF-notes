from __future__ import annotations

from types import ModuleType

from redscribe.v4 import register_all, reset_registration


class RecordingApi:
    def __init__(self) -> None:
        self.registered: list[str] = []

    def register(self, name: str) -> None:
        self.registered.append(name)


def make_module(name: str, hook: object) -> ModuleType:
    module = ModuleType(name)
    module.register = hook  # type: ignore[attr-defined]
    return module


def test_register_all_isolates_a_failing_feature(monkeypatch) -> None:
    def broken(api: RecordingApi) -> None:
        raise TypeError("incompatible registrar signature")

    def working(api: RecordingApi) -> None:
        api.register("working")

    modules = {
        "broken": make_module("broken", broken),
        "working": make_module("working", working),
    }
    monkeypatch.setattr("redscribe.v4.install_namespaces", lambda: modules)
    reset_registration()
    api = RecordingApi()
    try:
        names = register_all(api)
    finally:
        reset_registration()
    assert names == ["working"]
    assert api.registered == ["working"]


def test_register_all_skips_modules_without_a_register_hook(monkeypatch) -> None:
    modules = {"plain": ModuleType("plain")}
    monkeypatch.setattr("redscribe.v4.install_namespaces", lambda: modules)
    reset_registration()
    try:
        assert register_all(RecordingApi()) == []
    finally:
        reset_registration()
