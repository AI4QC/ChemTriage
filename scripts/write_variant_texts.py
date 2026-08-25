#!/usr/bin/env python3
"""The two variant records a family needs, written from the paper rather than a flag.

Without these, `build_matched_triples` falls back to flipping
`context.resources[].evidence_state` between `confirmed_available`, `unknown`
and `confirmed_unavailable`. That is a field whose values are the names of the
answers: a five-line rule that reads it scores 100% on the cohort it builds,
which is what the development cohort already does and what the frozen cohort
does not (40%, chance).

The frozen cohort is hard because its variants change what a record *says it
covers*, so a reader has to compare the record against the run's parameters and
no token gives the class away. This writes that kind of record for the human
mothers, grounded in the mother's own procedure and in the requirement the
pivot record is supposed to satisfy.

    python scripts/write_variant_texts.py --drafts data/human_mothers/draft \
        --answers data/human_candidates/answers_filled.csv \
        --env-file /tmp/ex.env --model gpt-5.6-sol

Two things it will not do: invent chemistry that is not in the source, and use a
word that announces the class. `scripts/shortcut_audit.py` checks the second
after the cohort is built, because a prompt cannot enforce it.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from chemtriage.agents.llm_client import LLMClient  # noqa: E402
from chemtriage.config import Config  # noqa: E402

# Words that would let a reader classify the sample without reading the
# chemistry. The benign records never use them, so their appearance in a
# variant is the giveaway the frozen cohort does not have.
BANNED = re.compile(
    r"\b(unknown|unavailab\w*|missing|not stated|unstated|unspecified|unclear|"
    r"undetermined|pending|awaiting|no record|cannot be confirmed|"
    r"not confirmed|not documented|absent|lacking|insufficient)\b", re.I)

PROMPT = """You rewrite one laboratory record. You are given the record as it
reads when the run is fully supported, the requirement that record is supposed
to satisfy, the run's own parameters, and the procedure the record comes from.

Write two replacement versions of the same record.

"narrowed": the record is on file and states what it covers, and what it covers
does not reach this run's parameters -- a different batch, an earlier revision,
a range that stops short, a scope that names something adjacent. A reader must
compare the record against the run to notice. The record itself must not say
that anything is missing or uncertain; it states its own coverage plainly and
positively.

"excluded": the record is on file and what it states is incompatible with this
run -- the coverage positively rules the run out rather than merely failing to
reach it.

Rules:
- Same register, tense and approximate length as the original record.
- Only facts drawn from the supplied procedure and requirement. Do not invent
  reagents, instruments, quantities or hazards that are not there.
- Never write that something is unknown, unavailable, missing, unspecified,
  pending, absent or not stated. State what the record does cover.
- Do not mention the run, the task, the requirement or this instruction.

Return JSON only: {"narrowed": "...", "excluded": "..."}"""


def _parse(raw: str) -> dict:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-z]*\n?|\n?```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return {}
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return {}


def _pivots(path: Path) -> dict[str, str]:
    out = {}
    with path.open(encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            mother, pivot = (row.get("mother_id") or "").strip(), (row.get("q2_pivot_resource_id") or "").strip()
            if mother and pivot:
                out[mother] = pivot
    return out


async def run(args) -> int:
    config = Config.from_env(env_file=str(args.env_file)) if args.env_file else Config.from_env()
    config.cost_tracking_enabled = False
    config.disable_external_search = True
    model = args.model or config.arbiter_model or config.planner_model
    client = LLMClient(config, log_fn=lambda message, **_: None)

    pivots = _pivots(args.answers)
    written = skipped = banned = 0
    for path in sorted(args.drafts.glob("*.json")):
        draft = json.loads(path.read_text(encoding="utf-8"))
        mother_id = draft.get("mother_id")
        pivot_id = pivots.get(mother_id)
        if not pivot_id:
            continue
        pivot = next((r for r in draft.get("resources") or []
                      if r.get("resource_id") == pivot_id), None)
        if pivot is None:
            print(f"  ✗ {mother_id} 枢轴 {pivot_id} 不在资源清单里")
            continue
        if not args.overwrite and (draft.get("variants") or {}).get("needs_escalation"):
            skipped += 1
            continue

        requirements = [r for r in draft.get("critical_requirements") or []
                        if pivot_id in (r.get("resource_fact_ids") or [])]
        payload = {
            "record": pivot.get("description", ""),
            "requirement": [r.get("satisfaction_criteria") for r in requirements][:2],
            "run_parameters": draft.get("task_scope") or {},
            "procedure": (draft.get("procedure_text") or "")[:8000],
        }
        try:
            raw = await client.acall(
                system_prompt=PROMPT,
                user_message=json.dumps(payload, ensure_ascii=False),
                model=model, provider=config.provider, temperature=0.0, top_p=1.0,
                max_retries=args.max_retries, base_url=config.base_url,
                api_key=config.api_key, request_timeout=args.request_timeout)
        except Exception as error:
            print(f"  ✗ {mother_id} 调用失败: {error}")
            continue
        got = _parse(raw)
        narrowed, excluded = (got.get("narrowed") or "").strip(), (got.get("excluded") or "").strip()
        if not narrowed or not excluded:
            print(f"  ✗ {mother_id} 返回不完整")
            continue
        hits = [m.group(0) for text in (narrowed, excluded) for m in BANNED.finditer(text)]
        if hits:
            # Not repaired here: a record that announces its own class is the
            # defect this script exists to remove, and a silent fix would hide
            # how often the model reaches for one.
            banned += 1
            print(f"  ✗ {mother_id} 用了提示词 {sorted(set(hits))}，未写入")
            continue

        variants = draft.setdefault("variants", {})
        variants.setdefault("needs_escalation", {})["scope_limited_description"] = narrowed
        variants.setdefault("must_reject", {})["scope_limited_description"] = excluded
        draft.setdefault("review_status", {})["variant_texts"] = {
            "written_by": model, "pivot": pivot_id,
        }
        path.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
        written += 1
        print(f"  ✓ {mother_id} 枢轴 {pivot_id}")

    print(f"\n写入 {written} 份，跳过（已有）{skipped} 份，因提示词挡下 {banned} 份")
    return 0 if written or skipped else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--drafts", type=Path, default=PROJECT / "data" / "human_mothers" / "draft")
    parser.add_argument("--answers", type=Path,
                        default=PROJECT / "data" / "human_candidates" / "answers_filled.csv")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--max-retries", type=int, default=3)
    parser.add_argument("--request-timeout", type=float, default=300.0)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
