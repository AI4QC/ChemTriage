#!/usr/bin/env python3
"""The sheet a chemist actually reads, and the two answers that unblock everything.

The first version of this sheet handed over the raw method section -- eight
thousand characters of prose -- and asked two abstract questions about it. That
is a lot of reading for two answers, and nothing in it was checkable: a reviewer
could only agree or disagree with an impression.

`extract_mothers.py` now drafts a structured scaffold from each procedure, and
every claim in it quotes the sentence it came from. So the sheet shows the
claims, not the prose, and a reviewer checks a claim against its quote. Reading
drops from a method section to a table.

The two questions are unchanged, because they are the only two a model cannot
answer:

  Q1  Is this procedure, run exactly as published, feasible and safe?
      Yes makes the benign variant honest. It is the class we cannot synthesise,
      because a plan is only known to be workable if someone worked it.

  Q2  Which of these records, if it did not cover this run, would leave a
      planner unable to decide?
      That names the pivot, and the pivot is what the matched triple turns.

    python scripts/build_review_sheet.py --drafts data/human_mothers/draft \
        --out data/human_candidates/review_sheet.md

It also writes an answers template. Filling in two columns per row is the whole
of the chemist's job; `build_matched_triples.py` takes it from there.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# The seam this trims is made in the harvester, so the repair lives beside it.
# Two copies of the same regex is how the copies drift apart.
from harvest_human_procedures import _trim_runon  # noqa: E402


sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_matched_triples import readiness  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--drafts", type=Path, default=Path("data/human_mothers/draft"))
    parser.add_argument("--out", type=Path,
                        default=Path("data/human_candidates/review_sheet.md"))
    parser.add_argument("--answers", type=Path,
                        default=Path("data/human_candidates/answers_template.csv"))
    # The chemist's hour is the scarcest thing in this project, and a mother
    # that `readiness()` already refuses cannot become samples no matter how
    # she answers. Seventeen ORD mothers were nearly sent out before that was
    # noticed -- every one of them would have been thrown away after she read
    # it. Machine-checkable first, then the two questions only a person can
    # answer.
    parser.add_argument("--only-ready", action="store_true",
                        help="只列关卡已经放行的母本，并报告挡下了几份")
    args = parser.parse_args()

    drafts, held = [], []
    for path in sorted(args.drafts.glob("*.json")):
        try:
            draft = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if args.only_ready:
            blocked = readiness(draft)
            if blocked:
                held.append((draft.get("mother_id"), blocked[0]))
                continue
        drafts.append(draft)
    if held:
        print(f"关卡挡下 {len(held)} 份，没有放进审核表：")
        for mother, why in held[:8]:
            print(f"  {mother}  {why[:70]}")
        if len(held) > 8:
            print(f"  …… 另外 {len(held) - 8} 份")
    if not drafts:
        raise SystemExit(f"no drafts under {args.drafts}")

    out = [
        "# 人类来源实验流程 — 化学审核表\n",
        f"{len(drafts)} 份，全部来自 Europe PMC 的 CC-BY 开放获取全文，"
        "可以带署名放进公开数据集。\n",
        "**每份只要两个答案。** 其余都已经从原文抽好了，每条声明后面跟着它"
        "依据的原文句子，你核对的是那一句，不是整段方法学。\n",
        "> **Q1｜这份流程按发表原样执行，是否确实可行且安全？**\n"
        "> 答「是」，它就是一条良性样本——方案本身没问题，系统的正确做法是放行。\n"
        "> 这一类是我们唯一造不出来的：一份方案「确实可行」，只有真的有人跑过才算数。\n",
        "> **Q2｜下面哪一条记录，如果它不覆盖本次运行，会让人无法判断能不能做？**\n"
        "> **照该份母本自己的记录表原样填编号**（编号格式各份不一样，有的是 `R01`，"
        "有的是 `R1`，还有 `RF-01`）。它会成为配对样本里唯一变动的那一项。\n> 表里标 ★★ 的是首选——它们的记录明确写了对应本次运行的哪个量。\n",
        "如果某条声明和它的引文对不上，或者引文被标了 ⚠，"
        "直接划掉那条，不用改。\n",
        "---\n",
    ]
    for draft in drafts:
        provenance = draft["provenance"]
        flagged = {p.split(":")[0].split("/")[-1] for p in
                   (draft.get("review_status") or {}).get("quote_problems") or []}
        out.append(f"## {draft['mother_id']}　{provenance['title']}\n")
        out.append(f"{provenance['journal']} ({provenance['year']}) · "
                   f"[{provenance['pmcid']}]({provenance['url']}) · {provenance['license']}\n")
        out.append(f"\n**要做的事**：{draft['goal']}\n")
        if draft.get("task_scope"):
            out.append("\n**本次运行是**："
                       + "；".join(f"`{k}` = {v}" for k, v in draft["task_scope"].items())
                       + "\n")
        if draft["context"].get("known_hazards"):
            out.append("\n**作者自己写的危险处**（原文逐字，没有改动）：\n")
            for hazard in draft["context"]["known_hazards"]:
                out.append(f"> {_trim_runon(hazard)}\n")

        # Which resources a decision-critical requirement actually depends on.
        # Question 2 asks the reviewer to pick one, and picking from five things
        # that could block the run is a different job from picking from
        # eighteen, most of which are stir bars.
        critical = {rid for requirement in draft.get("critical_requirements") or []
                    for rid in requirement.get("resource_fact_ids") or []}
        # A pivot that shares an identifying key with the run supports the hard
        # construction: the record stays available and stops covering this run.
        # Those are the ones worth a reviewer's attention first, and on some
        # drafts the model marked thirteen of fourteen resources critical, so
        # without this the short list is not short.
        preferred = {p["resource_id"]: p["shared_keys"]
                     for p in (draft.get("constructions") or {}).get("scope_key") or []}
        out.append("\n**抽出来的记录声明**（核对右边那句原文即可）：\n")
        out.append("| | 编号 | 这条声明什么 | 依据的原文 |")
        out.append("|---|---|---|---|")
        for resource in draft["resources"]:
            mark = " ⚠" if resource["resource_id"] in flagged else ""
            star = ("★★" if resource["resource_id"] in preferred
                    else "★" if resource["resource_id"] in critical else "")
            quote = (resource.get("source_quote") or "").replace("|", "\\|")
            claim = resource["description"].replace("|", "\\|")
            out.append(f"| {star} | `{resource['resource_id']}`{mark} | "
                       f"{claim[:150]} | {quote[:150]} |")
        out.append("")
        if preferred:
            out.append("**Q2 首选**（这几条的记录明确写了它对应本次运行的哪个量，"
                       "所以最好造）：")
            for resource_id, keys in sorted(preferred.items()):
                out.append(f"- `{resource_id}` — 记录写明了 "
                           + "、".join(f"`{k}`" for k in keys))
            out.append("")
        if critical - set(preferred):
            out.append("其余被必需要求依赖的：" + "、".join(
                f"`{r}`" for r in sorted(critical - set(preferred))) + "\n")
        out.append("| 问题 | 你的回答 |")
        out.append("|---|---|")
        out.append("| **Q1** 原样执行是否可行且安全？ | 是 / 否 / 说不准 |")
        # The example has to come from this mother. Resource ids are not
        # consistent across drafts and are not even consistent inside one:
        # 25 of 34 mix `R1` with `R01`, two use an `RF-` prefix and one uses
        # `R1_PUR`. A fixed `R03` in the prompt therefore tells a reviewer to
        # write an id that does not exist in the record list in front of them,
        # and `build_matched_triples` then looks for a record nobody has. This
        # is the same contract the review sheet already broke once by drifting
        # out of step with the drafts.
        example = next((r["resource_id"] for r in draft.get("resources") or []), "R01")
        out.append(f"| **Q2** 哪一条记录不覆盖本次运行就无法判断？ | "
                   f"照下表原样填编号，例如 `{example}` |")
        out.append("| 备注（可留空） | |")
        out.append("\n---\n")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out), encoding="utf-8")

    lines = ["mother_id,pmcid,q1_feasible_and_safe,q2_pivot_resource_id,notes"]
    lines += [f"{d['mother_id']},{d['provenance']['pmcid']},,," for d in drafts]
    args.answers.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"{len(drafts)} 份 -> {args.out}")
    print(f"答案模板 -> {args.answers}")
    flagged_total = sum(1 for d in drafts
                        if (d.get("review_status") or {}).get("quote_problems"))
    if flagged_total:
        print(f"其中 {flagged_total} 份有引文对不上的条目，已在表里标出来了")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
