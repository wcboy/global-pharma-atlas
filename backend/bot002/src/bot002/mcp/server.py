"""BOT002 MCP server — FastMCP host for the 9 pipeline tools.

Each tool lives in its own module under `bot002.mcp.tools.*`. Modules
register handlers via the shared `mcp` instance below, and
`_register_all()` imports every module so their decorators fire before
the server starts serving over stdio.
"""

from __future__ import annotations

import logging

from mcp.server.fastmcp import FastMCP

logger = logging.getLogger(__name__)

mcp = FastMCP("bot002")


def _register_all() -> None:
    """Import each tool module so its @mcp.tool decorator fires.

    Tool modules are added in T21-T27. Each subsequent task appends its
    import here; the skeleton stays empty until then.
    """
    from bot002.mcp.tools import (  # noqa: F401
        freshness,
        parity,
        pricing,
        query,
        resolver,
        sync,
        validate,
        warehouse,
    )


def run() -> None:
    _register_all()
    mcp.run()  # stdio transport by default
