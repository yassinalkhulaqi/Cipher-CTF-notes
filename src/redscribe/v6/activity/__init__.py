"""RedScribe v6 timeline & activity: append-only stream, timeline and digest.

Public submodules:

- ``types``: frozen slotted models, enums and parsers
- ``timeline``: pure ordering, paging, grouping, replay and compaction
- ``validation``: structured ``ValidationIssue`` reports
- ``storage``: append-only store with summaries and snapshots
- ``service``: the stateful activity facade
- ``api``: typed request/reply routing
- ``cli``: deterministic argv parsing and text rendering

No module reads the wall clock, generates random identifiers or touches the
network; serialized payloads use canonical JSON so snapshots are reproducible.
"""

from __future__ import annotations

__all__: tuple[str, ...] = ()
