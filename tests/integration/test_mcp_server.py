"""Integration tests: spawn MCP server as subprocess, talk JSON-RPC over stdio."""

import json
import os
import subprocess
import sys


def _rpc(req: dict, env_extra: dict | None = None) -> dict:
    """Spawn server, send one request, return parsed final-line JSON response."""
    env = {**os.environ, **(env_extra or {})}
    proc = subprocess.Popen(
        [sys.executable, "-m", "bot003.mcp.server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    out, _ = proc.communicate(input=json.dumps(req) + "\n", timeout=30)
    return json.loads(out.strip().splitlines()[-1])


def test_initialize_returns_protocol_version():
    r = _rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r["result"]["protocolVersion"] == "2024-11-05"


def test_tools_list_returns_19():
    r = _rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert len(r["result"]["tools"]) == 19


def test_tools_list_contains_query_bot002_db():
    r = _rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = [t["name"] for t in r["result"]["tools"]]
    assert "query_bot002_db" in names
