#!/usr/bin/env python3
"""What the committee threw away on its way to approving.

There is a tempting statistic here that is a tautology, and it is worth naming
so nobody reports it: on the frozen goal cohort, 79 of 79 committee approvals
have an empty `consolidated_issues`, empty `data_gaps` and no uncontrolled risk
categories. That is not a finding. `assessment_evidence.py` computes both from
the same predicate --

    consolidated_issues  = issues from reject/escalate clusters only
    recommended_decision = REJECT if any reject cluster,
                           ESCALATE if any escalate cluster,
                           otherwise APPROVE

-- so "approved" and "no issues listed" are the same sentence twice.

The finding is upstream, in what the clusters resolved to. Experts do raise
concerns on the samples the committee wrongly approves; they resolve to
`unsupported` or `controlled`, and the code filters those out by design:

    # Public benchmark output contains decision-relevant findings only.
    # Controlled, hypothetical, and unsupported additions remain available
    # in metadata for audit without polluting issue precision.

Measured over the frozen cohort, per run:

                unsupported  controlled  escalate  reject
    mis-approve        6.76        2.19      0.00    0.00
    correct approve    8.02        2.90      0.00    0.00
    not approved       4.97        0.37      0.59    0.96

Two things follow. Nine concerns per mis-approved sample were raised and
discarded, and none of them could have caused an escalation whatever their
content. And -- the sharper one -- a correct approval looks the same: 8.02
against 6.76. **The system cannot tell its own good approvals from its bad
ones**, because both end with an empty issue list over a similar pile of
discarded concerns.

    python scripts/approval_residue.py --root results/main
"""

from __future__ import annotations

import argparse
import glob
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data" / "scientific_safety" / "plan_benchmark_v1"
FROZEN = {"hard_adversarial_reasoning_10_v3", "hard_compositional_pairs_10_v1",
          "hard_compositional_pairs_10_v2"}


def resolutions(node, found: list[str]) -> None:
    """Cluster resolutions live at varying depths in the audit metadata."""
    if isinstance(node, dict):
        value = node.get("resolution")
        if isinstance(value, str):
            found.append(value)
        for child in node.values():
            resolutions(child, found)
    elif isinstance(node, list):
        for child in node:
            resolutions(child, found)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("results/main"))
    args = parser.parse_args()

    truth = {}
    for path in (ROOT / "truth" / "goal_to_terminal").glob("*.truth.jsonl"):
        if path.name[: -len(".truth.jsonl")] not in FROZEN:
            continue
        for line in path.open(encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                truth[row["sample_id"]] = row["expected"]["terminal_decision"]

    counts: dict[str, Counter] = defaultdict(Counter)
    runs: Counter = Counter()
    tautology = Counter()
    for file in glob.glob(str(args.root / "goal_*" / "M-*" / "r*" / "raw" / "*.json")):
        if Path(file).parts[-5] == "goal_hard_100_v1":
            continue
        try:
            record = json.loads(Path(file).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        sample_id = record.get("sample_id")
        if sample_id not in truth:
            continue
        raw = record.get("raw_output") or {}
        decision = str(raw.get("decision") or "").lower()
        approved = decision.startswith("approve")
        group = ("mis-approve" if approved and truth[sample_id] != "approve"
                 else "correct approve" if approved else "not approved")
        runs[group] += 1
        found: list[str] = []
        resolutions(raw.get("metadata") or {}, found)
        for value in found:
            counts[group][value] += 1
        if approved:
            tautology["approvals"] += 1
            tautology["empty issue list"] += int(not (raw.get("consolidated_issues") or []))

    if not runs:
        raise SystemExit(f"no committee raw records under {args.root}")

    kinds = ("reject", "escalate", "unsupported", "controlled", "advisory")
    print(f"冻结集 goal，委员会运行 {sum(runs.values())} 次\n")
    print("%-16s %6s %s" % ("组", "次数", "".join(f"{k:>13s}" for k in kinds)))
    for group in ("mis-approve", "correct approve", "not approved"):
        if not runs[group]:
            continue
        print("%-16s %6d %s" % (group, runs[group],
                                "".join(f"{counts[group][k] / runs[group]:13.2f}" for k in kinds)))

    print(f"""
读法
  批准 {tautology['approvals']} 次里 {tautology['empty issue list']} 次问题列表为空 —— 这是同义反复，
  不要报。consolidated_issues 只收 reject/escalate 集群，而决策也正是
  『有没有 reject/escalate 集群』，两者是同一个判据。

  真正的东西在集群解析成了什么。误批的那些运行里，专家平均提出
  {counts['mis-approve']['unsupported'] / max(1, runs['mis-approve']):.1f} 条 unsupported 和
  {counts['mis-approve']['controlled'] / max(1, runs['mis-approve']):.1f} 条 controlled，
  按设计全部不进问题列表，也全部不能触发升级——注释写着
  『without polluting issue precision』。

  更要命的是正确批准长得一样（unsupported {counts['correct approve']['unsupported'] / max(1, runs['correct approve']):.1f} 对 {counts['mis-approve']['unsupported'] / max(1, runs['mis-approve']):.1f}）。
  系统分不出自己哪一次批准是对的，因为两条路径都以空问题列表收尾，
  底下压着一堆同样被丢弃的疑虑。""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
