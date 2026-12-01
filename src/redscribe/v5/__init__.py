"""RedScribe v5 packages.

Feature generations are isolated namespaces. Unlike v4, v5 does not install a
dynamic discovery hook at import time: each branch owns its package and imports
its own modules explicitly. This keeps two independently delivered branches
mergeable without a shared mutable registry.
"""

from __future__ import annotations

__all__: tuple[str, ...] = ()
