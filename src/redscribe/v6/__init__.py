"""RedScribe v6 packages.

Each v6 program branch owns a self-contained package under ``redscribe.v6.<slug>``
and imports its own modules explicitly. This initializer is intentionally
byte-identical in every delivery branch so that branches merge without conflict.
"""

from __future__ import annotations

__all__: tuple[str, ...] = ()
