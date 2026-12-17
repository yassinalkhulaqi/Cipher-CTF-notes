"""Report studio domain package for RedScribe v6.

The report studio turns structured notes into a printable deliverable:
validated templates and themes, a page-layout model, deterministic measured
pagination with widow/orphan policies, and self-contained Markdown, HTML and
plain-text exports.

Every model is a frozen slotted dataclass, every derived value is computed
deterministically (no wall clock, no random ids) and every serialized form is
canonical JSON so snapshots and checksums are reproducible.
"""

from __future__ import annotations

__all__: tuple[str, ...] = ()
