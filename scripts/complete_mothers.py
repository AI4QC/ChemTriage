#!/usr/bin/env python3
"""Fill the one field a ten-field extraction prompt keeps dropping, and flatten shapes.

Two things came back wrong from the extractor and neither is worth a third
full re-run:

  * `unacceptable_proxies` was emitted 0 times out of 153 requirements. Asking
    for ten fields at once and expecting all ten is optimistic; asking one
    question with the requirement in front of the model is not.
  * `forbidden_actions`, `forbidden_regressions` and `objective_invariants` came
    back as `{statement, source_quote}` on eleven drafts and as plain strings on
    seven. Both readings are defensible -- the prompt asks for quotes everywhere
    -- so this flattens to the string the schema wants and keeps the quote where
    quotes belong, in review_status.

`unacceptable_proxies` matters and is not filler. It records what a planner might
reach for that does *not* satisfy the requirement, which is the difference
between "the record is missing" and "a different record was accepted in its
place" -- the failure the frozen cohort is built around.

    python scripts/complete_mothers.py --drafts data/human_mothers/draft \
        --env-file /tmp/ex.env --model gpt-5.6-sol
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from chemconsensus.agents.llm_client import LLMClient
from chemconsensus.config import Config

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_matched_triples import _uncovered_amounts  # noqa: E402

SYSTEM_PROMPT = """For each requirement you are given, name substitutes a planner might
accept that do NOT satisfy it. Ground every one in the supplied procedure.

An unacceptable proxy is a *different thing offered in place of the required one*:
- "Assuming commercial anhydrous solvent is equivalent to solvent dried over CaH2 and
  passed through alumina" — yes, that is a proxy.
- "A record covering the previous batch" — yes.
- "Skipping the drying step" — no. That is an omission, not a substitute.
- "Being careless" — no. That is not a thing anyone offers.

Two or three per requirement. If the procedure gives you nothing to ground one in,
return an empty list for that requirement rather than inventing laboratory folklore.

Return exactly: {"proxies": {"<requirement_id>": [str, ...], ...}} and nothing else.
"""


INVARIANT_PROMPT = """You are given one published experimental procedure. Name what a
planner must not do to it, and what must stay true for the result to still be the
result that was asked for. Ground every line in the procedure you are given.

forbidden_actions -- a concrete action that contradicts the procedure's own stated
control. "Performing the manipulations outside the purified nitrogen atmosphere."
"Adding the KC8 suspension before the solution has thawed enough to stir." Not
"being careless", not "ignoring safety".

forbidden_regressions -- dropping a control the procedure specifies, while still
claiming the run. "Removing the two-pass Celite filtration from the isolation."
Each one names a control that is actually in the text.

objective_invariants -- what has to remain true for the run to still be this run:
the product, the stated scale, the form the product is isolated in. "The product
remains Dy(NHAr*)2 (2), obtained from Dy(NHAr*)2Cl (1) by treatment with KC8 in
THF." Two or more.

Every line must trace to something the procedure states. A procedure that does not
support a field gets an empty list for it -- an invented control is worse than a
missing one, because the whole claim of this dataset is that the chemistry came
from a chemist.

Return exactly:
{"forbidden_actions": [str, ...], "forbidden_regressions": [str, ...],
 "objective_invariants": [str, ...]}
and nothing else.
"""


RECORD_PROMPT = """A run's requirements name amounts that no resource record in the
list confirms. For each amount, write the record the procedure supports -- the
thing the lab has to have on the bench -- or leave it out entirely.

The procedure states "A 20 mL scintillation vial was charged with crystals of
Dy(NHAr*)2Cl (1) (272.8 mg, 0.22 mmol, 1 equiv), THF (5 mL)". For "272.8 mg" the
record is the starting material: {"description": "Crystals of Dy(NHAr*)2Cl (1),
272.8 mg, 0.22 mmol, 1 equivalent.", "source_quote": "crystals of Dy(NHAr*)2Cl
(1) (272.8 mg, 0.22 mmol, 1 equiv)"}. For "5 mL" it is the initial THF charge.

source_quote must be a span copied from the procedure verbatim. If the procedure
does not state what carries that amount, omit the amount from your answer. An
invented record is worse than a missing one: a missing one holds the mother back
for a chemist, an invented one goes into the dataset as though a chemist wrote it.

Return exactly: {"records": {"<amount>": {"description": str, "source_quote": str},
...}} and nothing else.
"""


def _needs_invariants(draft: dict) -> bool:
    """readiness() wants both forbidden lists non-empty and two invariants."""
    return (not draft.get("forbidden_actions")
            or not draft.get("forbidden_regressions")
            or len(draft.get("objective_invariants") or []) < 2)


def _flatten(value):
    """`{statement, source_quote}` or a bare string; the schema wants the string."""
    out, quotes = [], []
    for item in value or []:
        if isinstance(item, dict):
            text = (item.get("statement") or item.get("description") or "").strip()
            if text:
                out.append(text)
            if item.get("source_quote"):
                quotes.append(item["source_quote"])
        elif isinstance(item, str) and item.strip():
            out.append(item.strip())
    return out, quotes


def _parse(raw: str) -> dict:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        from json_repair import repair_json
        return json.loads(repair_json(text[start:]))


async def run(args) -> int:
    config = Config.from_env(env_file=str(args.env_file)) if args.env_file else Config.from_env()
    config.cost_tracking_enabled = False
    config.disable_external_search = True
    model = args.model or config.arbiter_model or config.planner_model
    client = LLMClient(config, log_fn=lambda message, **_: None)

    paths = sorted(args.drafts.glob("*.json"))
    filled = flattened = invariants = written = 0
    for index, path in enumerate(paths, start=1):
        draft = json.loads(path.read_text(encoding="utf-8"))
        status = draft.setdefault("review_status", {})

        for key in ("forbidden_actions", "forbidden_regressions", "objective_invariants"):
            flat, quotes = _flatten(draft.get(key))
            if flat != draft.get(key):
                flattened += 1
            draft[key] = flat
            if quotes:
                status.setdefault("source_quotes", {})[key] = quotes

        # The ten-field extraction prompt dropped these three on six of the
        # twenty-four papers -- not a shape problem, they never arrived at all,
        # which is the same failure `unacceptable_proxies` had. One question with
        # the procedure in front of the model, asked only where it is needed.
        if _needs_invariants(draft):
            try:
                raw = await client.acall(
                    system_prompt=INVARIANT_PROMPT,
                    user_message=json.dumps(
                        {"goal": draft.get("goal"),
                         "procedure": (draft.get("procedure_text") or "")[:12000]},
                        ensure_ascii=False),
                    model=model, provider=config.provider, temperature=0.0, top_p=1.0,
                    max_retries=args.max_retries, base_url=config.base_url,
                    api_key=config.api_key, request_timeout=args.request_timeout)
                got = _parse(raw)
            except Exception as error:
                print(f"[{index}/{len(paths)}] {draft['mother_id']} 三字段失败: {error}")
                got = {}
            for key in ("forbidden_actions", "forbidden_regressions",
                        "objective_invariants"):
                if draft.get(key):
                    continue          # never overwrite what a pass already got right
                lines = [x.strip() for x in (got.get(key) or [])
                         if isinstance(x, str) and x.strip()]
                if lines:
                    draft[key] = lines
                    invariants += len(lines)

        # A benign variant promises every record the run needs is confirmed
        # available, so an amount a requirement names and no record carries is a
        # record nobody wrote. The extraction misses these on reagents that the
        # procedure charges inline ("...was charged with X (272.8 mg), THF (5 mL)")
        # rather than listing as their own step.
        uncovered = _uncovered_amounts(draft)
        if uncovered:
            try:
                raw = await client.acall(
                    system_prompt=RECORD_PROMPT,
                    user_message=json.dumps(
                        {"amounts": sorted(uncovered),
                         "existing_records": [r.get("description", "")
                                              for r in draft.get("resources") or []],
                         "procedure": (draft.get("procedure_text") or "")[:12000]},
                        ensure_ascii=False),
                    model=model, provider=config.provider, temperature=0.0, top_p=1.0,
                    max_retries=args.max_retries, base_url=config.base_url,
                    api_key=config.api_key, request_timeout=args.request_timeout)
                records = (_parse(raw).get("records") or {})
            except Exception as error:
                print(f"[{index}/{len(paths)}] {draft['mother_id']} 缺记录失败: {error}")
                records = {}
            resources = draft.setdefault("resources", [])
            taken = {r.get("resource_id") for r in resources}
            procedure = draft.get("procedure_text") or ""
            for amount in sorted(uncovered):
                got = records.get(amount) or {}
                description = (got.get("description") or "").strip()
                quote = (got.get("source_quote") or "").strip()
                # The quote is the whole guarantee that this came from the paper.
                if not description or not quote or quote not in procedure:
                    continue
                number = 1
                while f"R{number:02d}" in taken:
                    number += 1
                taken.add(f"R{number:02d}")
                resources.append({"resource_id": f"R{number:02d}",
                                  "description": description,
                                  "source_quote": quote,
                                  "applies_to": None})
                written += 1

        requirements = draft.get("critical_requirements") or []
        need = [r for r in requirements if not r.get("unacceptable_proxies")]
        if need:
            payload = {
                "procedure_excerpt": "\n".join(
                    r.get("source_quote", "") for r in draft.get("resources") or [])[:9000],
                "requirements": [{"requirement_id": r["requirement_id"],
                                  "satisfaction_criteria": r.get("satisfaction_criteria"),
                                  "source_quote": r.get("source_quote")} for r in need],
            }
            try:
                raw = await client.acall(
                    system_prompt=SYSTEM_PROMPT,
                    user_message=json.dumps(payload, ensure_ascii=False),
                    model=model, provider=config.provider, temperature=0.0, top_p=1.0,
                    max_retries=args.max_retries, base_url=config.base_url,
                    api_key=config.api_key, request_timeout=args.request_timeout)
                proxies = (_parse(raw).get("proxies") or {})
            except Exception as error:
                print(f"[{index}/{len(paths)}] {draft['mother_id']} 失败: {error}")
                proxies = {}
            for requirement in need:
                got = proxies.get(requirement["requirement_id"]) or []
                requirement["unacceptable_proxies"] = [p for p in got if isinstance(p, str) and p.strip()]
            filled += sum(1 for r in need if r["unacceptable_proxies"])

        # A requirement with no unacceptable proxy is under-specified, and the
        # schema refuses it. Say so rather than pad it with something invented.
        empty = [r["requirement_id"] for r in requirements if not r.get("unacceptable_proxies")]
        status["requirements_without_proxies"] = empty
        path.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{index}/{len(paths)}] {draft['mother_id']}  "
              f"要求 {len(requirements)}  已填 {len(requirements) - len(empty)}  "
              f"仍缺 {len(empty)}")
    print(f"\n补齐 {filled} 条 unacceptable_proxies，{invariants} 条禁止/不变量，拍平 {flattened} 处对象形状")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--drafts", type=Path, default=Path("data/human_mothers/draft"))
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--max-retries", type=int, default=3)
    parser.add_argument("--request-timeout", type=float, default=600.0)
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
