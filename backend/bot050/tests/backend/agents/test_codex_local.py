from __future__ import annotations

import json

from bot050.agents.codex_local import _parse_codex_stdout


def test_parse_codex_stdout_accepts_graph_operations_result() -> None:
    result = _parse_codex_stdout(
        json.dumps({"summary": "ok", "operations": [], "warnings": []}, ensure_ascii=False)
    )

    assert result["operations"] == []


def test_parse_codex_stdout_accepts_fact_result() -> None:
    result = _parse_codex_stdout(
        json.dumps({"summary": "ok", "facts": [], "warnings": []}, ensure_ascii=False)
    )

    assert result["facts"] == []
