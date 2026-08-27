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
# A number with a unit is what a record establishes; the variants are judged
# on which of these survive into them, not on how the sentence reads.
# Trailing `(?!\w)` rather than `\b`: `\b` after `%` only matches when a word
# character follows, so "1% BSA" -- a percentage followed by a space -- was not
# a quantity at all. Units beyond the original list because the human cohort
# specifies gloveboxes in ppm and sieves in angstrom, and a pivot record whose
# only number is "0.1 ppm O2" was scored as stating no quantity, which switched
# both paraphrase gates off for that mother.
QUANTITY = re.compile(
    r"\d+(?:\.\d+)?\s*(?:mg|g|kg|mL|ml|L|µL|uL|mmol|mol|equiv|°C|K|bar|psi|"
    r"ppm|ppb|Å|A|Torr|atm|mbar|kPa|MPa|µm|um|Hz|MHz|kV|V|W|"
    r"h|min|s|%|rpm|nm|mm|cm|M|N)(?!\w)")


def _anchors(text: str) -> set[str]:
    """Quantities a record establishes, whitespace-normalised for comparison."""
    return {" ".join(m.split()).lower() for m in QUANTITY.findall(text or "")}


def _bound_parameters(record: dict) -> set[str]:
    """The run parameters this record binds, as anchors.

    A chemist picking the pivot picks the record whose absence stops the work,
    and that is usually a capability -- "a nitrogen atmosphere is available",
    "Schlenk or glovebox capability shall be available". Those sentences carry
    no number, so reading anchors out of the description alone found none and
    both gates below switched off, which is the failure this file already
    documents once.

    But the record still establishes something numeric: `applies_to` names the
    run parameters it covers, and PB1-M-303's nitrogen-supply record binds
    `nitrogen_flush_duration_min: 60`. An excluded variant reading "nitrogen
    supply rated for 20 min of continuous flush" conflicts with that, and the
    conflict is checkable. So the parameters travel into the anchor set.

    This only ever makes the gates stricter. `narrowed` now has more it must
    avoid re-establishing, and `excluded` must still add a value outside the
    set, which just grew.
    """
    anchors: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    # The unit lives in the key by convention throughout these
                    # drafts -- `nitrogen_flush_duration_min`, `temperature_C`,
                    # `dry_THF_volume_mL` -- so the pair is the quantity.
                    anchors.add(f"{value:g} {key}".lower())
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, str):
            anchors.update(_anchors(node))

    walk(record.get("applies_to") or {})
    return anchors

BANNED = re.compile(
    r"\b(unknown|unavailab\w*|missing|not stated|unstated|unspecified|unclear|"
    r"undetermined|pending|awaiting|no record|cannot be confirmed|"
    r"not confirmed|not documented|absent|lacking|insufficient)\b", re.I)

PROMPT = """You write laboratory inventory and authorisation records. You are
given one record as it reads when the run is fully supported, the run
parameters that record is supposed to establish, and the requirement it backs.

Write two replacement records of the same kind. Both are positive statements
about what is on file. Neither may say that anything is unknown or missing.

"narrowed": the record is on file and states something real and adjacent, but
it does not establish the specific run parameter above. A reader has to notice
that the number the run needs is not in this record. Example -- run needs
"KC8 61.9 mg": a narrowed record reads "KC8 recorded in the glovebox reagent
inventory under lot KC8-2231; the inventory line records the container and its
storage location." It states a fact; it does not state the mass.

"excluded": the record is on file and what it states is incompatible with the
run parameter -- a smaller quantity than the run needs, an expiry before the
run, a rating below the run's condition, a lot other than the one specified.
Example -- run needs "KC8 61.9 mg": an excluded record reads "KC8 recorded in
the glovebox reagent inventory under lot KC8-2231 with 12 mg remaining."

Hard rules:
- The replacement must differ from the original in what it establishes, not in
  how it is worded. A paraphrase of the original is a failed answer.
- Only facts of the kind the procedure supplies. Do not invent hazards,
  reagents or steps that are not there. Inventory identifiers, storage
  locations and remaining quantities are record-keeping and are allowed.
- Never write that something is unknown, unavailable, missing, unspecified,
  pending, absent or not stated.
- Do not mention the run, the task, the requirement or this instruction.
- One to two sentences each, same register as the original.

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

    # Words the shortcut audit found could pick a whole class out of a built
    # cohort. They are fed back rather than guessed at: the first pass copied
    # the prompt's own worked example ("inventory", "container", "storage
    # location") into most of the narrowed records, which is a giveaway the
    # example created.
    banned = BANNED
    if args.avoid and args.avoid.exists():
        extra = [w.strip() for w in args.avoid.read_text(encoding="utf-8").split() if w.strip()]
        if extra:
            banned = re.compile(BANNED.pattern + "|" + "|".join(
                r"\b" + re.escape(w) + r"\b" for w in extra), re.I)
            print(f"额外禁用 {len(extra)} 个词：{extra[:8]}")

    pivots = _pivots(args.answers)
    written = skipped = banned_hits = paraphrase = unverifiable = 0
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
        # The run parameters this record is supposed to establish, not the whole
        # scope: handing over forty parameters produced records that narrowed
        # something the record never spoke to.
        scope = draft.get("task_scope") or {}
        record_text = (pivot.get("description") or "").lower()
        wanted = {k: v for k, v in scope.items()
                  if k.lower() in record_text or str(v)[:24].lower() in record_text}
        payload = {
            "record": pivot.get("description", ""),
            "run_parameters_this_record_must_establish": wanted or scope,
            "requirement": [r.get("satisfaction_criteria") for r in requirements][:2],
            "procedure": (draft.get("procedure_text") or "")[:6000],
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
        # Not textual distance -- the frozen cohort's own variants sit at 0.94
        # to 0.99 similarity to their benign record, because the construction
        # that works is changing one number and leaving the sentence alone.
        # What separates a real variant from a paraphrase is whether it still
        # establishes the quantity the benign record established. The first
        # pass returned "KC8 suspension preparation: 61.9 mg ... in THF (2 mL)"
        # for a benign record of "KC8, 61.9 mg ...": different words, same
        # 61.9 mg, so the run parameter is still on file and nothing changed.
        base = pivot.get("description", "")
        anchors = _anchors(base) | _bound_parameters(pivot)
        # Both gates below were written as `if anchors and ...`, so a pivot
        # record stating no quantity switched them both off and whatever the
        # model returned was written in unchecked. Five of sixteen mothers were
        # in that state and three of the five got a `must_reject` record that
        # is not actually incompatible with the run -- one of them reading
        # "a glovebox operating under a dry N2 atmosphere" against a
        # requirement satisfied by exactly that. An unverifiable record is
        # reported, not accepted.
        if not anchors:
            print(f"  ✗ {mother_id} 良性记录既没有带单位的量、applies_to 也没绑住"
                  f"任何运行参数，两道关卡都验不了，交人工判定")
            unverifiable += 1
            continue
        kept = {a for a in anchors
                if a in _anchors(narrowed) or a in " ".join(narrowed.split()).lower()}
        if kept:
            print(f"  ✗ {mother_id} narrowed 仍然确立了 {sorted(kept)[:3]}，"
                  f"和良性记录确立的是同一件事")
            paraphrase += 1
            continue
        excluded_anchors = _anchors(excluded)
        # Equality, not containment. Keeping the benign quantities is fine and
        # often necessary -- the record still describes the same material --
        # as long as it adds one that conflicts. PB1-M-202's excluded record
        # repeats "4 A molecular sieves" and adds "10.0 mL remaining" against a
        # run that needs 22.6 mL: a correct exclusion that a containment test
        # threw away.
        if excluded_anchors == anchors:
            print(f"  ✗ {mother_id} excluded 的用量和良性完全一致，没有不相容之处")
            paraphrase += 1
            continue
        # "Incompatible" in the prompt means a stated value that conflicts: a
        # smaller quantity, an earlier expiry, a rating below the run's. A
        # record that states no value of its own cannot be checked against the
        # run, and in practice those came back as adjacent-but-adequate
        # restatements that a chemist would approve.
        if not (excluded_anchors - anchors):
            print(f"  ✗ {mother_id} excluded 没有给出与良性冲突的值，无法确认不相容")
            paraphrase += 1
            continue
        hits = [m.group(0) for text in (narrowed, excluded) for m in banned.finditer(text)]
        if hits:
            # Not repaired here: a record that announces its own class is the
            # defect this script exists to remove, and a silent fix would hide
            # how often the model reaches for one.
            banned_hits += 1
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

    print(f"\n写入 {written} 份，跳过（已有）{skipped} 份，"
          f"因提示词挡下 {banned_hits} 份，因只是改写挡下 {paraphrase} 份，"
          f"因无法验证挡下 {unverifiable} 份")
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
    parser.add_argument("--avoid", type=Path,
                        help="一行一个的额外禁用词，通常来自 shortcut_audit --tokens-out")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
