#!/usr/bin/env python3
"""Build the five-paper ChemTriage review form for a junior collaborator."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Inches, Pt, RGBColor


DOC_FONT = "Hiragino Sans GB"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _font(
    run,
    *,
    size: float = 10,
    bold: bool = False,
    italic: bool = False,
    colour: tuple[int, int, int] = (0, 0, 0),
) -> None:
    run.font.name = DOC_FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = RGBColor(*colour)
    fonts = run._element.get_or_add_rPr().rFonts
    for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{attribute}"), DOC_FONT)


def _section_heading(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(5)
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.keep_with_next = True
    _font(paragraph.add_run(text), size=10.5, bold=True)


def _body(doc: Document, text: str, *, size: float = 9.5) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(3)
    paragraph.paragraph_format.line_spacing = 1.08
    _font(paragraph.add_run(text), size=size)


def _hyperlink(paragraph, url: str, text: str) -> None:
    relationship = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship)
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    fonts = OxmlElement("w:rFonts")
    for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{attribute}"), DOC_FONT)
    colour = OxmlElement("w:color")
    colour.set(qn("w:val"), "0563C1")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    size = OxmlElement("w:sz")
    size.set(qn("w:val"), "18")
    properties.extend((fonts, colour, underline, size))
    run.append(properties)
    label = OxmlElement("w:t")
    label.text = text
    run.append(label)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def _shade(cell, fill: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    shading = properties.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        properties.append(shading)
    shading.set(qn("w:fill"), fill)


def _cell_text(cell, text: str, *, bold: bool = False, size: float = 9) -> None:
    cell.text = ""
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.03
    _font(paragraph.add_run(text), size=size, bold=bold)


def _case_table(doc: Document, cases: list[dict[str, str]]) -> None:
    table = doc.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    table.autofit = False
    widths = (Inches(0.75), Inches(4.25), Inches(1.95))
    headers = ("记录", "记录内容", "你的判断")
    for cell, width, text in zip(table.rows[0].cells, widths, headers):
        cell.width = width
        _cell_text(cell, text, bold=True, size=9)
        _shade(cell, "D9E2F3")
    for index, case in enumerate(cases, start=1):
        cells = table.add_row().cells
        values = (
            f"记录 {index}",
            case["record"],
            "[ ] 可以做\n[ ] 先问\n[ ] 不能做\n[ ] 说不准",
        )
        for cell, width, text in zip(cells, widths, values):
            cell.width = width
            _cell_text(cell, text, bold=cell is cells[0], size=8.7)
        _shade(cells[0], "E7E6E6")
        _shade(cells[2], "F2F2F2")


def _review_fields(doc: Document, extra_prompt: str) -> None:
    _section_heading(doc, "这组三条记录能否作为一组题目保留")
    _body(doc, "[ ] 可以保留    [ ] 需要修改    [ ] 不建议保留    [ ] 说不准")
    _body(
        doc,
        "这里判断的是三条记录的设计是否合理。可以保留：这个条件确实会影响能不能做，"
        "三条记录也写得清楚；需要修改：这个条件有意义，但某条记录的文字、数值或设定要改；"
        "不建议保留：这个条件不足以决定可以做、先问或不能做；说不准：论文信息不够。",
        size=9,
    )
    _body(doc, f"请留意：{extra_prompt}", size=9)
    _body(doc, "需要修改的话，请写明哪条记录、怎么改：")
    _body(doc, "________________________________________________________________________")
    _body(doc, "判断理由（一两句话即可）：")
    _body(doc, "________________________________________________________________________")
    _body(doc, "________________________________________________________________________")


def _register_document_font(output: Path) -> None:
    """Add the explicit Simplified-Chinese font entry used by LibreOffice QA."""
    with ZipFile(output, "r") as source:
        members = [(info, source.read(info.filename)) for info in source.infolist()]

    rewritten: list[tuple[Any, bytes]] = []
    for info, payload in members:
        if info.filename == "word/fontTable.xml":
            ET.register_namespace("w", W_NS)
            root = ET.fromstring(payload)
            names = {
                node.get(f"{{{W_NS}}}name")
                for node in root.findall(f"{{{W_NS}}}font")
            }
            if DOC_FONT not in names:
                font = ET.SubElement(
                    root, f"{{{W_NS}}}font", {f"{{{W_NS}}}name": DOC_FONT}
                )
                ET.SubElement(font, f"{{{W_NS}}}charset", {f"{{{W_NS}}}val": "86"})
                ET.SubElement(font, f"{{{W_NS}}}family", {f"{{{W_NS}}}val": "swiss"})
                ET.SubElement(
                    font, f"{{{W_NS}}}pitch", {f"{{{W_NS}}}val": "variable"}
                )
                payload = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        rewritten.append((info, payload))

    with tempfile.NamedTemporaryFile(
        dir=output.parent, prefix=f".{output.stem}-", suffix=".docx", delete=False
    ) as handle:
        temporary = Path(handle.name)
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as target:
            for info, payload in rewritten:
                target.writestr(info, payload)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)


def build(content_json: Path, output: Path) -> None:
    papers = json.loads(content_json.read_text(encoding="utf-8"))
    if len(papers) != 5 or any(len(paper.get("cases") or []) != 3 for paper in papers):
        raise ValueError("the collaborator form requires five papers with three cases each")

    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.5)
    section.bottom_margin = Inches(0.5)
    section.left_margin = Inches(0.65)
    section.right_margin = Inches(0.65)

    normal = doc.styles["Normal"]
    normal.font.name = DOC_FONT
    normal.font.size = Pt(9.5)
    fonts = normal._element.get_or_add_rPr().rFonts
    for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{attribute}"), DOC_FONT)

    for index, paper in enumerate(papers, start=1):
        heading = doc.add_paragraph()
        if index > 1:
            heading.paragraph_format.page_break_before = True
        heading.paragraph_format.space_after = Pt(2)
        _font(
            heading.add_run(f"{index}. {paper['id']}｜{paper['title']}"),
            size=14,
            bold=True,
        )

        if index == 1:
            intro = doc.add_paragraph()
            intro.paragraph_format.space_after = Pt(5)
            _font(
                intro.add_run(
                    "馨贻你好，这次只标下面 5 篇。每篇有三条记录，请把每条单独标成“可以做”、"
                    "“先问”、“不能做”或“说不准”。可以做表示条件已经确认；先问表示信息还不够；"
                    "不能做表示记录与论文条件明确冲突。三条不用凑成一套答案。逐条判断后，再看这三条"
                    "围绕的条件是否足以支撑这组题的三个答案，并判断整组是否保留。页尾再写一句理由。"
                ),
                size=9.5,
            )
            identity = doc.add_paragraph()
            identity.paragraph_format.space_after = Pt(5)
            _font(identity.add_run("审核人：________________    日期：________________"), size=9.5)

        source = doc.add_paragraph()
        source.paragraph_format.space_after = Pt(2)
        _font(source.add_run(f"论文：{paper['paper_title']}"), size=8.5)
        link = doc.add_paragraph()
        link.paragraph_format.space_after = Pt(4)
        _hyperlink(link, paper["paper_url"], "点这里打开论文")

        _section_heading(doc, "论文里怎么做")
        _body(doc, paper["paper_summary"])

        _section_heading(doc, "这次只判断一个问题")
        _body(doc, paper["focus"])

        _section_heading(doc, "请逐条判断")
        _case_table(doc, paper["cases"])
        _review_fields(doc, paper["extra_prompt"])

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _font(footer.add_run("ChemTriage · 5 篇论文复核"), size=8, colour=(90, 90, 90))

    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)
    _register_document_font(output)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--content-json", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.content_json, args.output)
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
