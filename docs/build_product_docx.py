"""Build the product introduction DOCX from docs/PRODUCT-INTRO.md.

Run with the bundled runtime Python:
    python docs/build_product_docx.py
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "PRODUCT-INTRO.md"
TARGET = ROOT / "docs" / "陪练教练智能助手-产品功能介绍.docx"

INK = RGBColor(0x1F, 0x23, 0x28)
MUTED = RGBColor(0x6B, 0x72, 0x80)
ACCENT = RGBColor(0x25, 0x63, 0xEB)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BODY_FONT = "微软雅黑"
LATIN_FONT = "Segoe UI"

CONTENT_WIDTH_CM = 16.6


def set_east_asia(run, font: str = BODY_FONT) -> None:
    run.font.name = LATIN_FONT
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), font)


def shade(cell_or_paragraph, fill: str) -> None:
    element = cell_or_paragraph._element
    pr = element.get_or_add_tcPr() if hasattr(element, "get_or_add_tcPr") else None
    if pr is not None:
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), fill)
        pr.append(shd)
        return
    ppr = element.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    ppr.append(shd)


def set_cell_margins(table, top=60, bottom=60, left=100, right=100) -> None:
    tbl_pr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for name, value in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        node = OxmlElement(f"w:{name}")
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
        mar.append(node)
    tbl_pr.append(mar)


def set_table_borders(table, color="D9DDE3", size=4) -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        node = OxmlElement(f"w:{edge}")
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), str(size))
        node.set(qn("w:space"), "0")
        node.set(qn("w:color"), color)
        borders.append(node)
    tbl_pr.append(borders)


def set_repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    node = OxmlElement("w:tblHeader")
    node.set(qn("w:val"), "true")
    tr_pr.append(node)


def set_cant_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    node = OxmlElement("w:cantSplit")
    node.set(qn("w:val"), "true")
    tr_pr.append(node)


def add_page_number(paragraph) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)


def bottom_border(paragraph, color="D9DDE3", size=6) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), color)
    borders.append(bottom)
    ppr.append(borders)


def left_border(paragraph, color="2563EB", size=18) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), str(size))
    left.set(qn("w:space"), "8")
    left.set(qn("w:color"), color)
    borders.append(left)
    ppr.append(borders)


TOKEN_RE = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")


def smart_quotes(text: str) -> str:
    """把成对的 ASCII 双引号换成中文引号，排版更像中文文档。"""
    return re.sub(r'"([^"\n]*)"', r"“\1”", text)


def add_inline(paragraph, text: str, *, size: float = 10.5, color: RGBColor = INK) -> None:
    for part in TOKEN_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            run = paragraph.add_run(smart_quotes(part[2:-2]))
            run.bold = True
        elif part.startswith("`") and part.endswith("`"):
            run = paragraph.add_run(part[1:-1])
            run.font.name = "Consolas"
            run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), BODY_FONT)
            run.font.color.rgb = RGBColor(0xB4, 0x3A, 0x3A)
        else:
            run = paragraph.add_run(smart_quotes(part))
        run.font.size = Pt(size)
        run.font.color.rgb = color
        set_east_asia(run)


def setup_styles(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = LATIN_FONT
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = INK
    normal.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), BODY_FONT)
    normal.paragraph_format.line_spacing = 1.55
    normal.paragraph_format.space_after = Pt(6)

    for name, size, color, before, after in (
        ("Heading 1", 16, INK, 20, 8),
        ("Heading 2", 12.5, INK, 14, 4),
        ("Heading 3", 11, INK, 10, 3),
    ):
        style = doc.styles[name]
        style.font.name = LATIN_FONT
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = color
        style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), BODY_FONT)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True


def add_cover(doc: Document) -> None:
    section = doc.sections[0]
    for _ in range(3):
        doc.add_paragraph()

    label = doc.add_paragraph()
    run = label.add_run("PRODUCT BRIEF  ·  产品资料")
    run.font.size = Pt(9)
    run.font.bold = True
    run.font.color.rgb = ACCENT
    run.font.name = LATIN_FONT
    set_east_asia(run)
    label.paragraph_format.space_after = Pt(18)

    title = doc.add_paragraph()
    run = title.add_run("陪练教练智能助手")
    run.font.size = Pt(30)
    run.font.bold = True
    run.font.color.rgb = INK
    set_east_asia(run)
    title.paragraph_format.space_after = Pt(4)

    subtitle = doc.add_paragraph()
    run = subtitle.add_run("产品功能介绍")
    run.font.size = Pt(18)
    run.font.color.rgb = MUTED
    set_east_asia(run)
    subtitle.paragraph_format.space_after = Pt(16)

    rule = doc.add_paragraph()
    bottom_border(rule, color="2563EB", size=12)
    rule.paragraph_format.space_after = Pt(18)

    tagline = doc.add_paragraph()
    run = tagline.add_run("把建档、排课、通知、确认、改课，收进一个对话式工作台。")
    run.font.size = Pt(12)
    run.font.color.rgb = RGBColor(0x37, 0x41, 0x51)
    set_east_asia(run)

    doc.add_paragraph()
    doc.add_paragraph()

    meta = doc.add_table(rows=3, cols=2)
    meta.alignment = WD_TABLE_ALIGNMENT.LEFT
    meta.autofit = False
    meta.columns[0].width = Cm(4.2)
    meta.columns[1].width = Cm(12.0)
    rows = [
        ("版本", "v1.0"),
        ("更新", "2026-12-04"),
        ("形态", "Web 应用（桌面 / 手机浏览器）"),
    ]
    for row, (key, value) in zip(meta.rows, rows):
        row.cells[0].width = Cm(4.2)
        row.cells[1].width = Cm(12.0)
        for cell, text, bold, color in (
            (row.cells[0], key, True, MUTED),
            (row.cells[1], value, False, INK),
        ):
            p = cell.paragraphs[0]
            run = p.add_run(text)
            run.bold = bold
            run.font.size = Pt(9.5)
            run.font.color.rgb = color
            set_east_asia(run)
    set_table_borders(meta, color="FFFFFF", size=0)
    set_cell_margins(meta, 20, 20, 0, 0)

    doc.add_page_break()


def add_contents(doc: Document, headings: list[str]) -> None:
    heading = doc.add_paragraph()
    run = heading.add_run("本文内容")
    run.font.size = Pt(12)
    run.font.bold = True
    run.font.color.rgb = ACCENT
    set_east_asia(run)
    heading.paragraph_format.space_after = Pt(10)

    for index, text in enumerate(headings, start=1):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(5)
        p.paragraph_format.left_indent = Cm(0.2)
        run = p.add_run(f"{index:02d}   ")
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor(0x9C, 0xA3, 0xAF)
        run.font.name = LATIN_FONT
        run2 = p.add_run(text)
        run2.font.size = Pt(10.5)
        run2.font.color.rgb = INK
        set_east_asia(run2)

    note = doc.add_paragraph()
    note.paragraph_format.space_before = Pt(18)
    run = note.add_run("阅读提示：")
    run.font.bold = True
    run.font.size = Pt(9.5)
    run.font.color.rgb = ACCENT
    set_east_asia(run)
    run = note.add_run("按「定位 → 痛点 → 功能 → 案例 → 边界」展开；第 5 节有 6 个可直接照着走的场景。")
    run.font.size = Pt(9.5)
    run.font.color.rgb = MUTED
    set_east_asia(run)

    doc.add_page_break()


def add_footer(doc: Document) -> None:
    section = doc.sections[0]
    footer = section.footer
    p = footer.paragraphs[0]
    footer_style = doc.styles["Footer"]
    footer_style.paragraph_format.tab_stops.clear_all()
    footer_style.paragraph_format.tab_stops.add_tab_stop(Cm(16.5), WD_TAB_ALIGNMENT.RIGHT)
    p.paragraph_format.tab_stops.clear_all()
    p.paragraph_format.tab_stops.add_tab_stop(Cm(16.5), WD_TAB_ALIGNMENT.RIGHT)
    run = p.add_run("陪练教练智能助手 · 产品功能介绍")
    run.font.size = Pt(8)
    run.font.color.rgb = MUTED
    set_east_asia(run)
    p.add_run("\t")
    prefix = p.add_run("第 ")
    prefix.font.size = Pt(8)
    prefix.font.color.rgb = MUTED
    set_east_asia(prefix)
    add_page_number(p)
    suffix = p.add_run(" 页")
    suffix.font.size = Pt(8)
    suffix.font.color.rgb = MUTED
    set_east_asia(suffix)


def split_table_row(line: str) -> list[str]:
    text = line.strip().strip("|")
    return [cell.strip() for cell in text.split("|")]


def is_separator(line: str) -> bool:
    return bool(re.fullmatch(r"\|[\s:|-]+\|", line.strip()))


def table_widths(rows: list[list[str]]) -> list[float]:
    columns = max(len(row) for row in rows)
    weights: list[float] = []
    for col in range(columns):
        longest = max((len(re.sub(r"[`*]", "", row[col])) for row in rows if col < len(row)), default=4)
        weights.append(max(6.0, min(42.0, float(longest))))
    total = sum(weights)
    widths = [CONTENT_WIDTH_CM * weight / total for weight in weights]
    floor = 2.2
    if any(width < floor for width in widths):
        widths = [max(floor, width) for width in widths]
        scale = CONTENT_WIDTH_CM / sum(widths)
        widths = [width * scale for width in widths]
    return widths


def add_table(doc: Document, rows: list[list[str]]) -> None:
    columns = max(len(row) for row in rows)
    table = doc.add_table(rows=len(rows), cols=columns)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_table_borders(table)
    set_cell_margins(table)
    widths = table_widths(rows)

    for r_index, row in enumerate(rows):
        set_cant_split(table.rows[r_index])
        if r_index == 0:
            set_repeat_header(table.rows[r_index])
        for c_index in range(columns):
            cell = table.cell(r_index, c_index)
            cell.width = Cm(widths[c_index])
            text = row[c_index] if c_index < len(row) else ""
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.3
            # 小表尽量整表不跨页；跨页表格（>10 行）保留表头重复即可
            if len(rows) <= 10 and r_index < len(rows) - 1:
                p.paragraph_format.keep_with_next = True
            if r_index == 0:
                shade(cell, "1F2328")
                add_inline(p, text, size=9.5, color=WHITE)
                for run in p.runs:
                    run.bold = True
            else:
                if r_index % 2 == 0:
                    shade(cell, "FAFBFC")
                add_inline(p, text, size=9.5)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_quote(doc: Document, parts: list[str]) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.3)
    p.paragraph_format.right_indent = Cm(0.2)
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(10)
    p.paragraph_format.keep_together = True
    shade(p, "F6F7F9")
    left_border(p)
    for index, text in enumerate(parts):
        if index:
            p.add_run().add_break()
        add_inline(p, text, size=10, color=RGBColor(0x37, 0x41, 0x51))


def add_bullet(doc: Document, text: str, level: int = 0) -> None:
    p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
    p.paragraph_format.space_after = Pt(3)
    add_inline(p, text)


def add_numbered(doc: Document, text: str, number: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.7)
    p.paragraph_format.first_line_indent = Cm(-0.7)
    p.paragraph_format.space_after = Pt(3)
    run = p.add_run(f"{number}.  ")
    run.font.size = Pt(10.5)
    run.font.color.rgb = ACCENT
    run.bold = True
    run.font.name = LATIN_FONT
    add_inline(p, text)


def build() -> None:
    lines = SOURCE.read_text(encoding="utf-8").splitlines()
    headings = [
        line[3:].strip()
        for line in lines
        if line.startswith("## ") and not line.startswith("### ")
    ]

    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)
    section.header_distance = Cm(1.2)
    section.footer_distance = Cm(1.2)

    setup_styles(doc)
    add_cover(doc)
    add_contents(doc, headings)
    add_footer(doc)

    index = 0
    ordered = 1
    previous_kind = ""

    while index < len(lines):
        raw = lines[index]
        line = raw.rstrip()
        stripped = line.strip()

        if not stripped:
            index += 1
            continue

        if stripped == "---":
            index += 1
            continue

        if stripped.startswith("# "):
            index += 1
            continue

        if stripped.startswith("## "):
            p = doc.add_paragraph(style="Heading 1")
            add_inline(p, stripped[3:].strip(), size=16.5)
            for run in p.runs:
                run.bold = True
                run.font.color.rgb = INK
            bottom_border(p, color="E5E7EB", size=6)
            ordered = 1
            previous_kind = "h1"
            index += 1
            continue

        if stripped.startswith("### "):
            p = doc.add_paragraph(style="Heading 2")
            add_inline(p, stripped[4:].strip(), size=12.5)
            for run in p.runs:
                run.bold = True
            ordered = 1
            previous_kind = "h2"
            index += 1
            continue

        if stripped.startswith("#### "):
            p = doc.add_paragraph(style="Heading 3")
            add_inline(p, stripped[5:].strip(), size=11)
            ordered = 1
            previous_kind = "h3"
            index += 1
            continue

        if stripped.startswith("|"):
            rows: list[list[str]] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                candidate = lines[index].strip()
                if not is_separator(candidate):
                    rows.append(split_table_row(candidate))
                index += 1
            if rows:
                add_table(doc, rows)
            ordered = 1
            previous_kind = "table"
            continue

        if stripped.startswith(">"):
            quote_lines = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                quote_lines.append(lines[index].strip()[1:].strip())
                index += 1
            parts = [part for part in quote_lines if part]
            # 封面已经写了版本信息，正文顶部那行元数据不重复渲染
            if parts and not parts[0].startswith("版本："):
                add_quote(doc, parts)
            previous_kind = "quote"
            continue

        if stripped.startswith("- "):
            level = 1 if raw.startswith("  - ") or raw.startswith("    - ") else 0
            add_bullet(doc, stripped[2:].strip(), level=level)
            previous_kind = "bullet"
            index += 1
            continue

        match = re.match(r"^(\d+)\.\s+(.*)$", stripped)
        if match:
            add_numbered(doc, match.group(2), match.group(1))
            ordered = int(match.group(1)) + 1
            previous_kind = "number"
            index += 1
            continue

        p = doc.add_paragraph()
        if previous_kind in {"h1", "h2", "h3"}:
            p.paragraph_format.space_before = Pt(2)
        next_line = next(
            (candidate.strip() for candidate in lines[index + 1 :] if candidate.strip()), ""
        )
        if (
            next_line.startswith(">")
            or next_line.startswith("|")
            or next_line.startswith("- ")
            or re.match(r"^\d+\.\s", next_line)
        ):
            # "排不出来时……：" / "典型收益……：" 这类引导句要和后面的列表/引用/表格同页
            p.paragraph_format.keep_with_next = True
        add_inline(p, stripped)
        previous_kind = "paragraph"
        index += 1

    doc.save(TARGET)
    print(f"saved {TARGET}")


if __name__ == "__main__":
    build()
