#!/usr/bin/env python3
"""Entry point for `bot100 mcp` — JSON-RPC MCP over stdio.

Sandbox: BOT100_HOME env var takes precedence over __file__-based resolution.
The CLI / chat_server / external launchers should set BOT100_HOME explicitly so
all downstream tools (tools_io.DataStorage, runtime_telemetry, kairos_daemon)
write inside the same sandbox.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> None:
    bot_root = os.environ.get("BOT100_HOME") or os.path.dirname(os.path.abspath(__file__))
    bot_root = str(Path(bot_root).expanduser().resolve())
    os.environ["BOT100_HOME"] = bot_root
    sys.path.insert(0, os.path.join(bot_root, "src"))
    os.chdir(bot_root)
    from bot100.mcp_server import main as mcp_main

    mcp_main(bot_root=bot_root)


if __name__ == "__main__":
    main()
