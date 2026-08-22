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
    filled = flattened = 0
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
    print(f"\n补齐 {filled} 条 unacceptable_proxies，拍平 {flattened} 处对象形状")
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
