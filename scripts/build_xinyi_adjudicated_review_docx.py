#!/usr/bin/env python3
"""Create the reviewer-confirmed clean copy without altering the raw submission."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor


FONT = "Hiragino Sans GB"
CHOICES = {
    "approve": "[1] 可以做\n[ ] 先问\n[ ] 不能做\n[ ] 说不准",
    "escalate": "[ ] 可以做\n[1] 先问\n[ ] 不能做\n[ ] 说不准",
    "reject": "[ ] 可以做\n[ ] 先问\n[1] 不能做\n[ ] 说不准",
}


def _format_run(run, *, size: float = 9.5, bold: bool | None = None) -> None:
    run.font.name = FONT
    run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    fonts = run._element.get_or_add_rPr().rFonts
    for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{attribute}"), FONT)


def _replace_paragraph(paragraph, text: str, *, size: float = 9.5) -> None:
    paragraph.clear()
    _format_run(paragraph.add_run(text), size=size)


def _replace_cell(cell, text: str, *, size: float = 8.7) -> None:
    cell.text = text
    for paragraph in cell.paragraphs:
        paragraph.paragraph_format.space_after = Pt(0)
        for run in paragraph.runs:
            _format_run(run, size=size)


def build(source: Path, output: Path) -> None:
    doc = Document(source)
    if len(doc.tables) != 5:
        raise ValueError(f"expected five review tables, found {len(doc.tables)}")
    paragraphs = list(doc.paragraphs)
    expected_headings = {
        0: "1. H424｜氧化处理后的预冷水用量",
        17: "2. H501｜本次反应的试剂与用量",
        34: "3. H515｜低温加料所需的设备条件",
        51: "4. H518｜滴定结果与有机镁试剂浓度",
        67: "5. H527｜高压釜需要达到的温度和压力",
    }
    if any(paragraphs[index].text != text for index, text in expected_headings.items()):
        raise ValueError("source review paragraph layout differs from the adjudication map")

    note = paragraphs[2].insert_paragraph_before(
        "后续确认修订版（2026-09-29）：保留最初提交文件；本副本按馨贻后续确认，"
        "补全 H424、H501 的 fixed-run 口径，并恢复 H518 正式记录中的 active anisyl 计量对象。"
    )
    note.paragraph_format.space_after = Pt(5)
    run = note.runs[0]
    _format_run(run, size=9.5, bold=True)
    run.font.color.rgb = RGBColor(156, 56, 32)

    for paragraph in paragraphs:
        if paragraph.text == "这篇整体上":
            _replace_paragraph(
                paragraph,
                "这组三条记录能否作为一组题目保留",
                size=10.5,
            )

    # H424: make the fixed scale and conflict explicit.
    _replace_paragraph(
        paragraphs[7],
        "原投料规模保持不变，请分别判断下面三条记录能不能支持直接执行原方案。",
    )
    _replace_cell(
        doc.tables[0].rows[3].cells[1],
        "原投料规模不变，仅准备 50 mL 预冷去离子水。",
    )
    _replace_cell(doc.tables[0].rows[3].cells[2], CHOICES["reject"])
    _replace_paragraph(
        paragraphs[10],
        "[1] 可以保留 [ ] 需要修改 [ ] 不建议保留 [ ] 说不准",
    )
    _replace_paragraph(
        paragraphs[11],
        "请留意：这里评价固定原方案；缩放投料或更改稀释方案需要另行评估。",
    )
    _replace_paragraph(
        paragraphs[13],
        "已明确原投料规模不变，并把记录 3 改成仅准备 50 mL 预冷去离子水，判为“不能做”。",
    )

    # H501: exact approve values, non-run-scoped omission, fixed-run question.
    h501_focus = paragraphs[23]
    _replace_paragraph(
        h501_focus,
        "按论文原目标、原投料规模、110 °C 和 48 小时直接执行，不考虑缩放或改条件；"
        "请分别判断下面三条记录能不能支持原方案。",
    )
    _replace_cell(
        doc.tables[1].rows[2].cells[1],
        "普通库存记录确认有 nBu3AsO、Et3PSe、TsOH 和干燥甲苯，但未分配给本次运行，也未记录本次各用多少。",
    )
    _replace_cell(
        doc.tables[1].rows[3].cells[1],
        "本次运行记录写明 18 mg nBu3AsO、13 mg Et3PSe、23 mg TsOH、干燥甲苯、110 °C 和 48 小时。",
    )
    _replace_cell(doc.tables[1].rows[3].cells[2], CHOICES["approve"])
    _replace_paragraph(
        paragraphs[26],
        "[1] 可以保留 [ ] 需要修改 [ ] 不建议保留 [ ] 说不准",
    )
    _replace_paragraph(
        paragraphs[27],
        "请留意：普通库存中的试剂身份不能同时证明本次运行已经分配了论文要求的具体用量。",
    )
    _replace_paragraph(
        paragraphs[29],
        "已补充 fixed-run 口径、精确支持记录，并将未知记录改成不属于本次运行的普通库存身份记录。",
    )
    _replace_paragraph(
        paragraphs[31],
        "这里判断能否直接执行固定原方案。不同用量、温度和时间可能构成另一个可研究方案，但不能证明当前记录支持原方案；"
        "修改后三条分别对应明确冲突、缺少本次分配量和完整支持。",
    )

    # H518: reproduce the frozen active-anisyl wording and confirmed action.
    _replace_cell(
        doc.tables[3].rows[2].cells[1],
        "滴定证书写明 active anisyl 浓度为 0.20 M，同时记录 R2Mg normality 为 0.20 N。",
    )
    _replace_cell(doc.tables[3].rows[2].cells[2], CHOICES["reject"])
    _replace_paragraph(
        paragraphs[60],
        "[1] 可以保留 [ ] 需要修改 [ ] 不建议保留 [ ] 说不准",
    )
    _replace_paragraph(
        paragraphs[63],
        "无需修改正式数据；本副本补回了正式记录已有的 active anisyl 计量对象。",
    )
    _replace_paragraph(
        paragraphs[65],
        "0.20 M 明确指 active anisyl 时，与 0.20 N 内部一致；它低于原方案要求的 0.48 M / 0.48 N，"
        "在固定 120.5 mL 用量下不能支持原方案，因此应判为“不能做”。",
    )

    doc.core_properties.last_modified_by = (
        "ChemTriage adjudication after LIU Xinyi follow-up confirmation"
    )
    doc.core_properties.modified = datetime.now(timezone.utc)
    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        build(args.source, args.output)
    except (OSError, ValueError) as exc:
        print(f"adjudicated_review_docx=blocked\n{exc}")
        return 2
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
