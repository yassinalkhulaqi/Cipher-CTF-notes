"""Simplified deterministic CVSS v4-style scoring.

This is not a full CVSS 4.0 calculator. It implements a compact, documented
subset that is deterministic and internally consistent:
- Base metrics: AV, AC, AT, PR, UI, VC, VI, VA, SC, SI, SA
- Optional modifiers: E (exploit maturity), CR, IR, AR (requirements)

The score is derived from impact and exploitability components with
transparent weights. The same input vector always yields the same output.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from redscribe.v6.findings.types import CvssScore, Severity, severity_from_score

CVSS_VERSION = "4.0-redscribe"
VECTOR_PREFIX = "CVSS:4.0"

# Base metric values. Higher means easier/more impactful.
AV_VALUES: dict[str, float] = {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.20}
AC_VALUES: dict[str, float] = {"L": 0.77, "H": 0.44}
AT_VALUES: dict[str, float] = {"N": 1.00, "P": 0.70}
PR_VALUES: dict[str, float] = {"N": 0.85, "L": 0.62, "H": 0.27}
UI_VALUES: dict[str, float] = {"N": 1.00, "P": 0.70, "A": 0.45}
IMPACT_VALUES: dict[str, float] = {"N": 0.00, "L": 0.22, "H": 0.56}
SCOPE_IMPACT_VALUES: dict[str, float] = {"N": 0.00, "L": 0.10, "H": 0.27}

# Optional modifiers.
E_VALUES: dict[str, float] = {"X": 1.00, "A": 1.00, "P": 0.95, "U": 0.90}
REQUIREMENT_VALUES: dict[str, float] = {"X": 1.00, "H": 1.10, "M": 1.00, "L": 0.90}

REQUIRED_METRICS: tuple[str, ...] = (
    "AV",
    "AC",
    "AT",
    "PR",
    "UI",
    "VC",
    "VI",
    "VA",
    "SC",
    "SI",
    "SA",
)
OPTIONAL_METRICS: tuple[str, ...] = ("E", "CR", "IR", "AR")
ALL_METRICS: tuple[str, ...] = REQUIRED_METRICS + OPTIONAL_METRICS

METRIC_VALUES: dict[str, dict[str, float]] = {
    "AV": AV_VALUES,
    "AC": AC_VALUES,
    "AT": AT_VALUES,
    "PR": PR_VALUES,
    "UI": UI_VALUES,
    "VC": IMPACT_VALUES,
    "VI": IMPACT_VALUES,
    "VA": IMPACT_VALUES,
    "SC": SCOPE_IMPACT_VALUES,
    "SI": SCOPE_IMPACT_VALUES,
    "SA": SCOPE_IMPACT_VALUES,
    "E": E_VALUES,
    "CR": REQUIREMENT_VALUES,
    "IR": REQUIREMENT_VALUES,
    "AR": REQUIREMENT_VALUES,
}

METRIC_NAMES: dict[str, str] = {
    "AV": "Attack Vector",
    "AC": "Attack Complexity",
    "AT": "Attack Requirements",
    "PR": "Privileges Required",
    "UI": "User Interaction",
    "VC": "Vulnerable Confidentiality",
    "VI": "Vulnerable Integrity",
    "VA": "Vulnerable Availability",
    "SC": "Subsequent Confidentiality",
    "SI": "Subsequent Integrity",
    "SA": "Subsequent Availability",
    "E": "Exploit Maturity",
    "CR": "Confidentiality Requirement",
    "IR": "Integrity Requirement",
    "AR": "Availability Requirement",
}

VALUE_NAMES: dict[str, dict[str, str]] = {
    "AV": {"N": "Network", "A": "Adjacent", "L": "Local", "P": "Physical"},
    "AC": {"L": "Low", "H": "High"},
    "AT": {"N": "None", "P": "Present"},
    "PR": {"N": "None", "L": "Low", "H": "High"},
    "UI": {"N": "None", "P": "Passive", "A": "Active"},
    "VC": {"N": "None", "L": "Low", "H": "High"},
    "VI": {"N": "None", "L": "Low", "H": "High"},
    "VA": {"N": "None", "L": "Low", "H": "High"},
    "SC": {"N": "None", "L": "Low", "H": "High"},
    "SI": {"N": "None", "L": "Low", "H": "High"},
    "SA": {"N": "None", "L": "Low", "H": "High"},
    "E": {"X": "Not Defined", "A": "Attacked", "P": "POC", "U": "Unreported"},
    "CR": {"X": "Not Defined", "H": "High", "M": "Medium", "L": "Low"},
    "IR": {"X": "Not Defined", "H": "High", "M": "Medium", "L": "Low"},
    "AR": {"X": "Not Defined", "H": "High", "M": "Medium", "L": "Low"},
}

DEFAULT_OPTIONALS: dict[str, str] = {"E": "X", "CR": "X", "IR": "X", "AR": "X"}


class CvssParseError(ValueError):
    """Raised when a CVSS vector is invalid."""


@dataclass(frozen=True, slots=True)
class CvssVector:
    """Parsed CVSS vector."""

    metrics: dict[str, str]

    def __post_init__(self) -> None:
        normalized: dict[str, str] = {}
        for key, value in self.metrics.items():
            metric = key.strip().upper()
            val = value.strip().upper()
            if not metric:
                raise CvssParseError("metric name must not be empty")
            normalized[metric] = val
        missing = [metric for metric in REQUIRED_METRICS if metric not in normalized]
        if missing:
            raise CvssParseError(f"missing required metrics: {', '.join(missing)}")
        for metric in OPTIONAL_METRICS:
            normalized.setdefault(metric, DEFAULT_OPTIONALS[metric])
        unknown = [metric for metric in normalized if metric not in METRIC_VALUES]
        if unknown:
            raise CvssParseError(f"unknown metrics: {', '.join(sorted(unknown))}")
        for metric, val in normalized.items():
            allowed = METRIC_VALUES[metric]
            if val not in allowed:
                allowed_display = ",".join(allowed.keys())
                raise CvssParseError(
                    f"invalid value '{val}' for {metric}; allowed: {allowed_display}"
                )
        # Keep stable ordering by ALL_METRICS
        ordered = {metric: normalized[metric] for metric in ALL_METRICS}
        object.__setattr__(self, "metrics", ordered)

    @property
    def vector_string(self) -> str:
        parts = [VECTOR_PREFIX]
        for metric in ALL_METRICS:
            value = self.metrics[metric]
            if metric in OPTIONAL_METRICS and value == DEFAULT_OPTIONALS[metric]:
                continue
            parts.append(f"{metric}:{value}")
        return "/".join(parts)

    def get(self, metric: str) -> str:
        key = metric.upper()
        if key not in self.metrics:
            raise KeyError(metric)
        return self.metrics[key]

    def with_metric(self, metric: str, value: str) -> CvssVector:
        key = metric.upper()
        if key not in METRIC_VALUES:
            raise CvssParseError(f"unknown metric: {metric}")
        updated = dict(self.metrics)
        updated[key] = value.upper()
        return CvssVector(updated)

    def as_dict(self) -> dict[str, str]:
        return dict(self.metrics)


def parse_vector(vector: str | Mapping[str, str] | CvssVector) -> CvssVector:
    """Parse a vector string or mapping into a CvssVector."""
    if isinstance(vector, CvssVector):
        return vector
    if isinstance(vector, Mapping):
        return CvssVector({str(k): str(v) for k, v in vector.items()})
    if not isinstance(vector, str):
        raise CvssParseError("vector must be a string, mapping, or CvssVector")
    raw = vector.strip()
    if not raw:
        raise CvssParseError("vector must not be empty")
    parts = [part.strip() for part in raw.split("/") if part.strip()]
    if not parts:
        raise CvssParseError("vector must not be empty")
    if parts[0].upper() != VECTOR_PREFIX:
        # Accept missing prefix for convenience but keep deterministic output.
        # Only if first token looks like a metric pair.
        if ":" not in parts[0]:
            raise CvssParseError(f"vector must start with {VECTOR_PREFIX}")
        metrics_parts = parts
    else:
        metrics_parts = parts[1:]
    metrics: dict[str, str] = {}
    for part in metrics_parts:
        if ":" not in part:
            raise CvssParseError(f"invalid metric segment: {part!r}")
        key, value = part.split(":", 1)
        metric = key.strip().upper()
        val = value.strip().upper()
        if not metric or not val:
            raise CvssParseError(f"invalid metric segment: {part!r}")
        if metric in metrics:
            raise CvssParseError(f"duplicate metric: {metric}")
        metrics[metric] = val
    return CvssVector(metrics)


def validate_vector(vector: str | Mapping[str, str] | CvssVector) -> list[str]:
    """Return validation errors; empty list means valid."""
    try:
        parse_vector(vector)
    except CvssParseError as exc:
        return [str(exc)]
    return []


def _round_up_1(value: float) -> float:
    """Round up to one decimal place (CVSS-style)."""
    if value <= 0:
        return 0.0
    return math.ceil(value * 10 - 1e-9) / 10.0


def _clamp(value: float, low: float = 0.0, high: float = 10.0) -> float:
    return max(low, min(high, value))


def _metric_value(vector: CvssVector, metric: str) -> float:
    table = METRIC_VALUES[metric]
    return table[vector.metrics[metric]]


def _compute_components(vector: CvssVector) -> dict[str, float]:
    av = _metric_value(vector, "AV")
    ac = _metric_value(vector, "AC")
    at = _metric_value(vector, "AT")
    pr = _metric_value(vector, "PR")
    ui = _metric_value(vector, "UI")

    vc = _metric_value(vector, "VC")
    vi = _metric_value(vector, "VI")
    va = _metric_value(vector, "VA")
    sc = _metric_value(vector, "SC")
    si = _metric_value(vector, "SI")
    sa = _metric_value(vector, "SA")

    cr = _metric_value(vector, "CR")
    ir = _metric_value(vector, "IR")
    ar = _metric_value(vector, "AR")
    e = _metric_value(vector, "E")

    # Exploitability: how easy to exploit.
    exploitability = 8.22 * av * ac * at * pr * ui
    # Vulnerable-system impact weighted by requirements.
    vuln_impact = (vc * cr) + (vi * ir) + (va * ar)
    vuln_impact = min(vuln_impact, 2.0)
    # Subsequent-system impact (smaller contribution).
    subs_impact = (sc + si + sa) * 0.6
    impact = _clamp((vuln_impact + subs_impact) * 2.2, 0.0, 6.8)

    if impact <= 0.0:
        base = 0.0
    else:
        # Blend impact and exploitability into 0..10.
        raw = impact + (exploitability * 0.75)
        # ensure non-zero impact has a floor
        base = _clamp(raw)
        if base < 1.0:
            base = 1.0

    # Threat/exploit maturity adjustment.
    temporal = base * e if base > 0.0 else 0.0

    # Overall score uses temporal as primary when defined, else base.
    score = temporal if vector.metrics["E"] != "X" else base
    score = _clamp(score)

    return {
        "exploitability": round(exploitability, 4),
        "impact": round(impact, 4),
        "base": round(_round_up_1(base), 1),
        "temporal": round(_round_up_1(temporal), 1),
        "score": round(_round_up_1(score), 1),
    }


def score_vector(vector: str | Mapping[str, str] | CvssVector) -> CvssScore:
    """Score a vector and return a CvssScore."""
    parsed = parse_vector(vector)
    components = _compute_components(parsed)
    score = components["score"]
    severity = severity_from_score(score)
    notes = _build_notes(parsed, components)
    return CvssScore(
        score=score,
        severity=severity,
        vector=parsed.vector_string,
        version=CVSS_VERSION,
        base_score=components["base"],
        temporal_score=components["temporal"] if parsed.metrics["E"] != "X" else None,
        exploitability=components["exploitability"],
        impact=components["impact"],
        notes=tuple(notes),
    )


def explain_score(vector: str | Mapping[str, str] | CvssVector) -> dict[str, object]:
    """Return a structured explanation of the score."""
    parsed = parse_vector(vector)
    score = score_vector(parsed)
    components = _compute_components(parsed)
    metric_details: list[dict[str, str]] = []
    for metric in ALL_METRICS:
        value = parsed.metrics[metric]
        metric_details.append(
            {
                "metric": metric,
                "name": METRIC_NAMES[metric],
                "value": value,
                "meaning": VALUE_NAMES[metric][value],
            }
        )
    return {
        "vector": parsed.vector_string,
        "version": CVSS_VERSION,
        "score": score.score,
        "severity": score.severity.value,
        "base_score": components["base"],
        "temporal_score": components["temporal"] if parsed.metrics["E"] != "X" else None,
        "exploitability": components["exploitability"],
        "impact": components["impact"],
        "metrics": metric_details,
        "notes": list(score.notes),
    }


def _build_notes(vector: CvssVector, components: dict[str, float]) -> list[str]:
    notes: list[str] = []
    av = vector.metrics["AV"]
    pr = vector.metrics["PR"]
    ui = vector.metrics["UI"]
    impact = components["impact"]
    if av == "N":
        notes.append("Remotely exploitable over the network.")
    elif av == "L":
        notes.append("Requires local access.")
    elif av == "P":
        notes.append("Requires physical access.")
    if pr == "N":
        notes.append("No privileges required.")
    elif pr == "H":
        notes.append("Requires high privileges.")
    if ui == "N":
        notes.append("No user interaction required.")
    elif ui == "A":
        notes.append("Requires active user interaction.")
    high_impacts = [m for m in ("VC", "VI", "VA", "SC", "SI", "SA") if vector.metrics[m] == "H"]
    if high_impacts:
        names = [METRIC_NAMES[m] for m in high_impacts]
        notes.append("High impact: " + ", ".join(names) + ".")
    if impact == 0.0:
        notes.append("No confidentiality, integrity, or availability impact.")
    e = vector.metrics["E"]
    if e == "A":
        notes.append("Exploit maturity is reported as attacked; score is not reduced.")
    elif e == "P":
        notes.append("Proof-of-concept maturity slightly reduces the temporal score.")
    elif e == "U":
        notes.append("Unreported exploit maturity reduces the temporal score.")
    reqs = [m for m in ("CR", "IR", "AR") if vector.metrics[m] in {"H", "L"}]
    if reqs:
        rendered = [f"{m}={vector.metrics[m]}" for m in reqs]
        notes.append("Security requirements adjusted: " + ", ".join(rendered) + ".")
    return notes


def severity_for_vector(vector: str | Mapping[str, str] | CvssVector) -> Severity:
    """Convenience helper to get severity from a vector."""
    return score_vector(vector).severity


def normalize_vector(vector: str | Mapping[str, str] | CvssVector) -> str:
    """Return the canonical vector string."""
    return parse_vector(vector).vector_string


def vector_metrics(vector: str | Mapping[str, str] | CvssVector) -> dict[str, str]:
    """Return a copy of parsed metrics."""
    return dict(parse_vector(vector).metrics)


def default_vector() -> str:
    """Return a safe default (all no-impact, local-ish) vector."""
    return "CVSS:4.0/AV:L/AC:L/AT:N/PR:H/UI:A/VC:N/VI:N/VA:N/SC:N/SI:N/SA:N"
