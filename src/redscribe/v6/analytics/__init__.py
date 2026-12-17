"""Dashboard analytics domain package for RedScribe v6.

The package turns raw metric samples into validated series and then into
aggregations, grouped summaries, calendar buckets, goal progress, dashboard
widget layouts and deterministic SVG chart geometry. Public submodules:

- ``types``: frozen slotted models and enumerations
- ``aggregate``: reductions, percentiles, summaries and grouping
- ``buckets``: day/week/month bucketing with gap filling
- ``charts``: bar, line, sparkline and donut geometry
- ``exports``: CSV and JSON serialization
- ``validation``: structured ``ValidationIssue`` reports
- ``storage``: revisioned series and dashboard stores
- ``service``: the stateful analytics facade
- ``api``: typed request/reply routing
- ``cli``: deterministic argv parsing and text rendering

No module reads the wall clock, generates random identifiers or touches the
network; serialized payloads use canonical JSON so snapshots are reproducible.
"""

from __future__ import annotations

__all__: tuple[str, ...] = ()
