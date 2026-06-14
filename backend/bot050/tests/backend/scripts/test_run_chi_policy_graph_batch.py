from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


def _load_runner():
    script = Path(__file__).resolve().parents[3] / "scripts" / "run_chi_policy_graph_batch.py"
    spec = importlib.util.spec_from_file_location("run_chi_policy_graph_batch", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_fact_mode_uses_fact_extract_endpoint() -> None:
    runner = _load_runner()

    assert runner.codex_endpoint("facts") == "codex-fact-extract"
    assert runner.codex_endpoint("graph") == "codex-extract"


def test_summarize_events_counts_draft_facts() -> None:
    runner = _load_runner()

    summary = runner.summarize_events(
        [
            {"type": "draft_fact_added"},
            {"type": "draft_entity_added"},
        ]
    )

    assert summary["facts"] == 1
    assert summary["entities"] == 1


def test_classify_excludes_final_report_by_substring(tmp_path: Path) -> None:
    runner = _load_runner()
    final_report = tmp_path / "商业健康险创新药品目录的落地机制研究报告0408(1).docx"
    final_report.write_text("placeholder", encoding="utf-8")

    included, reason = runner.classify(
        final_report,
        tmp_path,
        exclude_substrings=["研究报告0408"],
    )

    assert included is False
    assert "excluded by substring" in reason


def test_markdown_policy_files_are_included_as_text(tmp_path: Path) -> None:
    runner = _load_runner()
    policy = tmp_path / "AU_Policy" / "Policy" / "A_Core_Legislation" / "A1.md"
    policy.parent.mkdir(parents=True)
    policy.write_text("# Policy\n\nPricing mechanism", encoding="utf-8")

    included, reason = runner.classify(policy, tmp_path)

    assert included is True
    assert "included .md" in reason
    assert runner.extract_text(policy) == "# Policy\n\nPricing mechanism"


def test_pdf_extension_with_html_payload_falls_back_to_text(tmp_path: Path) -> None:
    runner = _load_runner()
    policy = tmp_path / "archive.pdf"
    policy.write_text(
        "<!DOCTYPE html><html><body><h1>Policy Archive</h1><p>Pricing rule</p></body></html>",
        encoding="utf-8",
    )

    assert runner.extract_text(policy) == "Policy Archive\nPricing rule"


def test_failed_batch_counts_use_batch_and_source_key(tmp_path: Path) -> None:
    runner = _load_runner()
    progress = tmp_path / "batch_progress.jsonl"
    progress.write_text(
        "\n".join(
            [
                '{"status":"failed","batch_index":2,"source_files":["b.txt","a.txt"]}',
                '{"status":"committed","batch_index":2,"source_files":["a.txt","b.txt"]}',
                '{"status":"failed","batch_index":2,"source_files":["a.txt","b.txt"]}',
                '{"status":"failed","batch_index":3,"source_files":["a.txt"]}',
            ]
        ),
        encoding="utf-8",
    )

    assert runner.load_failed_batch_counts(progress) == {
        (2, ("a.txt", "b.txt")): 2,
        (3, ("a.txt",)): 1,
    }


def test_committed_chunk_hashes_only_use_committed_records(tmp_path: Path) -> None:
    runner = _load_runner()
    progress = tmp_path / "batch_progress.jsonl"
    progress.write_text(
        "\n".join(
            [
                '{"status":"failed","chunks":[{"text_sha256":"failed-sha"}]}',
                '{"status":"committed","chunks":[{"text_sha256":"ok-sha"},{"text_sha256":""}]}',
                '{"status":"committed","chunks":[{"text_sha256":"ok-sha-2"}]}',
            ]
        ),
        encoding="utf-8",
    )

    assert runner.load_committed_chunk_hashes([progress]) == {"ok-sha", "ok-sha-2"}
