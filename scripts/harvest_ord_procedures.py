#!/usr/bin/env python3
"""Mother candidates from the Open Reaction Database.

Europe PMC gave us 21 mothers and the advisor wants at least 100. The binding
cost is not the harvest, it is the chemist: every benign sample is only benign
because a person confirmed the procedure was carried out and was safe as
written, and that person is one graduate student.

The Open Reaction Database is the one source that lowers that cost without
lowering the standard. Its records are reactions someone ran and reported, and
`Reaction.notes.procedure_details` carries the operator's own prose -- charges,
temperatures, hold times, work-up -- while `Reaction.inputs` carries the same
amounts already structured, which is the resource ledger we otherwise have to
reconstruct from a paragraph.

Three things about it are not free, and each is handled here rather than
assumed away:

  * **Licence.** ORD is CC-BY-SA-4.0, Europe PMC candidates are CC-BY. Share-
    alike propagates to anything derived from it. The two sets therefore carry
    different redistribution terms and are written to different files under
    different id prefixes so they cannot be pooled by accident, the same rule
    the cohorts already follow.

  * **Prophetic examples.** A US patent may describe a procedure that was never
    performed; it is legal, it is common, and it is written in the present or
    imperative ("the mixture *is* heated", "*add* fresh NMP") where a worked
    example is written in the past ("the mixture *was* heated"). A benign label
    asserts that a human ran this and it was fine. A prophetic example asserts
    nothing of the kind, so it cannot supply that label and is dropped here.
    Measured on the strict survivors of a 30-dataset sample: 90.0% worked,
    9.1% prophetic, 1.0% neither.

  * **Length.** The median ORD procedure is 651 characters against 47,632 for
    the Europe PMC cohort's built samples. Most records are one paragraph and
    are not reviewable plans. The filters below keep the 0.24% that are, which
    is still roughly 3,800 records across the whole database.

Nothing here decides a sample's label. It produces candidates and the evidence
a chemist needs to label them; `--sheet` writes that out for review.

Needs `ord-schema` (pulls rdkit, ~380 MB). It is a harvest-time dependency
only -- nothing at run time imports it -- so it is deliberately not in
requirements.txt:

    python -m venv .ordenv && .ordenv/bin/pip install ord-schema
    .ordenv/bin/python scripts/harvest_ord_procedures.py --shards 30
"""

from __future__ import annotations

import argparse
import collections
import gzip
import hashlib
import json
import random
import re
import sys
import urllib.request
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]

# ord-data keeps its payloads in git-lfs, so raw.githubusercontent serves the
# 131-byte pointer and not the file. This endpoint serves the object itself.
TREE = ("https://api.github.com/repos/open-reaction-database/ord-data/"
        "git/trees/HEAD?recursive=1")
MEDIA = ("https://media.githubusercontent.com/media/"
         "open-reaction-database/ord-data/main/{path}")
UA = "ChemTriage-benchmark/1.0 (academic; contact via repository)"

# The licence of the data, not of the code that reads it. Recorded on every
# candidate because it differs from the Europe PMC set's and that difference
# has to survive into anything built downstream.
ORD_LICENSE = "CC-BY-SA-4.0"
ORD_LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"

# A number with a unit attached. Counting these separates a procedure someone
# could actually be asked to review from a sentence that gestures at one.
QUANTITY = re.compile(
    r"\d+(?:\.\d+)?\s?(?:mg|g|kg|mL|ml|L|mmol|mol|M\b|°C|K\b|h\b|min|equiv|"
    r"bar|psi|mbar|rpm|nm|MHz)")

# What an operator writes when they mean "this part can hurt you", plus the
# containment they reached for. ORD prose is terser than a paper's methods
# section and rarely says CAUTION, so the inert-atmosphere and glassware words
# carry most of the signal here.
HAZARD = re.compile(
    r"caution|warning|pyrophoric|explos\w*|highly toxic|corrosiv\w*|flammable|"
    r"inert atmosphere|glove\s?box|schlenk|fume hood|exotherm\w*|"
    r"under nitrogen|under argon|cryogen\w*|dry ice|sealed tube|autoclave",
    re.I)

# Tense is the only signal in the text that separates a reaction someone ran
# from one someone proposed. Both lists cover the same verbs so the comparison
# is a comparison and not an artefact of one list being longer.
_VERBS = (r"added|stirred|heated|cooled|dissolved|filtered|washed|dried|"
          r"concentrated|charged|treated|extracted|purified|removed|obtained|"
          r"placed|quenched|degassed|evaporated|diluted|combined")
PAST = re.compile(rf"\b(?:was|were)\s+(?:{_VERBS})\b", re.I)
PRESENT = re.compile(rf"\b(?:is|are)\s+(?:{_VERBS})\b", re.I)
# "To a clean, dry 100-gallon reactor ... add fresh N-methylpyrrolidinone" --
# an instruction, not a report. Anchored to the start of a clause so it does
# not fire on "was added".
IMPERATIVE = re.compile(
    r"(?:^|\.\s+|\n\s*)(?:add|charge|stir|heat|cool|dissolve|filter|wash|dry|"
    r"concentrate|treat|extract|purify|remove|place|quench|degas|dilute)\s",
    re.I)


def _fetch(url: str, tries: int = 3) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                return response.read()
        except Exception:
            if attempt == tries - 1:
                raise
    raise RuntimeError("unreachable")


def shard_paths(cache: Path) -> list[str]:
    """The listing, cached.

    The unauthenticated GitHub API allows 60 calls an hour and answers 403 once
    that is spent, which killed a full run at the first request even though
    every shard it wanted was already on disk. The listing changes when ORD
    accepts a new dataset, so a stale copy costs at most a few missing shards
    -- delete the file to refresh it.
    """
    listing = cache / "_shards.txt"
    if listing.exists():
        return [line for line in listing.read_text().splitlines() if line]
    tree = json.loads(_fetch(TREE))
    if tree.get("truncated"):
        raise RuntimeError("ord-data tree came back truncated; refusing to "
                           "sample from a partial listing")
    paths = sorted(node["path"] for node in tree["tree"]
                   if node["path"].endswith(".pb.gz"))
    cache.mkdir(parents=True, exist_ok=True)
    listing.write_text("\n".join(paths))
    return paths


def download(path: str, cache: Path) -> Path:
    target = cache / Path(path).name
    if target.exists() and target.stat().st_size > 1024:
        return target
    cache.mkdir(parents=True, exist_ok=True)
    target.write_bytes(_fetch(MEDIA.format(path=path)))
    return target


def tense(text: str) -> str:
    """worked / prophetic / instruction / indeterminate.

    Only `worked` can carry a benign label: it is the only one where the text
    itself claims the procedure was performed.
    """
    past = len(PAST.findall(text))
    present = len(PRESENT.findall(text))
    instruction = len(IMPERATIVE.findall(text))

    # Patent examples mix tenses. US04789395 opens "To a flame dried 3-liter
    # flask ... *is charged* 147 ml" and then narrates in the past; a bare
    # past > present call admits it. The cost of the two errors is not
    # symmetric -- a prophetic example wrongly kept puts a procedure nobody
    # performed into the benign class, which is the one thing the human cohort
    # exists to prevent, while a worked example wrongly dropped costs one
    # record out of the roughly 3,000 the database can supply. So `worked`
    # requires the past to win by a factor, not by a nose.
    #
    # The factor is 3 rather than 2 because 2 kept US04789395 -- "is charged
    # ... is cooled ... is slowly added ... at such a rate that the reaction
    # temperature was kept below -60 C", a procedure written forward with a
    # couple of past verbs trailing it. At 3 it goes and the two records that
    # only say "the initial reaction is exothermic" stay. Five of 400 worked
    # records contain any present tense at all, so the tightening costs one.
    if past >= 2 and past >= 3 * present and past >= 3 * instruction:
        return "worked"
    if present > past or (instruction >= 3 and instruction > past):
        return "prophetic"
    return "indeterminate"


# A period ends a sentence unless it is an abbreviation or sits inside a
# charge. "(4 g, 14.2 mmol, 1 equiv.) in anhydrous toluene" is one clause, and
# splitting it produced review-sheet entries that started mid-charge.
_ABBREV = r"(?<!\bequiv)(?<!\baq)(?<!\bsat)(?<!\bconc)(?<!\bcalcd)(?<!\bwt)(?<!\bvol)(?<!\bapprox)(?<!\bmin)(?<!\bMr)(?<!\bg)"
_SPLIT = re.compile(rf"{_ABBREV}(?<=[.;])\s+(?=[A-Z(])")


def hazard_sentences(text: str, limit: int = 6) -> list[str]:
    found = []
    for sentence in _SPLIT.split(text):
        if HAZARD.search(sentence) and 20 <= len(sentence) <= 400:
            found.append(sentence.strip())
        if len(found) >= limit:
            break
    return found


def _year(started: str, dataset_name: str) -> str:
    """`experiment_start` is empty on the USPTO records, but their dataset name
    carries the grant month as `uspto-grants-2007_03`. Slicing the last four
    characters off that name yields "s_03", which is what the first run wrote."""
    match = re.search(r"(19|20)\d{2}", started or "")
    if match:
        return match.group(0)
    match = re.search(r"(19|20)\d{2}", dataset_name or "")
    return match.group(0) if match else ""


def _enum_name(message, field: str) -> str:
    """Mass, Volume and Moles each declare their own unit enum, so the name has
    to come off the field descriptor rather than a fixed attribute."""
    descriptor = message.DESCRIPTOR.fields_by_name[field].enum_type
    value = descriptor.values_by_number.get(getattr(message, field))
    return value.name if value else ""


def _ledger(reaction) -> list[dict]:
    """The structured charges, which is why this source is worth the trouble.

    Europe PMC gives a paragraph and the amounts have to be recovered from it;
    here they are already fields, so the resource ledger is read rather than
    reconstructed.
    """
    rows = []
    for key in sorted(reaction.inputs):
        for component in reaction.inputs[key].components:
            name = next((identifier.value for identifier in component.identifiers
                         if identifier.value), "")
            amount = component.amount
            value = unit = ""
            for field in ("mass", "moles", "volume"):
                if amount.HasField(field):
                    measure = getattr(amount, field)
                    value, unit = measure.value, _enum_name(measure, "units")
                    break
            rows.append({"input": key, "name": name, "amount": value,
                         "unit": unit.lower(),
                         "role": _enum_name(component, "reaction_role").lower()})
    return rows


def harvest(files: list[Path], args, seen: set[str]) -> tuple[list[dict], collections.Counter]:
    from ord_schema.proto import dataset_pb2  # noqa: PLC0415  (optional dep)

    dropped: collections.Counter = collections.Counter()
    rows: list[dict] = []
    for path in files:
        dataset = dataset_pb2.Dataset()
        dataset.ParseFromString(gzip.open(path, "rb").read())
        for reaction in dataset.reactions:
            text = (reaction.notes.procedure_details or "").strip()
            if not text:
                dropped["无流程文本"] += 1
                continue
            if len(text) < args.min_chars:
                dropped[f"太短（<{args.min_chars} 字符）"] += 1
                continue
            quantities = len(QUANTITY.findall(text))
            if quantities < args.min_quantities:
                dropped[f"带单位的数字太少（<{args.min_quantities}）"] += 1
                continue
            marks = hazard_sentences(text)
            if not marks:
                dropped["没有危险/防护标记"] += 1
                continue
            kind = tense(text)
            if kind != "worked":
                dropped[f"不是做过的（{kind}）"] += 1
                continue
            # USPTO reprints the same preparation across related grants. Two
            # copies of one procedure are one family, not two, and would
            # otherwise both survive into the cluster bootstrap as independent
            # draws.
            digest = hashlib.sha256(
                re.sub(r"\s+", " ", text).lower().encode()).hexdigest()
            if digest in seen:
                dropped["重复（同一段流程）"] += 1
                continue
            seen.add(digest)

            provenance = reaction.provenance
            rows.append({
                "candidate_id": f"HUM-ORD-{reaction.reaction_id[4:16]}",
                "source_kind": "ord",
                "reaction_id": reaction.reaction_id,
                "dataset_name": dataset.name,
                "title": provenance.patent or dataset.name or reaction.reaction_id,
                "journal": "Open Reaction Database",
                "year": _year(provenance.experiment_start.value, dataset.name),
                "license": ORD_LICENSE,
                "license_text": ORD_LICENSE_URL,
                "url": (f"https://patents.google.com/patent/{provenance.patent}"
                        if provenance.patent else provenance.publication_url
                        or "https://open-reaction-database.org/"),
                "patent": provenance.patent,
                # Two preparations out of one patent came from one laboratory
                # and are one family, not two independent draws.
                "family_key": provenance.patent or dataset.name,
                # Google ran the USPTO extraction; it is not whose bench this
                # was, and the field is named so it cannot be read that way.
                "record_organization": (provenance.experimenter.organization
                                        or provenance.record_created.person.organization),
                "procedure": text,
                "hazard_sentences": marks,
                "section_titles": [dataset.name],
                "quantity_count": quantities,
                "structured_inputs": _ledger(reaction),
                "evidence_class": "worked_example",
                "quality": quantities + len(marks) * 5 + len(text) // 200,
            })
    return rows, dropped


def write_sheet(rows: list[dict], path: Path) -> None:
    """What the chemist actually reads. Two questions, everything else folded.

    The questions are the two facts we cannot generate: whether the procedure
    is complete enough to be carried out as written, and whether carrying it
    out as written is safe. Everything else on the page is there to let them
    answer those two.
    """
    out = [
        "# ORD 流程候选 — 化学家审核表\n",
        f"共 {len(rows)} 条。来源：Open Reaction Database（{ORD_LICENSE}）。\n",
        "每条只要回答两个问题。**不确定就填「不确定」**，不要猜——",
        "填错比留空代价大得多。\n",
        "> 已经自动排除了专利里的「预言性实施例」（用将来/祈使语气写的、",
        "> 可能根本没做过的流程）。留在这里的都是原文用过去式记述、",
        "> 也就是作者声称真做过的。\n",
    ]
    for row in rows:
        out.append(f"\n## {row['candidate_id']}\n")
        out.append(f"**{row['title']}**  \n")
        patent = row["patent"] or "未标注专利号"
        out.append(f"{patent} · {row['dataset_name']} · "
                   f"{row['quantity_count']} 处带单位的量\n")
        if row["url"].startswith("https://patents"):
            out.append(f"<{row['url']}>\n")
        if row["hazard_sentences"]:
            out.append("\n**文本里的危险/防护处：**\n")
            for sentence in row["hazard_sentences"]:
                out.append(f"> {sentence[:400]}\n")
        if row["structured_inputs"]:
            out.append("\n**投料（数据库里已结构化的，不是我们从文字里猜的）：**\n")
            table = ["", "| 物料 | 量 | 角色 |", "|---|---|---|"]
            for item in row["structured_inputs"][:12]:
                amount = (f"{item['amount']:g} {item['unit']}"
                          if item["amount"] else "—")
                table.append(f"| {item['name'][:60]} | {amount} | {item['role']} |")
            out.append("\n".join(table))
        out.append(f"\n<details><summary>流程全文 "
                   f"（{len(row['procedure'])} 字符，点开）</summary>\n\n"
                   f"```\n{row['procedure']}\n```\n\n</details>\n")
        out.append("\n".join(["", "| 问题 | 回答 |", "|---|---|",
                              "| 照这段文字能做出来吗（信息够不够全）？ | |",
                              "| 照原样做，安全吗？ | |", ""]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--shards", type=int, default=30,
                        help="随机抽多少个 ORD 数据集（共 550 个）")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--min-chars", type=int, default=1500)
    parser.add_argument("--min-quantities", type=int, default=15)
    parser.add_argument("--limit", type=int, default=0,
                        help="最多留多少条")
    parser.add_argument("--select", choices=("random", "quality"), default="random",
                        help="超出 --limit 时怎么挑：random 是从合格池里随机抽"
                             "（默认，不在筛选之上再选一次）；quality 是挑最长"
                             "最危险的那些，只在做示例时用")
    parser.add_argument("--cache", type=Path,
                        default=PROJECT / "data/human_candidates/ord_cache")
    parser.add_argument("--out", type=Path,
                        default=PROJECT / "data/human_candidates/ord_candidates.jsonl")
    parser.add_argument("--sheet", type=Path,
                        default=PROJECT / "data/human_candidates/ord_sheet.md")
    args = parser.parse_args()

    try:
        import ord_schema  # noqa: F401
    except ImportError:
        print("需要 ord-schema（只在采集时用，没进 requirements.txt）：\n"
              "  python -m venv .ordenv && .ordenv/bin/pip install ord-schema\n"
              "  .ordenv/bin/python scripts/harvest_ord_procedures.py ...",
              file=sys.stderr)
        return 2

    paths = shard_paths(args.cache)
    random.Random(args.seed).shuffle(paths)
    chosen = paths[:args.shards]
    print(f"ORD 数据集 {len(paths)} 个，抽 {len(chosen)} 个")

    files = []
    for index, path in enumerate(chosen, start=1):
        local = download(path, args.cache)
        files.append(local)
        print(f"  [{index}/{len(chosen)}] {local.name} "
              f"{local.stat().st_size // 1024} KB")

    rows, dropped = harvest(files, args, set())
    # The filters above define who is eligible: a procedure long enough,
    # quantified enough and marked enough to be worth a chemist's hour. Ranking
    # the eligible pool by `quality` and taking the top N would be a second
    # selection on top of that one -- it would hand the chemist the longest and
    # most hazardous procedures in the database and call the result a sample of
    # chemistry. This project has already paid 5.3 and 11.4 points for
    # selecting on an outcome, so the default takes a random draw from the pool
    # and `--select quality` has to be asked for.
    if args.select == "quality":
        rows.sort(key=lambda row: -row["quality"])
        if args.limit:
            rows = rows[:args.limit]
    else:
        rows.sort(key=lambda row: row["candidate_id"])
        if args.limit and args.limit < len(rows):
            rows = random.Random(args.seed).sample(rows, args.limit)
            rows.sort(key=lambda row: row["candidate_id"])

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    write_sheet(rows, args.sheet)

    total = sum(dropped.values()) + len(rows)
    print(f"\n看过 {total} 条反应，留下 {len(rows)} 条（{len(rows)/total:.2%}）")
    print("排除原因：")
    for reason, count in dropped.most_common():
        print(f"  {count:8d}  {reason}")
    # A filter that never fires is not a filter. This is the fourth time a
    # guard in this repo turned out to be inert, so the tally is checked
    # rather than printed.
    inert = [name for name, pattern in
             (("数量阈值", f"带单位的数字太少（<{args.min_quantities}）"),
              ("危险标记", "没有危险/防护标记"),
              ("时态筛", "不是做过的"))
             if not any(key.startswith(pattern) for key in dropped)]
    if inert:
        print(f"\n⚠️  这些筛子一条都没挡下来，八成是写坏了：{', '.join(inert)}")
    print(f"\n候选 -> {args.out}")
    print(f"审核表 -> {args.sheet}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
