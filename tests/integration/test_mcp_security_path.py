"""Verify the MCP server rejects path traversal + out-of-search data paths."""

import json
import os
import subprocess
import sys


def _call(name: str, args: dict, db_path: str) -> dict:
    req = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": args},
    }
    env = {**os.environ, "BOT002_DB_PATH": db_path}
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


def test_output_filename_traversal_rejected(tiny_db_path):
    r = _call(
        "generate_lorenz_curve",
        {"values": [1, 2, 3], "output_filename": "../../../etc/passwd"},
        tiny_db_path,
    )
    assert r["result"]["isError"] is True


def test_data_path_outside_search_dirs_rejected(tiny_db_path):
    r = _call("analyze_csv", {"path": "/etc/passwd"}, tiny_db_path)
    assert r["result"]["isError"] is True
