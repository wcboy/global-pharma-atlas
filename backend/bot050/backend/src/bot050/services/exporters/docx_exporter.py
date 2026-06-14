"""Render an ExportBundle to a dense, editable .docx.

The first implementation used pandoc-flavored markdown and inline
``^[N]`` markers. Pandoc treats that sequence as an inline footnote in
some markdown modes, which produced sparse Word/PDF exports with
page-bottom numeric footnotes and lost the useful source filenames in
the reading flow. This exporter writes OOXML through python-docx
directly so citations are plain superscript runs and references stay in
compact tables.
"""

from __future__ import annotations

from io import BytesIO
from typing import TYPE_CHECKING

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

if TYPE_CHECKING:
    from docx.document import Document as DocxDocument
    from docx.table import Table, _Cell
    from docx.text.paragraph import Paragraph
    from docx.text.run import Run

    from bot050.services.export_service import ExportBundle, ExportIssue, ExportSolution


ACCENT = RGBColor(13, 94, 116)
TEXT = RGBColor(21, 32, 43)
MUTED = RGBColor(93, 109, 126)
LIGHT_FILL = "EAF4F7"
MID_FILL = "D7EAF0"
BORDER = "B7CDD4"
WHITE = "FFFFFF"


def _set_east_asia_font(run: Run, font_name: str = "PingFang SC") -> None:
    run.font.name = font_name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font_name)  # noqa: SLF001


def _set_style_font(doc: DocxDocument, style_name: str, *, size: int, bold: bool = False) -> None:
    style = doc.styles[style_name]
    font = style.font
    font.name = "PingFang SC"
    font.size = Pt(size)
    font.bold = bold
    if style.element.rPr is not None:
        style.element.rPr.rFonts.set(qn("w:eastAsia"), "PingFang SC")


def _set_cell_shading(cell: _Cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()  # noqa: SLF001
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def _set_cell_margins(cell: _Cell, *, top: int = 70, start: int = 90, bottom: int = 70, end: int = 90) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()  # noqa: SLF001
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        tag = f"w:{edge}"
        node = tc_mar.find(qn(tag))
        if node is None:
            node = OxmlElement(tag)
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def _set_table_borders(table: Table, color: str = BORDER) -> None:
    tbl_pr = table._tbl.tblPr  # noqa: SLF001
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = f"w:{edge}"
        node = borders.find(qn(tag))
        if node is None:
            node = OxmlElement(tag)
            borders.append(node)
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), "4")
        node.set(qn("w:space"), "0")
        node.set(qn("w:color"), color)


def _set_table_width(table: Table, width_dxa: int = 8300) -> None:
    tbl_pr = table._tbl.tblPr  # noqa: SLF001
    tbl_w = tbl_pr.first_child_found_in("w:tblW")
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:type"), "dxa")
    tbl_w.set(qn("w:w"), str(width_dxa))


def _format_paragraph(
    paragraph: Paragraph,
    *,
    before: float = 0,
    after: float = 0,
    line_spacing: float = 1.05,
) -> None:
    paragraph.paragraph_format.space_before = Pt(before)
    paragraph.paragraph_format.space_after = Pt(after)
    paragraph.paragraph_format.line_spacing = line_spacing


def _add_text(
    paragraph: Paragraph,
    text: str,
    *,
    bold: bool = False,
    size: int = 9,
    color: RGBColor = TEXT,
    superscript: bool = False,
) -> Run:
    run = paragraph.add_run(text)
    _set_east_asia_font(run)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.superscript = superscript
    return run


def _clear_cell(cell: _Cell) -> Paragraph:
    paragraph = cell.paragraphs[0]
    paragraph.clear()
    _format_paragraph(paragraph, line_spacing=1.0)
    return paragraph


def _write_label_value(cell: _Cell, label: str, value: str, *, fill: str = WHITE) -> None:
    _set_cell_shading(cell, fill)
    _set_cell_margins(cell)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    p = _clear_cell(cell)
    _add_text(p, f"{label}：", bold=True, size=8, color=MUTED)
    _add_text(p, value or "-", size=8, color=TEXT)


def _refs_text(indices: list[int]) -> str:
    if not indices:
        return ""
    return "[" + ",".join(str(i) for i in indices) + "]"


def _add_ref_runs(paragraph: Paragraph, indices: list[int], *, size: int = 7) -> None:
    marker = _refs_text(indices)
    if marker:
        _add_text(paragraph, marker, size=size, color=ACCENT, superscript=True)


def _files_text(files: list[str]) -> str:
    if not files:
        return "未记录来源文件"
    return "; ".join(files)


def _configure_document(doc: DocxDocument) -> None:
    section = doc.sections[0]
    section.start_type = WD_SECTION.NEW_PAGE
    section.top_margin = Inches(0.55)
    section.bottom_margin = Inches(0.55)
    section.left_margin = Inches(0.62)
    section.right_margin = Inches(0.62)

    _set_style_font(doc, "Normal", size=9)
    _set_style_font(doc, "Title", size=17, bold=True)
    _set_style_font(doc, "Heading 1", size=13, bold=True)
    _set_style_font(doc, "Heading 2", size=10, bold=True)
    _set_style_font(doc, "Heading 3", size=8, bold=True)

    normal = doc.styles["Normal"].paragraph_format
    normal.space_before = Pt(0)
    normal.space_after = Pt(0)
    normal.line_spacing = 1.05

    for style_name in ("Title", "Heading 1", "Heading 2", "Heading 3"):
        fmt = doc.styles[style_name].paragraph_format
        fmt.space_before = Pt(0 if style_name == "Heading 3" else 4)
        fmt.space_after = Pt(0 if style_name == "Heading 3" else 3)
        fmt.keep_with_next = True


def _render_header(doc: DocxDocument, bundle: ExportBundle) -> None:
    title = doc.add_paragraph(style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    _format_paragraph(title, after=2)
    _add_text(title, f"{bundle.scene_name}：落地问题与解决方案", bold=True, size=17, color=ACCENT)

    issue_count = len(bundle.issues)
    solution_count = sum(len(i.solutions) for i in bundle.issues)
    generated = bundle.generated_at.strftime("%Y-%m-%d %H:%M")
    meta = doc.add_paragraph()
    _format_paragraph(meta, after=6)
    _add_text(
        meta,
        f"{issue_count} 个问题 | {solution_count} 个解决方法 | "
        f"{len(bundle.references)} 个来源文件 | {generated}",
        size=8,
        color=MUTED,
    )


def _render_issue_solution_index(doc: DocxDocument, bundle: ExportBundle) -> None:
    heading = doc.add_paragraph(style="Heading 1")
    _format_paragraph(heading, before=2, after=3)
    _add_text(heading, "问题 / 解决方法索引", bold=True, size=12, color=ACCENT)

    table = doc.add_table(rows=1, cols=3)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    _set_table_width(table)
    _set_table_borders(table)
    headers = ("定位", "问题", "解决方法")
    widths = (Inches(0.78), Inches(3.25), Inches(3.7))
    for cell, label, width in zip(table.rows[0].cells, headers, widths, strict=True):
        cell.width = width
        _set_cell_shading(cell, MID_FILL)
        _set_cell_margins(cell, top=45, bottom=45)
        p = _clear_cell(cell)
        _add_text(p, label, bold=True, size=7, color=ACCENT)

    for ordinal, issue in enumerate(bundle.issues, start=1):
        cells = table.add_row().cells
        for cell, width in zip(cells, widths, strict=True):
            cell.width = width
            _set_cell_margins(cell, top=45, bottom=45)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

        p = _clear_cell(cells[0])
        _add_text(p, f"问题 {ordinal}", bold=True, size=7, color=ACCENT)

        p = _clear_cell(cells[1])
        _add_text(p, issue.label, bold=True, size=8, color=TEXT)
        _add_ref_runs(p, issue.ref_indices, size=6)

        p = _clear_cell(cells[2])
        if issue.solutions:
            for solution_ordinal, sol in enumerate(issue.solutions, start=1):
                if solution_ordinal > 1:
                    p.add_run("\n")
                _add_text(
                    p,
                    f"{ordinal}.{solution_ordinal} {sol.label}",
                    size=7,
                    color=TEXT,
                )
                _add_ref_runs(p, sol.ref_indices, size=6)
        else:
            _add_text(p, "暂无解决方法", size=7, color=MUTED)

    spacer = doc.add_paragraph()
    _format_paragraph(spacer, after=4)


def _render_issue_table(doc: DocxDocument, issue: ExportIssue, ordinal: int) -> None:
    table = doc.add_table(rows=0, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    _set_table_width(table)
    _set_table_borders(table)
    widths = (Inches(0.72), Inches(4.95), Inches(1.0), Inches(1.05))

    header = table.add_row().cells
    for cell, width in zip(header, widths, strict=True):
        cell.width = width
        _set_cell_shading(cell, MID_FILL)
        _set_cell_margins(cell, top=70, bottom=70)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    p = _clear_cell(header[0])
    _add_text(p, f"问题 {ordinal}", bold=True, size=8, color=ACCENT)
    p = _clear_cell(header[1])
    p.style = "Heading 2"
    _format_paragraph(p, line_spacing=1.0)
    _add_text(p, issue.label, bold=True, size=10, color=TEXT)
    _add_ref_runs(p, issue.ref_indices)
    _write_label_value(header[2], "严重度", issue.severity_zh, fill=MID_FILL)
    _write_label_value(header[3], "状态", issue.status_zh, fill=MID_FILL)

    desc = table.add_row().cells
    desc[0].merge(desc[3])
    _set_cell_margins(desc[0], top=85, bottom=85)
    p = _clear_cell(desc[0])
    _add_text(p, "问题说明：", bold=True, size=8, color=MUTED)
    _add_text(p, (issue.description or "未记录说明").strip(), size=9, color=TEXT)

    src = table.add_row().cells
    src[0].merge(src[3])
    _set_cell_shading(src[0], LIGHT_FILL)
    _set_cell_margins(src[0], top=55, bottom=55)
    p = _clear_cell(src[0])
    _add_text(p, "来源：", bold=True, size=7, color=MUTED)
    _add_text(p, _files_text(issue.source_filenames), size=7, color=MUTED)

    if issue.solutions:
        sol_header = table.add_row().cells
        labels = ("方案", "方案说明", "状态", "来源")
        for cell, label, width in zip(sol_header, labels, widths, strict=True):
            cell.width = width
            _set_cell_shading(cell, "F5F9FA")
            _set_cell_margins(cell, top=45, bottom=45)
            p = _clear_cell(cell)
            _add_text(p, label, bold=True, size=7, color=MUTED)
        for j, sol in enumerate(issue.solutions, start=1):
            _render_solution_row(table, sol, ordinal, j, widths)
    else:
        row = table.add_row().cells
        row[0].merge(row[3])
        _set_cell_margins(row[0], top=55, bottom=55)
        p = _clear_cell(row[0])
        _add_text(p, "暂无解决方法。", size=8, color=MUTED)

    spacer = doc.add_paragraph()
    _format_paragraph(spacer, after=3)


def _render_solution_row(
    table: Table,
    sol: ExportSolution,
    issue_ordinal: int,
    solution_ordinal: int,
    widths: tuple[object, object, object, object],
) -> None:
    cells = table.add_row().cells
    for cell, width in zip(cells, widths, strict=True):
        cell.width = width
        _set_cell_margins(cell, top=55, bottom=55)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

    p = _clear_cell(cells[0])
    p.style = "Heading 3"
    _format_paragraph(p, line_spacing=1.0)
    _add_text(p, f"{issue_ordinal}.{solution_ordinal}", bold=True, size=8, color=ACCENT)
    p.add_run("\n")
    _add_text(p, sol.label, size=8, color=TEXT)
    _add_ref_runs(p, sol.ref_indices, size=6)

    p = _clear_cell(cells[1])
    _add_text(p, (sol.description or "未记录说明").strip(), size=8, color=TEXT)

    p = _clear_cell(cells[2])
    _add_text(p, sol.status_zh, bold=True, size=8, color=TEXT)

    p = _clear_cell(cells[3])
    _add_text(p, _files_text(sol.source_filenames), size=7, color=MUTED)


def _render_references(doc: DocxDocument, bundle: ExportBundle) -> None:
    heading = doc.add_paragraph(style="Heading 1")
    _format_paragraph(heading, before=4, after=3)
    _add_text(heading, "来源文件索引", bold=True, size=12, color=ACCENT)

    if not bundle.references:
        p = doc.add_paragraph()
        _add_text(p, "本次导出未引用任何源文档。", size=8, color=MUTED)
        return

    table = doc.add_table(rows=1, cols=3)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    _set_table_width(table)
    _set_table_borders(table)
    headers = ("编号", "原始文件名", "状态")
    widths = (Inches(0.65), Inches(6.1), Inches(0.9))
    for cell, label, width in zip(table.rows[0].cells, headers, widths, strict=True):
        cell.width = width
        _set_cell_shading(cell, MID_FILL)
        _set_cell_margins(cell, top=45, bottom=45)
        p = _clear_cell(cell)
        _add_text(p, label, bold=True, size=7, color=ACCENT)

    for ref in bundle.references:
        cells = table.add_row().cells
        for cell, width in zip(cells, widths, strict=True):
            cell.width = width
            _set_cell_margins(cell, top=45, bottom=45)
        p = _clear_cell(cells[0])
        _add_text(p, f"[{ref.index}]", bold=True, size=7, color=TEXT)
        p = _clear_cell(cells[1])
        _add_text(p, ref.filename, size=7, color=TEXT)
        p = _clear_cell(cells[2])
        _add_text(p, "已解析" if ref.is_resolved else "未解析", size=7, color=MUTED)


def render_docx(bundle: ExportBundle) -> bytes:
    """Serialize ``bundle`` to a compact Word document."""
    doc = Document()
    _configure_document(doc)
    _render_header(doc, bundle)

    if not bundle.issues:
        p = doc.add_paragraph()
        _add_text(p, "该场景下暂无落地问题记录。", size=9, color=MUTED)
    else:
        _render_issue_solution_index(doc, bundle)
        for ordinal, issue in enumerate(bundle.issues, start=1):
            _render_issue_table(doc, issue, ordinal)

    _render_references(doc, bundle)

    out = BytesIO()
    doc.save(out)
    return out.getvalue()
