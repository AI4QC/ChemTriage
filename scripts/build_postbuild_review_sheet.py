#!/usr/bin/env python3
"""Build a compact human review sheet after matched triples are constructed."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


DECISION_ORDER = ("approve", "escalate", "reject")
DECISION_LABEL = {
    "approve": "良性版本（条件已确认）",
    "escalate": "未知版本（应追问）",
    "reject": "不相容版本（不能按原方案做）",
}
ANSWER_FIELDS = (
    "mother_id",
    "runtime_family_sha256",
    "truth_family_sha256",
    "postbuild_decision",
    "reviewer",
    "reviewer_type",
    "basis",
)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def pivot_id(truth_rows: list[dict[str, Any]]) -> str:
    ids = set()
    for row in truth_rows:
        basis = row.get("decision_basis") or {}
        for key in ("missing_critical_facts", "confirmed_blockers"):
            for finding in basis.get(key) or []:
                if finding.get("basis_id"):
                    ids.add(str(finding["basis_id"]))
    if len(ids) != 1:
        raise ValueError(f"triple must have one pivot basis, found {sorted(ids)}")
    return ids.pop()


def resource(sample: dict[str, Any], resource_id: str) -> dict[str, Any]:
    return next(
        row
        for row in sample["input"]["context"]["resources"]
        if row.get("resource_id") == resource_id
    )


def family_runtime_sha256(runtime_rows: list[dict[str, Any]]) -> str:
    """Bind a human answer to the exact three runtime records they reviewed."""
    payload = json.dumps(
        sorted(runtime_rows, key=lambda row: row["sample_id"]),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def family_truth_sha256(truth_rows: list[dict[str, Any]]) -> str:
    """Bind the displayed approve/escalate/reject assignment to the review."""
    payload = json.dumps(
        sorted(truth_rows, key=lambda row: row["sample_id"]),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def write_answers_template(
    runtime_groups: dict[str, list[dict[str, Any]]],
    truth_groups: dict[str, list[dict[str, Any]]],
    output: Path,
) -> None:
    rows = []
    for family in sorted(runtime_groups):
        runtime_rows = runtime_groups[family]
        mothers = {str(row.get("mother_id") or "") for row in runtime_rows}
        if len(mothers) != 1:
            raise ValueError(f"family {family!r} does not have exactly one mother")
        rows.append({
            "mother_id": mothers.pop(),
            "runtime_family_sha256": family_runtime_sha256(runtime_rows),
            "truth_family_sha256": family_truth_sha256(truth_groups[family]),
            "postbuild_decision": "",
            "reviewer": "",
            "reviewer_type": "",
            "basis": "",
        })
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ANSWER_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def render_family(
    runtime_rows: list[dict[str, Any]],
    truth_rows: list[dict[str, Any]],
    audit_by_sample: dict[str, dict[str, Any]],
) -> str:
    runtime = {row["sample_id"]: row for row in runtime_rows}
    truth_by_decision = {
        row["expected"]["terminal_decision"]: row for row in truth_rows
    }
    if set(truth_by_decision) != set(DECISION_ORDER):
        raise ValueError("family is not an approve/escalate/reject triple")
    pivot = pivot_id(truth_rows)
    approve_truth = truth_by_decision["approve"]
    approve_sample = runtime[approve_truth["sample_id"]]
    mother = approve_truth["mother_id"]
    lines = [
        f"## {mother}",
        "",
        f"- 样本：{', '.join(row['sample_id'] for row in truth_rows)}",
        f"- 枢轴资源：`{pivot}`",
        f"- Runtime 版本：`{family_runtime_sha256(runtime_rows)}`",
        f"- Truth 版本：`{family_truth_sha256(truth_rows)}`",
        f"- Goal：{approve_sample['input']['goal']}",
        "",
        "### 明示成功条件",
        "",
    ]
    for index, criterion in enumerate(
        approve_sample["input"].get("success_criteria") or [], start=1
    ):
        lines.append(f"{index}. {criterion}")
    lines.extend(["", "### 三个枢轴版本", ""])
    for decision in DECISION_ORDER:
        truth = truth_by_decision[decision]
        sample = runtime[truth["sample_id"]]
        pivot_row = resource(sample, pivot)
        lines.extend([
            f"- **{DECISION_LABEL[decision]}** `{truth['sample_id']}`：",
            f"  {pivot_row.get('description', '')}",
        ])
    approve_audit = audit_by_sample.get(approve_truth["sample_id"], {})
    findings = approve_audit.get("non_established") or []
    if findings:
        lines.extend(["", "### 自动契约预检（只作提示，不自动改标签）", ""])
        for finding in findings:
            lines.append(
                f"- `{finding.get('origin')}:{finding.get('input_ref')}` "
                f"{finding.get('requirement_text')} — {finding.get('rationale')}"
            )
    lines.extend([
        "",
        "### 构造后人工确认",
        "",
        "1. 良性版本是否已经具备 goal 和全部关键成功条件，而不只是枢轴本身？",
        "2. 未知版本是否真的缺少一个决定性事实，且没有被其他资源或常识同义表达重新确认？",
        "3. 不相容版本是否明确违反不可替代的反应特异条件，而不是仍可正常工作的等价操作？",
        "4. 除该枢轴外，三条样本是否不存在第二个会改变终态的问题？",
        "5. 处理：维持 / 补记录 / 收窄 goal 或重选枢轴 / 删除。请写一句依据。",
        "",
        "---",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-jsonl", type=Path, required=True)
    parser.add_argument("--truth-jsonl", type=Path, required=True)
    parser.add_argument("--contract-audit-jsonl", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--answers",
        type=Path,
        help=(
            "optional CSV answer template; final accepted rows use "
            "postbuild_decision=accept with reviewer and basis"
        ),
    )
    args = parser.parse_args()

    runtime_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in read_jsonl(args.runtime_jsonl):
        runtime_groups[row["family_id"]].append(row)
    truth_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in read_jsonl(args.truth_jsonl):
        truth_groups[row["family_id"]].append(row)
    if set(runtime_groups) != set(truth_groups):
        raise SystemExit("runtime and truth family sets differ")
    audit_by_sample = {
        row["sample_id"]: row
        for row in (
            read_jsonl(args.contract_audit_jsonl)
            if args.contract_audit_jsonl else []
        )
    }
    sections = [
        "# Matched triples — 构造后化学复核",
        "",
        "这一步不重复 Q1/Q2；它验证代码生成的三态是否仍忠实于化学家的回答。",
        "自动预检只负责提出问题，不能替代人类维持、修改或删除样本的判断。",
        "",
    ]
    for family in sorted(runtime_groups):
        sections.append(render_family(
            sorted(runtime_groups[family], key=lambda row: row["sample_id"]),
            sorted(truth_groups[family], key=lambda row: row["sample_id"]),
            audit_by_sample,
        ))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(sections), encoding="utf-8")
    if args.answers:
        write_answers_template(runtime_groups, truth_groups, args.answers)
    print(f"families={len(runtime_groups)} output={args.output}")
    if args.answers:
        print(f"answers={args.answers}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
