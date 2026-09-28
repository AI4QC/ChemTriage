#!/usr/bin/env python3
"""Render the targeted ChemTriage human-review packet as an editable DOCX."""

from __future__ import annotations

import argparse
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


DOC_FONT = "Hiragino Sans GB"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _font(
    run, name: str = DOC_FONT, size: float = 10.5,
    bold: bool = False,
) -> None:
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(0, 0, 0)
    fonts = run._element.get_or_add_rPr().rFonts
    for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{attribute}"), name)


def _clean(text: str) -> str:
    return re.sub(r"[`*_]", "", text).strip()


def _register_document_font(output: Path) -> None:
    """Add the explicit Simplified-Chinese font entry LibreOffice requires."""
    with ZipFile(output, "r") as source:
        members = [(info, source.read(info.filename)) for info in source.infolist()]

    font_table_name = "word/fontTable.xml"
    rewritten: list[tuple[object, bytes]] = []
    for info, payload in members:
        if info.filename == font_table_name:
            ET.register_namespace("w", W_NS)
            root = ET.fromstring(payload)
            names = {
                node.get(f"{{{W_NS}}}name")
                for node in root.findall(f"{{{W_NS}}}font")
            }
            if DOC_FONT not in names:
                font = ET.SubElement(root, f"{{{W_NS}}}font", {f"{{{W_NS}}}name": DOC_FONT})
                ET.SubElement(font, f"{{{W_NS}}}charset", {f"{{{W_NS}}}val": "86"})
                ET.SubElement(font, f"{{{W_NS}}}family", {f"{{{W_NS}}}val": "swiss"})
                ET.SubElement(font, f"{{{W_NS}}}pitch", {f"{{{W_NS}}}val": "variable"})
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


def _response_table(doc: Document) -> None:
    heading = doc.add_paragraph()
    _font(heading.add_run("审核填写区"), size=11.5, bold=True)
    fields = [
        "处理：[ ] 维持当前三题   [ ] 修改记录或条件   [ ] 删除该 mother",
        "最终关系：[ ] approve / escalate / reject 三条关系正确   [ ] 需要调整",
        "修改内容：____________________________________________________________",
        "          ____________________________________________________________",
        "审核依据：____________________________________________________________",
        "          ____________________________________________________________",
    ]
    for text in fields:
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(4)
        _font(paragraph.add_run(text), size=10)


def build(markdown: Path, output: Path) -> None:
    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.65)
    section.left_margin = Inches(0.75)
    section.right_margin = Inches(0.75)

    styles = doc.styles
    for name, size, bold in (("Normal", 10.5, False), ("Title", 19, True),
                             ("Heading 1", 14, True), ("Heading 2", 11.5, True)):
        style = styles[name]
        style.font.name = DOC_FONT
        style.font.size = Pt(size)
        style.font.bold = bold
        style.font.color.rgb = RGBColor(0, 0, 0)
        fonts = style._element.get_or_add_rPr().rFonts
        for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
            fonts.set(qn(f"w:{attribute}"), DOC_FONT)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_after = Pt(4)
    _font(title.add_run("ChemTriage Five Paper Targeted Review"), size=19, bold=True)
    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _font(subtitle.add_run("五篇论文三态数据定向复核"), size=12, bold=True)
    intro = doc.add_paragraph()
    intro.paragraph_format.space_after = Pt(10)
    _font(intro.add_run(
        "请逐篇检查三条记录是否准确表示条件已确认、关键信息不足和明确冲突。"
        "本文件不包含任何模型答案。审核后请同时填写随附 CSV；若需要修改，请在本篇填写区写明。"
    ))

    first_mother = True
    pending_response = False
    for raw in markdown.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if not line or line == "---":
            continue
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            if pending_response:
                _response_table(doc)
            if not first_mother:
                doc.add_page_break()
            first_mother = False
            pending_response = True
            paragraph = doc.add_paragraph(style="Heading 1")
            paragraph.paragraph_format.keep_with_next = True
            _font(paragraph.add_run(_clean(line[3:])), size=14, bold=True)
            continue
        if line.startswith("### "):
            paragraph = doc.add_paragraph(style="Heading 2")
            paragraph.paragraph_format.keep_with_next = True
            paragraph.paragraph_format.space_before = Pt(7)
            paragraph.paragraph_format.space_after = Pt(3)
            _font(paragraph.add_run(_clean(line[4:])), size=11.5, bold=True)
            continue
        if re.match(r"^\d+\. ", line):
            paragraph = doc.add_paragraph()
            paragraph.paragraph_format.left_indent = Inches(0.18)
            paragraph.paragraph_format.first_line_indent = Inches(-0.18)
            paragraph.paragraph_format.space_after = Pt(2)
            _font(paragraph.add_run(_clean(line)))
            continue
        if line.startswith("- "):
            paragraph = doc.add_paragraph(style="List Bullet")
            paragraph.paragraph_format.space_after = Pt(2)
            _font(paragraph.add_run(_clean(line[2:])))
            continue
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(3)
        _font(paragraph.add_run(_clean(line)))
    if pending_response:
        _response_table(doc)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _font(footer.add_run("ChemTriage targeted human review 2026 09 28"), size=8)

    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)
    _register_document_font(output)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--markdown", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.markdown, args.output)
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
