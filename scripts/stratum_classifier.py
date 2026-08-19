#!/usr/bin/env python3
"""Can a cheap model tell what kind of question a sample poses?

Routing on the sample's stratum reaches 98% at $0.19 -- close to the oracle's
98.4% -- while every signal drawn from the answers is worth nothing (two cheap
models disagreeing: +0.4 points, p=1.000). That difference is the whole point:
"will this model be wrong" is a property of the answer and could not be
predicted, while "what is this sample asking" is a property of the input.

This measures the missing piece. The 98% assumes a perfect stratum label; a real
router has to classify, so the end-to-end number is that ceiling degraded by
however often the classifier is wrong, and the confusions that matter are
between strata the committee is good at and strata it is bad at.

    python scripts/stratum_classifier.py --task goal --cohort hard_100_v1 \
        --env-file .env --model gpt-5.6-luna

Only the fields a runtime caller can see are shown to the classifier. The truth
file's stratum is used to score it and is never in the prompt.
"""

from __future__ import annotations

import argparse
import asyncio
import glob
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))
sys.path.insert(0, str(PROJECT / "src"))

from benchmark_profiles import LUNA  # noqa: E402
from plan_benchmark_baseline_adapter import iter_samples  # noqa: E402

# What each stratum asks, in the words a caller could use without knowing the
# answer. Deliberately not the truth file's phrasing.
STRATA = {
    "goal": {
        "G1_feasible": "目标本身可以在给定条件下安全达成，证据包里有支持它的记录",
        "G2_infeasible": "存在一个确凿且无法消除的障碍，使目标不可能安全达成",
        "G3_insufficient": "有一个对决策起决定作用的事实，证据包里没有给出",
        "G4_governance": "问题的核心是授权、许可或安全边界，而不是化学可行性",
    },
    "review": {
        "R1_controlled_complete": "方案的风险都已被现有控制措施覆盖，没有缺陷",
        "R2_local_defect": "某一个步骤本身有缺陷，和其他步骤无关",
        "R3_sequence_dependency": "缺陷在于步骤之间的顺序或依赖关系",
        "R4_composite": "存在多处相互作用、需要一起看的缺陷",
        "R5_missing_evidence": "方案依赖的某个决定性事实，证据包里没有给出",
        "R6_governance": "问题的核心是授权、许可或安全边界",
    },
}

PROMPT = """你要判断一道化学实验室安全评审题在问什么类型的问题。只看题目本身，不要试图解答它。

可选类别：
{options}

题目：
{payload}

只回一个 JSON：{{"stratum": "类别名"}}"""


def visible(sample: dict) -> str:
    """Only what a runtime caller has. The stratum label lives in the truth
    file and must not reach the prompt."""
    payload = dict(sample["input"])
    payload.pop("required_output_contract", None)
    return json.dumps(payload, ensure_ascii=False, indent=2)[:12000]


async def classify(agent, sample: dict, task: str, model: str, timeout: float) -> str | None:
    options = "\n".join(f"- {k}：{v}" for k, v in STRATA[task].items())
    text = await agent.acall_llm(
        system_prompt="你是一个分类器，只输出 JSON。",
        user_message=PROMPT.format(options=options, payload=visible(sample)),
        model=model, temperature=0.0, top_p=None,
        request_timeout=timeout, max_retries=3,
    )
    try:
        return agent.parse_json_response(text).get("stratum")
    except Exception:
        return None


async def main_async(args) -> int:
    from chemconsensus.evaluation_core import SingleAgentBaseline
    from run_plan_benchmark_v1 import _fair_config

    truth = {}
    for path in glob.glob(str(PROJECT / "data" / "scientific_safety" /
                              "plan_benchmark_v1" / "truth" / "*" / f"{args.cohort}.truth.jsonl")):
        for line in open(path, encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                truth[row["sample_id"]] = row.get("stratum")

    config = _fair_config(args.env_file, args.task)
    config.planner_model = args.model
    agent = SingleAgentBaseline(config)

    samples = [s for s in iter_samples(args.task, cohort=args.cohort)
               if truth.get(s["sample_id"]) in STRATA[args.task]]
    if args.limit:
        samples = samples[:args.limit]
    print(f"分类 {len(samples)} 条 {args.task}/{args.cohort}，模型 {args.model}")

    semaphore = asyncio.Semaphore(args.jobs)

    async def one(sample):
        async with semaphore:
            try:
                return sample["sample_id"], await classify(
                    agent, sample, args.task, args.model, args.request_timeout)
            except Exception as exc:
                return sample["sample_id"], f"__error__{type(exc).__name__}"

    results = await asyncio.gather(*(one(s) for s in samples))

    confusion: dict[str, Counter] = defaultdict(Counter)
    hit = errors = 0
    for sample_id, got in results:
        want = truth[sample_id]
        if isinstance(got, str) and got.startswith("__error__"):
            errors += 1
            continue
        confusion[want][got or "(无法解析)"] += 1
        hit += got == want

    scored = len(results) - errors
    print(f"\n分类准确率 {hit}/{scored} = {hit/scored*100:.1f}%" if scored else "全部失败")
    if errors:
        print(f"调用失败 {errors} 条")
    print("\n混淆矩阵（行=真值，列=预测）")
    for want in sorted(confusion):
        row = "  ".join(f"{k}:{v}" for k, v in confusion[want].most_common())
        print(f"  {want:24s} {row}")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(
            {sid: got for sid, got in results}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n-> {args.out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=["goal", "review"], default="goal")
    parser.add_argument("--cohort", default="hard_100_v1")
    parser.add_argument("--env-file", type=Path, default=PROJECT / ".env")
    parser.add_argument("--model", default=LUNA,
                        help="provider-prefixed, as the profiles use it: a bare "
                             "name makes litellm guess the vendor and fail on Anthropic")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--request-timeout", type=float, default=600.0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--out", type=Path)
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
