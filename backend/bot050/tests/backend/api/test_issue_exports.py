"""Tests for /api/issues/export — CSV/docx/pdf serialization.

CSV is the deterministic format and gets the bulk of the assertions.
docx/pdf assertions only check format-magic bytes (PK / %PDF) and
gracefully skip end-to-end PDF when the system soffice binary isn't
installed on the test runner.
"""

from __future__ import annotations

import csv
import io
import shutil
import subprocess
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient


def _make_scene(client: TestClient, name: str = "S") -> str:
    return str(client.post("/api/scenes", json={"name": name}).json()["id"])


def _make_issue(
    client: TestClient,
    scene_id: str,
    *,
    label: str,
    severity: str = "high",
    description: str | None = None,
    source_doc_ids: list[str] | None = None,
) -> str:
    body: dict[str, object] = {
        "scene_id": scene_id,
        "label": label,
        "severity": severity,
    }
    if description is not None:
        body["description"] = description
    if source_doc_ids is not None:
        body["source_doc_ids"] = source_doc_ids
    r = client.post("/api/issues", json=body)
    assert r.status_code == 201, r.json()
    return str(r.json()["id"])


def _upload_doc(client: TestClient, scene_id: str, filename: str, content: bytes) -> str:
    files = {"file": (filename, io.BytesIO(content), "text/plain")}
    r = client.post("/api/documents/upload", files=files, data={"scene_id": scene_id})
    assert r.status_code == 201, r.json()
    return str(r.json()["id"])


def _upload_attachment(client: TestClient, scene_id: str, filename: str, content: bytes) -> str:
    files = {"file": (filename, io.BytesIO(content), "text/plain")}
    r = client.post(f"/api/scenes/{scene_id}/attachments", files=files)
    assert r.status_code == 201, r.json()
    return str(r.json()["id"])


def _add_solution(
    app: FastAPI,
    *,
    issue_id: str,
    label: str,
    description: str | None = None,
    source_doc_ids: list[str] | None = None,
    status: str = "proposed",
) -> str:
    """Solutions have no public REST endpoint — they're created by the
    agent commit flow. Tests reach through the SolutionsRepo directly."""
    from bot050.persistence.ids import new_id
    from bot050.persistence.models import Solution
    from bot050.persistence.repositories.solutions import SolutionsRepo
    from bot050.persistence.types import CreatedVia

    ts = datetime.now(tz=UTC)
    sol = Solution(
        id=new_id(),
        issue_id=issue_id,
        label=label,
        description=description,
        status=status,
        source_doc_ids=source_doc_ids or [],
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )
    SolutionsRepo(app.state.db).insert(sol)
    return sol.id


# --- CSV ----------------------------------------------------------------


def test_csv_export_round_trip(client: TestClient, app: FastAPI) -> None:
    sid = _make_scene(client, "商保支付")
    doc_a = _upload_doc(client, sid, "policy_A.txt", b"A body")
    doc_b = _upload_doc(client, sid, "policy_B.txt", b"B body")

    issue1 = _make_issue(
        client,
        sid,
        label="处方流转受阻",
        severity="high",
        description="医院不愿外流处方。",
        source_doc_ids=[doc_a],
    )
    _add_solution(
        app,
        issue_id=issue1,
        label="电子处方平台",
        description="搭建省级平台。",
        source_doc_ids=[doc_b],
        status="adopted",
    )
    _add_solution(
        app,
        issue_id=issue1,
        label="医保结算配套",
        description="同步医保接口。",
        source_doc_ids=[doc_a, doc_b],
    )
    _make_issue(
        client,
        sid,
        label="支付端拒赔",
        severity="medium",
        description=None,
        source_doc_ids=[doc_b],
    )

    r = client.get(f"/api/issues/export?scene_id={sid}&format=csv")
    assert r.status_code == 200, r.text
    assert "text/csv" in r.headers["content-type"]
    assert r.headers["content-disposition"].startswith("attachment;")
    assert "filename*=UTF-8''%E5%95%86%E4%BF%9D%E6%94%AF%E4%BB%98.csv" in r.headers[
        "content-disposition"
    ]

    # Strip BOM and parse
    text = r.content.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    headers = rows[0]
    assert headers[:6] == [
        "issue_id",
        "severity_zh",
        "status_zh",
        "problem_label",
        "problem_description",
        "source_files",
    ]
    # max_solutions across both issues = 2 → 6 trailing columns
    assert headers[6:] == [
        "solution_1_label",
        "solution_1_description",
        "solution_1_status_zh",
        "solution_2_label",
        "solution_2_description",
        "solution_2_status_zh",
    ]

    # Row 1: issue with 2 solutions, refs A then B (order = first cited)
    row1 = rows[1]
    assert row1[1] == "严重"
    assert row1[2] == "未解决"
    assert row1[3] == "处方流转受阻"
    assert row1[5] == "policy_A.txt;policy_B.txt"
    assert row1[6] == "电子处方平台"
    assert row1[8] == "已采纳"
    assert row1[9] == "医保结算配套"
    assert row1[11] == "拟采纳"

    # Row 2: issue with no solutions → trailing columns are empty
    row2 = rows[2]
    assert row2[1] == "一般"
    assert row2[5] == "policy_B.txt"
    assert row2[6] == ""
    assert row2[7] == ""


def test_csv_export_prefers_attachment_source_relative_path(client: TestClient) -> None:
    sid = _make_scene(client, "附件源文件名")
    att = _upload_attachment(
        client,
        sid,
        "001_01_260401_-_.docx.txt",
        (
            "Source relative path: 260401会议纪要-河北医科大学第二医院【职能部门】.docx\n"
            "Source sha256: abc\n\nExtracted text:\n正文"
        ).encode(),
    )
    _make_issue(client, sid, label="源文件名修复", source_doc_ids=[att])

    r = client.get(f"/api/issues/export?scene_id={sid}&format=csv")
    assert r.status_code == 200
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[1][5] == "260401会议纪要-河北医科大学第二医院【职能部门】.docx"


def test_csv_export_empty_scene(client: TestClient) -> None:
    sid = _make_scene(client, "空场景")
    r = client.get(f"/api/issues/export?scene_id={sid}&format=csv")
    assert r.status_code == 200
    text = r.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    # Only header row, no max_solutions extension columns
    assert len(rows) == 1
    assert rows[0] == list(rows[0])  # header present
    assert "solution_1_label" not in rows[0]


def test_export_404_for_dead_scene(client: TestClient) -> None:
    r = client.get("/api/issues/export?scene_id=ghost&format=csv")
    assert r.status_code == 404
    assert r.json()["error_code"] == "SCENE_NOT_FOUND"


def test_export_issue_ids_filter(client: TestClient, app: FastAPI) -> None:
    sid = _make_scene(client)
    a = _make_issue(client, sid, label="A")
    b = _make_issue(client, sid, label="B")
    _make_issue(client, sid, label="C")  # not requested

    r = client.get(
        f"/api/issues/export?scene_id={sid}&format=csv&issue_ids={a},{b}"
    )
    assert r.status_code == 200
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    labels = [row[3] for row in rows[1:]]
    assert labels == ["A", "B"]  # order preserved


def test_export_issue_ids_unknown_returns_404(client: TestClient) -> None:
    sid = _make_scene(client)
    real = _make_issue(client, sid, label="X")
    r = client.get(
        f"/api/issues/export?scene_id={sid}&format=csv&issue_ids={real},nosuch"
    )
    assert r.status_code == 404
    assert r.json()["error_code"] == "ISSUE_NOT_FOUND"
    assert "nosuch" in r.json()["message"]


def test_export_invalid_format_returns_422(client: TestClient) -> None:
    sid = _make_scene(client)
    r = client.get(f"/api/issues/export?scene_id={sid}&format=html")
    assert r.status_code == 422


# --- docx / pdf ---------------------------------------------------------


def _soffice_available() -> bool:
    return any(shutil.which(n) for n in ("soffice", "libreoffice"))


def _pdftotext_available() -> bool:
    return shutil.which("pdftotext") is not None


def test_docx_export_returns_zip_magic(client: TestClient, app: FastAPI) -> None:
    sid = _make_scene(client, "Docx 场景")
    doc = _upload_doc(client, sid, "src.txt", b"x")
    issue = _make_issue(
        client,
        sid,
        label="数学公式问题",
        description="公式 $E=mc^2$ 应渲染为原生 Word equation。",
        source_doc_ids=[doc],
    )
    _add_solution(app, issue_id=issue, label="校验渲染", source_doc_ids=[doc])

    r = client.get(f"/api/issues/export?scene_id={sid}&format=docx")
    assert r.status_code == 200, r.text
    # docx is a zip → magic bytes "PK\x03\x04"
    assert r.content[:4] == b"PK\x03\x04"
    assert "wordprocessingml" in r.headers["content-type"]
    assert "filename*=UTF-8''Docx%20%E5%9C%BA%E6%99%AF.docx" in r.headers[
        "content-disposition"
    ]


def test_docx_export_contains_issue_solution_index_and_outline_styles(
    client: TestClient, app: FastAPI
) -> None:
    sid = _make_scene(client, "索引导出")
    issue_a = _make_issue(client, sid, label="医保数据质量标准不足", description="说明 A")
    issue_b = _make_issue(client, sid, label="院端商保系统缺口", description="说明 B")
    _add_solution(app, issue_id=issue_a, label="统一医保标准")
    _add_solution(app, issue_id=issue_a, label="双通道保密后台价")
    _add_solution(app, issue_id=issue_b, label="医保一站式系统")

    r = client.get(f"/api/issues/export?scene_id={sid}&format=docx")
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        document_xml = zf.read("word/document.xml").decode("utf-8")

    assert "问题 / 解决方法索引" in document_xml
    assert "医保数据质量标准不足" in document_xml
    assert "统一医保标准" in document_xml
    assert "双通道保密后台价" in document_xml
    assert "院端商保系统缺口" in document_xml
    assert 'w:val="Heading2"' in document_xml
    assert 'w:val="Heading3"' in document_xml


def test_docx_export_is_compact_and_keeps_source_filename(
    client: TestClient, app: FastAPI
) -> None:
    sid = _make_scene(client, "紧凑导出")
    att = _upload_attachment(
        client,
        sid,
        "001_01_safe_name.docx.txt",
        "Source relative path: 会议/原始会议纪要.docx\n\nExtracted text:\n正文".encode(),
    )
    issue = _make_issue(
        client,
        sid,
        label="医保数据质量标准不足",
        description="基层数据采集不规范。",
        source_doc_ids=[att],
    )
    _add_solution(app, issue_id=issue, label="统一医保标准", source_doc_ids=[att])

    r = client.get(f"/api/issues/export?scene_id={sid}&format=docx")
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        names = set(zf.namelist())
        document_xml = zf.read("word/document.xml").decode("utf-8")

    assert "word/footnotes.xml" not in names
    assert "原始会议纪要.docx" in document_xml
    assert "问题 ID" not in document_xml
    assert "来源文件索引" in document_xml


def test_pdf_export_503_when_soffice_missing(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sid = _make_scene(client)
    _make_issue(client, sid, label="X")
    monkeypatch.setattr(
        "bot050.services.exporters.pdf_exporter.shutil.which",
        lambda _name: None,
    )
    r = client.get(f"/api/issues/export?scene_id={sid}&format=pdf")
    assert r.status_code == 503
    assert r.json()["error_code"] == "SOFFICE_UNAVAILABLE"


@pytest.mark.skipif(
    not _soffice_available(),
    reason="soffice required for end-to-end PDF",
)
def test_pdf_export_returns_pdf_magic(client: TestClient, app: FastAPI) -> None:
    sid = _make_scene(client, "Pdf 场景")
    issue = _make_issue(client, sid, label="问题 A", description="说明。")
    _add_solution(app, issue_id=issue, label="方案 A1")

    r = client.get(f"/api/issues/export?scene_id={sid}&format=pdf")
    assert r.status_code == 200, r.text
    assert r.content[:4] == b"%PDF"
    assert r.headers["content-type"] == "application/pdf"
    if _pdftotext_available():
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / "export.pdf"
            pdf_path.write_bytes(r.content)
            text = subprocess.check_output(
                ["pdftotext", str(pdf_path), "-"],
                text=True,
            )
        assert "问题 / 解决方法索引" in text
        assert "问题 A" in text
        assert "方案 A1" in text


# --- service-level: ref index allocation --------------------------------


def test_ref_index_dedup_across_issues(client: TestClient, app: FastAPI) -> None:
    """Same source doc cited by two issues gets one stable ref index."""
    from bot050.services.export_service import build_export_bundle

    sid = _make_scene(client)
    doc_a = _upload_doc(client, sid, "shared.txt", b"x")
    doc_b = _upload_doc(client, sid, "extra.txt", b"y")
    i1 = _make_issue(client, sid, label="问题1", source_doc_ids=[doc_a])
    i2 = _make_issue(client, sid, label="问题2", source_doc_ids=[doc_b, doc_a])

    bundle = build_export_bundle(app.state.db, sid)
    assert [r.filename for r in bundle.references] == ["shared.txt", "extra.txt"]
    assert bundle.issues[0].ref_indices == [1]
    # Issue 2 cites doc_b first, then doc_a → indices 2, then 1
    assert bundle.issues[1].ref_indices == [2, 1]
    # Sanity: ids round-tripped
    assert bundle.issues[0].id == i1
    assert bundle.issues[1].id == i2
