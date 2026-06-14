"""BOT003 MCP server -- stdio JSON-RPC, MCP 2024-11-05.

stdout is reserved for JSON-RPC responses (one JSON object per line, flushed).
The startup banner and all logging go to stderr / a log file so MCP clients
that consume our stdout never see anything but valid JSON.
"""

from __future__ import annotations

import json
import logging
import sys

# Force the non-interactive matplotlib backend BEFORE any viz import so that
# importing chart modules in headless environments (CI, MCP subprocess) works.
import matplotlib

matplotlib.use("Agg")

from bot003 import __version__
from bot003.config import SETTINGS
from bot003.mcp.tools import REGISTRY, call_tool, list_tools_payload

# File-only logging (stdout reserved for JSON-RPC).
SETTINGS.log_dir.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    filename=str(SETTINGS.log_dir / "mcp_server.log"),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("bot003.mcp")

SERVER_NAME = "bot003-pharma-viz"
PROTOCOL_VERSION = "2024-11-05"


def _banner() -> None:
    """Print startup banner to STDERR (stdout is RPC)."""
    print(f"=== {SERVER_NAME} v{__version__} ===", file=sys.stderr)
    print(f"BOT002 DB: {SETTINGS.bot002_db_path}", file=sys.stderr)
    print(f"Tools registered: {len(REGISTRY)}", file=sys.stderr)
    for n in REGISTRY:
        print(f"  - {n}", file=sys.stderr)


def handle(req: dict) -> dict | None:
    rid = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {"tools": list_tools_payload()},
        }

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        out = call_tool(name, args)
        return {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {
                "content": [{"type": "text", "text": json.dumps(out)}],
                "isError": "error" in out,
            },
        }

    if method and method.startswith("notifications/"):
        return None

    return {
        "jsonrpc": "2.0",
        "id": rid,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    _banner()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception as e:
            log.error("Invalid JSON: %s", e)
            continue
        try:
            resp = handle(req)
            if resp is not None:
                print(json.dumps(resp), flush=True)
        except Exception as e:
            log.exception("Handler crash")
            print(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": req.get("id"),
                        "error": {"code": -32000, "message": str(e)},
                    }
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
