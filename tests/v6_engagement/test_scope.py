"""Tests for offline scope normalization and matching."""

from __future__ import annotations

import pytest

from redscribe.v6.engagement.scope import (
    CoverageReport,
    OverlapResult,
    ScopeEntry,
    ScopeMatch,
    ScopeProbe,
    ScopeRegistry,
    candidate_kinds,
    domain_matches,
    int_to_ipv4,
    ipv4_to_int,
    match_repository,
    normalize_application,
    normalize_domain,
    normalize_repository,
    normalize_scope_value,
    parse_ipv4_range,
    scope_overlaps,
)
from redscribe.v6.engagement.types import Priority, ScopeKind


def test_normalize_domain_strips_urls_and_wildcards() -> None:
    assert normalize_domain(" HTTPS://WWW.Example.COM:8443/path ") == "www.example.com"
    assert normalize_domain("*.example.com.") == "example.com"
    assert normalize_domain("user@sub.example.org?x=1") == "sub.example.org"
    assert normalize_domain("bad..domain") == ""
    assert normalize_domain("") == ""


def test_normalize_host_and_application() -> None:
    from redscribe.v6.engagement.scope import normalize_host

    assert normalize_host("https://api.example.com/v1") == "api.example.com"
    assert normalize_host(" LocalHost ") == "localhost"
    assert normalize_application(" My App v2 ") == "my_app_v2"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("10.0.0.5", 0x0A000005),
        ("0.0.0.0", 0),
        ("255.255.255.255", 0xFFFFFFFF),
        ("10.0.0.256", None),
        ("10.0.0", None),
        ("abc", None),
    ],
)
def test_ipv4_conversion(value: str, expected: int | None) -> None:
    assert ipv4_to_int(value) == expected


def test_int_to_ipv4_round_trip_and_clamping() -> None:
    assert int_to_ipv4(0x0A000005) == "10.0.0.5"
    assert int_to_ipv4(-1) == "0.0.0.0"
    assert int_to_ipv4(0xFFFFFFFF + 10) == "255.255.255.255"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("10.0.0.1", (0x0A000001, 0x0A000001)),
        ("10.0.0.1-10.0.0.10", (0x0A000001, 0x0A00000A)),
        ("10.0.0.10-10.0.0.1", (0x0A000001, 0x0A00000A)),
        ("10.0.0.0/24", (0x0A000000, 0x0A0000FF)),
        ("0.0.0.0/0", (0, 0xFFFFFFFF)),
        ("10.0.0.0/33", None),
        ("bad-bad", None),
    ],
)
def test_parse_ipv4_range(value: str, expected: tuple[int, int] | None) -> None:
    assert parse_ipv4_range(value) == expected


def test_normalize_repository() -> None:
    assert normalize_repository("https://github.com/Acme/Web.git") == "acme/web"
    assert normalize_repository("ACME/API") == "acme/api"
    assert normalize_repository("git@gitlab.com:acme/tools.git") == "acme/tools"
    assert normalize_repository("https://github.com/acme") == "acme"
    assert normalize_repository("") == ""


def test_normalize_scope_value_by_kind() -> None:
    assert normalize_scope_value(ScopeKind.DOMAIN, "https://Example.com/") == "example.com"
    assert normalize_scope_value(ScopeKind.HOST, "API.Example.com") == "api.example.com"
    assert normalize_scope_value(ScopeKind.IP_RANGE, "10.0.0.1-10.0.0.3") == "10.0.0.1-10.0.0.3"
    assert normalize_scope_value(ScopeKind.IP_RANGE, "10.0.0.1") == "10.0.0.1"
    assert normalize_scope_value(ScopeKind.REPOSITORY, "acme/web.git") == "acme/web"
    assert normalize_scope_value(ScopeKind.APPLICATION, "Web App") == "web_app"


def test_candidate_kinds_prioritizes_ip_then_repository() -> None:
    assert candidate_kinds("10.0.0.1")[0] is ScopeKind.IP_RANGE
    assert candidate_kinds("github.com/acme/web")[0] is ScopeKind.REPOSITORY
    assert candidate_kinds("example.com")[0] is ScopeKind.DOMAIN
    assert candidate_kinds("web_app")[0] is ScopeKind.APPLICATION


def test_domain_and_repository_matchers() -> None:
    assert domain_matches("example.com", "api.example.com")
    assert domain_matches("example.com", "example.com")
    assert not domain_matches("example.com", "notexample.com")
    assert not domain_matches("", "example.com")
    assert match_repository("acme", "acme/web")
    assert match_repository("acme/web", "acme/web")
    assert not match_repository("acme/web", "acme/other")


@pytest.fixture
def registry() -> ScopeRegistry:
    return ScopeRegistry.from_entries(
        (
            ScopeEntry(
                "sc-domain",
                ScopeKind.DOMAIN,
                "example.com",
                excludes=("secret.internal.example.com",),
            ),
            ScopeEntry("sc-host", ScopeKind.HOST, "10.1.2.3"),
            ScopeEntry("sc-range", ScopeKind.IP_RANGE, "10.0.0.0/24"),
            ScopeEntry("sc-repo", ScopeKind.REPOSITORY, "acme"),
            ScopeEntry("sc-app", ScopeKind.APPLICATION, "web_app"),
            ScopeEntry(
                "sc-excluded",
                ScopeKind.DOMAIN,
                "internal.example.com",
                excludes=("secret.internal.example.com",),
            ),
        )
    )


def test_registry_listing_and_lookup(registry: ScopeRegistry) -> None:
    assert registry.count == 6
    assert len(registry.list()) == 6
    assert registry.get("sc-domain") is not None
    assert registry.get("missing") is None
    assert registry.has("sc-host")
    assert registry.exclusion_count == 2
    assert ScopeKind.DOMAIN in registry.kinds


def test_registry_add_remove_and_immutability(registry: ScopeRegistry) -> None:
    added = registry.add(ScopeEntry("sc-new", ScopeKind.HOST, "200.1.1.1"))
    assert added.count == 7
    assert registry.count == 6
    replaced = added.add(ScopeEntry("sc-new", ScopeKind.HOST, "200.1.1.2"))
    assert replaced.count == 7
    assert replaced.get("sc-new").value == "200.1.1.2"
    removed, entry = replaced.remove_entry("sc-new")
    assert removed.count == 6
    assert entry is not None
    assert entry.value == "200.1.1.2"
    missing, absent = registry.remove_entry("nope")
    assert absent is None
    assert missing.count == 6


def test_registry_filtering(registry: ScopeRegistry) -> None:
    domains = registry.filter_by_kind(ScopeKind.DOMAIN)
    assert len(domains) == 2
    high = registry.filter_by_priority(Priority.HIGH)
    assert high == ()
    assert registry.highest_priority() is not None


def test_domain_suffix_matching(registry: ScopeRegistry) -> None:
    match = registry.contains("https://api.example.com/login")
    assert match.matched
    assert match.entry_id == "sc-domain"
    assert match.reason == "domain suffix"
    assert match.symbol == "IN"
    assert registry.matches("example.com")
    assert registry.matches("deep.sub.example.com")
    assert not registry.matches("notexample.com")


def test_exact_host_matching(registry: ScopeRegistry) -> None:
    match = registry.contains("10.1.2.3")
    assert match.matched
    assert match.kind is ScopeKind.HOST
    assert match.reason == "exact host"
    assert not registry.contains("10.1.2.4").matched


def test_ipv4_range_and_cidr_matching(registry: ScopeRegistry) -> None:
    assert registry.matches("10.0.0.5")
    assert registry.matches("10.0.0.255")
    assert not registry.matches("10.0.1.1")
    assert registry.match_kind("10.0.0.4") is ScopeKind.IP_RANGE


def test_repository_and_application_matching(registry: ScopeRegistry) -> None:
    repo = registry.contains("https://github.com/acme/web.git")
    assert repo.matched
    assert repo.kind is ScopeKind.REPOSITORY
    assert repo.reason == "repository prefix"
    app = registry.contains("Web-App")
    assert app.matched
    assert app.kind is ScopeKind.APPLICATION
    assert registry.contains("web_app-prod").matched
    assert not registry.contains("unrelated").matched


def test_exclusions_win_over_inclusions(registry: ScopeRegistry) -> None:
    match = registry.contains("secret.internal.example.com")
    assert not match.matched
    assert match.excluded
    assert "excluded" in match.reason
    assert registry.matches("open.internal.example.com")


def test_explicit_includes_extend_an_entry() -> None:
    registry = ScopeRegistry.from_entries(
        (ScopeEntry("sc-1", ScopeKind.APPLICATION, "core", includes=(" Extra App ",)),)
    )
    assert registry.matches("extra_app")
    assert registry.contains("extra_app").reason == "explicit include"


def test_match_kind_and_probes(registry: ScopeRegistry) -> None:
    probes = registry.probe_values(("extra.example.com", "10.0.0.7"))
    assert "example.com" in probes
    assert "host.example.com" in probes
    assert "extra.example.com" in probes
    assert "10.0.0.7" in probes
    assert registry.normalize(ScopeKind.DOMAIN, "EXAMPLE.COM") == "example.com"


def test_first_match_helper(registry: ScopeRegistry) -> None:
    match = registry.first_match(("unknown", "api.example.com"))
    assert match.matched
    assert match.value == "api.example.com"
    assert not registry.first_match(("unknown",)).matched


def test_scope_overlap_detection(registry: ScopeRegistry) -> None:
    overlap = registry.overlaps("sc-domain", "sc-excluded")
    assert overlap is not None
    assert overlap.overlaps
    assert overlap.reason == "domain suffix"
    assert registry.overlaps("sc-domain", "missing") is None
    assert registry.overlap_report()
    assert registry.duplicate_values() == ()


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (
            ScopeEntry("a", ScopeKind.IP_RANGE, "10.0.0.0/24"),
            ScopeEntry("b", ScopeKind.IP_RANGE, "10.0.0.5"),
            True,
        ),
        (
            ScopeEntry("a", ScopeKind.IP_RANGE, "10.0.0.0/24"),
            ScopeEntry("b", ScopeKind.IP_RANGE, "10.0.1.0/24"),
            False,
        ),
        (
            ScopeEntry("a", ScopeKind.REPOSITORY, "acme"),
            ScopeEntry("b", ScopeKind.REPOSITORY, "acme/web"),
            True,
        ),
        (
            ScopeEntry("a", ScopeKind.APPLICATION, "core"),
            ScopeEntry("b", ScopeKind.APPLICATION, "core-web"),
            True,
        ),
        (
            ScopeEntry("a", ScopeKind.HOST, "a.example.com"),
            ScopeEntry("b", ScopeKind.HOST, "b.example.com"),
            False,
        ),
        (
            ScopeEntry("a", ScopeKind.HOST, "a.example.com"),
            ScopeEntry("b", ScopeKind.HOST, "A.EXAMPLE.COM"),
            True,
        ),
    ],
)
def test_scope_overlaps_function(first: ScopeEntry, second: ScopeEntry, expected: bool) -> None:
    assert scope_overlaps(first, second).overlaps is expected


def test_overlap_between_different_kinds() -> None:
    domain = ScopeEntry("a", ScopeKind.DOMAIN, "example.com")
    ip = ScopeEntry("b", ScopeKind.IP_RANGE, "10.0.0.0/24")
    result = scope_overlaps(domain, ip)
    assert not result.overlaps
    ip_two = ScopeEntry("c", ScopeKind.IP_RANGE, "10.0.0.1")
    assert scope_overlaps(ip, ip_two).overlaps


def test_coverage_report(registry: ScopeRegistry) -> None:
    report = registry.coverage_report(("new.example.com",), tick=12)
    assert report.probe_count > 6
    assert report.matched_count > 0
    assert report.unmatched
    assert report.kind_count(ScopeKind.DOMAIN) == 2
    assert report.exclusions == 2
    assert not report.is_clean
    assert report.generated_tick == 12
    assert report.probe_count > 0


def test_coverage_report_serialization() -> None:
    report = CoverageReport(
        probes=(ScopeProbe("example.com", True, "sc-1", ScopeKind.DOMAIN, "domain suffix"),),
        counts_by_kind={"domain": 1},
        overlaps=(OverlapResult("a", "b", True, ScopeKind.DOMAIN, "suffix"),),
        generated_tick=4,
    )
    assert CoverageReport.from_dict(report.to_dict()) == report
    assert report.overlap_count == 1
    assert ScopeMatch.from_dict(
        ScopeMatch(True, "example.com", "sc-1", ScopeKind.DOMAIN, "domain suffix").to_dict()
    ).matched
    assert ScopeProbe.from_dict(report.probes[0].to_dict()) == report.probes[0]
    assert OverlapResult.from_dict(report.overlaps[0].to_dict()) == report.overlaps[0]
    assert "example.com" in report.probes[0].label
    assert "a" in report.overlaps[0].label


def test_registry_summary_and_serialization(registry: ScopeRegistry) -> None:
    summary = registry.summary()
    assert summary["entries"] == "6"
    assert ScopeRegistry.from_dict(registry.to_dict()) == registry
    assert registry.contains("sc-app")
