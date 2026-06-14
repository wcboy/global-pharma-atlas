"""Verify the MCP `query_bot002_db` tool rejects forbidden SQL types."""

import json
import os
import subprocess
import sys

import pytest


def _call_query(sql: str, db_path: str) -> dict:
    req = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "query_bot002_db", "arguments": {"sql": sql}},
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


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO Dim_Drug VALUES (1)",
        "UPDATE Dim_Drug SET generic_name_en='x'",
        "DELETE FROM Dim_Drug",
        "DROP TABLE Dim_Drug",
        "PRAGMA show_tables",
        "ATTACH '/tmp/x.duckdb' AS x",
        "CREATE TABLE foo (x INT)",
    ],
)
def test_forbidden_sql_rejected(sql, tiny_db_path):
    r = _call_query(sql, tiny_db_path)
    assert r["result"]["isError"] is True


def test_select_allowed(tiny_db_path):
    r = _call_query("SELECT * FROM Dim_Drug LIMIT 5", tiny_db_path)
    assert r["result"]["isError"] is False
