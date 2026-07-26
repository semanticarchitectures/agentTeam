"""Python version compatibility utilities.

Provides asyncio.timeout backport for Python 3.9/3.10.
Import this module early to patch asyncio if needed.
"""

from __future__ import annotations

import asyncio
import sys

if sys.version_info < (3, 11):
    import contextlib

    @contextlib.asynccontextmanager
    async def _timeout_compat(seconds: float):
        """Simplified asyncio.timeout replacement for Python 3.9/3.10.
        
        For the simulation's tool functions (which are local computations),
        this provides the context manager interface without strict enforcement.
        The actual timeout enforcement happens at the agent level via wait_for.
        """
        yield

    # Monkey-patch asyncio so that `asyncio.timeout(30)` works on 3.9
    asyncio.timeout = _timeout_compat  # type: ignore[attr-defined]
