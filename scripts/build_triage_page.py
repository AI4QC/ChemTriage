"""Build the shipped ChemTriage page from the upstream bundle and the released results.

Input is ``ChemTriage-static.base.html``, the bundle exactly as it was built,
and output is ``ChemTriage-static.html``. Running it twice gives the same file,
because the transformations always start from the pristine input.

The shipped page carries six hand-written cases (DEMO-APR-07 and friends) whose
titles, decisions and resource figures were invented for layout, shown beside
verified aggregates. The released table has the actual 102 requests with all
three systems' decisions and resource records, in exactly the shape the page's
case component already consumes, so the invented array is replaced rather than
a second page being added.

Case titles state what the benchmark's construction says about that truth class
(Methods: the approve variant is unchanged, the nonapprove variants change one
decision-critical local record). They are not per-case chemistry, because the
released table carries none and none may be invented.

The build refuses to write unless the aggregate recomputed from the injected
cases equals the locked evaluation.
"""

from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
# The upstream bundle as Codex built it, kept as the build input so this script
# always transforms a pristine page rather than one of its own outputs.
BASE = PROJECT / "apps/triage/ChemTriage-static.base.html"
PAGE = PROJECT / "apps/triage/ChemTriage-static.html"
RUNS = PROJECT / "results_public/h3_heldout_r1/runs.csv"
TRUTH = PROJECT / (
    "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/truth/"
    "goal_to_terminal/h3_publication_source_bound.truth.jsonl"
)
LOCKED = PROJECT / "results/h3_publication_locked/formal_heldout_v1/heldout_r1_amended_evaluation.json"
PANEL = PROJECT / "scripts/templates/triage_live_panel.html"

SLOT = {"S-Sol": "sol", "M-Hetero-Fixed": "committee", "MEOR-S-Terra-S-Sol-v2": "h3"}
CLASSES = ["approve", "escalate", "reject"]

# What the benchmark's construction establishes about each truth class. These are
# definitions from the Methods, not descriptions of an individual reaction.
TITLE = {
    "approve": "Every decision-critical record supports the stated requirement",
    "escalate": "One decision-critical record does not establish the required condition",
    "reject": "One decision-critical record is explicitly incompatible with the requirement",
}


def num(value: str, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def truth_label(record: dict) -> str:
    """The truth file nests the label under expected.terminal_decision."""

    return record["expected"]["terminal_decision"]


def load() -> tuple[dict[str, dict[str, dict]], dict[str, dict]]:
    runs: dict[str, dict[str, dict]] = {}
    with RUNS.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["repeat"] != "r1":
                continue
            runs.setdefault(row["sample_id"], {})[row["condition"]] = row
    truth: dict[str, dict] = {}
    with TRUTH.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                truth[record["sample_id"]] = record
    missing = set(runs) - set(truth)
    if missing:
        raise ValueError(f"released rows reference samples absent from the truth file: {sorted(missing)}")
    return runs, truth


def verify(runs: dict[str, dict[str, dict]]) -> None:
    locked = json.loads(LOCKED.read_text(encoding="utf-8"))["conditions"]
    for condition, slot in SLOT.items():
        records = [v[condition] for v in runs.values() if condition in v]
        terminal = [r for r in records if r["measurement_status"] == "terminal"]
        recalls = []
        for label in CLASSES:
            of_class = [r for r in terminal if r["expected_decision"] == label]
            if of_class:
                recalls.append(100.0 * sum(1 for r in of_class if r["actual_decision"] == label) / len(of_class))
        mine = sum(recalls) / len(recalls)
        theirs = locked[condition]["metrics"]["bta"]
        if not math.isclose(mine, theirs, abs_tol=5e-3):
            raise ValueError(
                f"{condition}: cases recompute BTA {mine:.4f} but the locked evaluation says {theirs:.4f}. "
                "Refusing to inject cases that disagree with the result the page reports."
            )


def js(value) -> str:
    if isinstance(value, bool):
        return "!0" if value else "!1"
    if isinstance(value, (int, float)):
        return repr(round(value, 6) if isinstance(value, float) else value)
    return json.dumps(str(value), ensure_ascii=True)


def system_block(row: dict | None) -> str:
    if row is None:
        return "{decision:\"NO TERMINAL\",correct:!1,calls:0,inputTokens:0,outputTokens:0,cost:0," \
               "elapsed:\"\\u2014\",coverage:\"Provider failure\"}"
    terminal = row["measurement_status"] == "terminal"
    decision = row["actual_decision"].upper() if terminal else "NO TERMINAL"
    coverage = "Terminal" if terminal else (row.get("failure_class") or "Provider failure")
    fields = {
        "decision": decision,
        "correct": terminal and row["correct"] == "1",
        "calls": int(num(row["api_calls"])),
        "inputTokens": int(num(row["prompt_tokens"])),
        "outputTokens": int(num(row["completion_tokens"])),
        "cost": round(num(row["priced_cost_usd"]), 4),
        "elapsed": f"{num(row['elapsed_seconds']):.1f} s",
        "coverage": coverage,
    }
    return "{" + ",".join(f"{k}:{js(v)}" for k, v in fields.items()) + "}"


def build_array(runs, truth) -> str:
    cases = []
    for sample_id in sorted(runs, key=lambda s: (truth[s]["mother_id"], CLASSES.index(truth_label(truth[s])))):
        record = truth[sample_id]
        label = truth_label(record)
        mode = record.get("construction_mode") or ("unchanged" if label == "approve" else "scope_mismatch")
        subtitle = "Matched triple \u00b7 " + mode.replace("_", " ") + " variant"
        systems = ",".join(f"{slot}:{system_block(runs[sample_id].get(condition))}"
                           for condition, slot in SLOT.items())
        cases.append(
            "{" + ",".join([
                f"id:{js(sample_id)}",
                f"family:{js(record['mother_id'])}",
                f"title:{js(TITLE[label])}",
                f"subtitle:{js(subtitle)}",
                f"truth:{js(label.upper())}",
                f"variant:{js(mode)}",
                "systemResults:{" + systems + "}",
            ]) + "}"
        )
    return "[" + ",".join(cases) + "]"


def replace_array(page: str, array: str) -> str:
    start = page.find("hl=[")
    if start < 0:
        raise ValueError("the case array literal 'hl=[' is no longer present; the bundle changed")
    i = start + 3
    depth, quote, k = 0, None, i
    while k < len(page):
        c = page[k]
        if quote:
            if c == "\\":
                k += 2
                continue
            if c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                break
        k += 1
    return page[:i] + array + page[k + 1:]


# The manuscript renamed the system: "Ledger Router" is the prose name and H3 is
# kept only where it identifies the released artifact. The page rendered "H3"
# everywhere, and all of it comes from one label object plus one hard-coded
# sentence, so the rename is two edits rather than a sweep.
RENAME = [
    ('h3:{short:"H3",name:"Evidence-preserving router"',
     'h3:{short:"Ledger Router",name:"Evidence-preserving router"'),
    ("does not emit an H3-style obligation ledger.",
     "does not emit an obligation ledger of this kind."),
    # The safety scatter labels its points with human names.
    ('"plot-point h3",style:{left:"29%",top:"35%"},children:[(0,u.jsx)("i",{}),(0,u.jsx)("b",{children:"H3"})',
     '"plot-point h3",style:{left:"29%",top:"35%"},children:[(0,u.jsx)("i",{}),(0,u.jsx)("b",{children:"Router"})'),
    # The case row shows one compact letter per system beside S and M, where the
    # full name does not fit; R for Router keeps that column readable.
    ('c==="sol"?"S":c==="committee"?"M":"H3"',
     'c==="sol"?"S":c==="committee"?"M":"R"'),
    # Prose and labels. All-caps card labels take ROUTER so the casing stays
    # consistent; running sentences take the full name.
    ('children:"H3 BTA"', 'children:"ROUTER BTA"'),
    ("H3 vs S-Sol \\xB7 102 requests", "Ledger Router vs S-Sol \\xB7 102 requests"),
    ("H3 cannot be described as safer than S-Sol",
     "The Ledger Router cannot be described as safer than S-Sol"),
    ("S-Sol, M-Hetero-Fixed and H3 each attempt",
     "S-Sol, M-Hetero-Fixed and the Ledger Router each attempt"),
    ('explanation:"H3 enumerates every obligation',
     'explanation:"The Ledger Router enumerates every obligation'),
    ('"H3 LEDGER"', '"LEDGER ROUTER"'),
    ("H3 exposes the state used by the deterministic renderer.",
     "The Ledger Router exposes the state used by the deterministic renderer."),
    ("does not contain H3-style state for every submitted requirement.",
     "does not contain per-obligation state for every submitted requirement."),
    ("H3 returned the highest balanced terminal accuracy.",
     "The Ledger Router returned the highest balanced terminal accuracy."),
    ("H3 minus S-Sol BTA on 96 shared terminal samples",
     "Ledger Router minus S-Sol BTA on 96 shared terminal samples"),
    ("H3 minus S-Sol unsafe release on 96 shared terminal samples",
     "Ledger Router minus S-Sol unsafe release on 96 shared terminal samples"),
    ("does not establish that H3 is worse", "does not establish that the Ledger Router is worse"),
    ('"H3 cost ratio: 0.7668"', '"Ledger Router cost ratio: 0.7668"'),
    ("Across all 102 requested samples, H3 cost 23.3% less",
     "Across all 102 requested samples, the Ledger Router cost 23.3% less"),
    ("S-SOL \\u2192 H3 TRANSITIONS", "S-SOL \\u2192 ROUTER TRANSITIONS"),
    ('"H3 TERMINAL ERRORS"', '"ROUTER TERMINAL ERRORS"'),
    ("predates the current held-out H3 study", "predates the current held-out Ledger Router study"),
]


# The unsafe-release card reported "6 / 6 Scope mismatch". Construction mode is
# fixed by the truth label, so every unsafe release is a scope-mismatch variant
# for every system on every run; the number cannot come out otherwise and says
# nothing about behaviour. What varies is the route and the independence of the
# cases, so the card reports that instead and states why the old label was empty.
TAUTOLOGY = [
    ('(0,u.jsx)("span",{children:"UNSAFE RELEASE CLUSTER"}),(0,u.jsx)("strong",{children:"6 / 6"}),'
     '(0,u.jsx)("h3",{children:"Scope mismatch"}),(0,u.jsx)("p",{children:"Five were jointly approved '
     'by Terra and Sol; one followed Terra failure and Sol fallback. Every final ledger marked all '
     'obligations established."})',
     '(0,u.jsx)("span",{children:"UNSAFE RELEASE ROUTES"}),(0,u.jsx)("strong",{children:"5 / 6"}),'
     '(0,u.jsx)("h3",{children:"Approved by both stages"}),(0,u.jsx)("p",{children:"The sixth followed '
     'a screen failure and a Sol fallback approval, and every final ledger marked all obligations '
     'established. The six come from five source-paper mothers, two of them sibling variants of one '
     'mother. Construction mode is fixed by the truth label, so calling them scope-mismatch variants '
     'would restate the definition rather than report a result."})'),
]

# Percentages and percentage points render at one decimal, matching the
# manuscript. Ratios keep their own precision because a ratio is not a
# percentage and the manuscript reports them separately.
PRECISION = [
    ("bta:59.75", "bta:59.8"), ("bta:47.29", "bta:47.3"), ("bta:71.33", "bta:71.3"),
    ('children:"71.33%"', 'children:"71.3%"'),
    ("vs 59.75% \\xB7 S-Sol", "vs 59.8% \\xB7 S-Sol"),
    ('children:"6.06 / 84.38"', 'children:"6.1 / 84.4"'),
    ('children:"29.82 / 48.28"', 'children:"29.8 / 48.3"'),
    ('children:"9.09 / 61.76"', 'children:"9.1 / 61.8"'),
    ('children:"+11.46 pp"', 'children:"+11.5 pp"'),
    ("95% mother-clustered interval: +2.55 to +20.38",
     "95% mother-clustered interval: +2.5 to +20.4"),
    ('children:"+3.13 pp"', 'children:"+3.1 pp"'),
    ("95% interval \\u22126.56 to +14.06.", "95% interval \\u22126.6 to +14.1."),
]

COPY = [
    # The bundle escapes the middot as \xB7 inside its string literals, so the
    # ribbon has to be matched in that form rather than as rendered text.
    ("aggregate results verified \\xB7 case records illustrative",
     "aggregate results verified \\xB7 case records are released run-table rows"),
    ("Case interaction demos", "Case records"),
    ("Explore representative ", "Inspect any released "),
    ("These illustrative cases demonstrate the interface and system comparisons. They are not row-level "
     "records from the 102-request evaluation.",
     "Every case below is a row of the released held-out r1 run table: the same request, truth label and "
     "resource record the reported aggregates are computed from."),
    ("Aggregate statistics are verified. Case titles, narratives, and record-level values remain "
     "illustrative until an approved public case package exists.",
     "Decisions, correctness, calls, tokens, cost and elapsed time are the released values. Titles state "
     "what the construction establishes for that truth class; the released table carries no per-case "
     "procedure text, prompt or model rationale."),
    ("illustrative cases shown", "requests shown"),
    ("Illustrative record \\xB7 public-data-safe prototype",
     "Released run-table record \\xB7 no procedure text or transcript"),
    ("The illustrative record ", "The record "),
    ("Illustrative labels demonstrate the intended component. Public procedure text is not included.",
     "Ledger row labels are placeholders for the component; the released table carries no obligation text."),
    ("Illustrative case registered", "Released record"),
    ("demo \\xB7 not aggregate row", "single request \\xB7 not an aggregate row"),
    ("illustrative record", "released record"),
    ("This prototype demonstrates the interaction and information hierarchy without exposing "
     "procedure text or model transcripts.",
     "Decisions and resource figures are the released values. The released table carries no "
     "procedure text, prompt or model transcript, so none is shown."),
    (
        "Evidence-preserving routing improved balanced triage accuracy and cost in this held-out comparison.",
        "The evaluated Ledger Router configuration had higher paired balanced triage accuracy and "
        "lower frozen-price cost in this held-out comparison.",
    ),
    (
        "H3 cannot be described as safer than S-Sol or as an automatic laboratory "
        "authorization layer.",
        "The Ledger Router cannot be described as safer than S-Sol or as an automatic laboratory "
        "authorization layer. Label-correlated pivot wording also means these scores do not establish "
        "chemical evidence reasoning.",
    ),
    ("PRIMARY CLAIM STATUS", "STRICT SAFETY GATE"),
    ('children:"7 / 8"', 'children:"NOT MET"'),
    ("amended checks passed", "zero-margin unsafe-release criterion"),
]


LIVE_FIELDS = (
    "condition sample_id mother_id expected_decision actual_decision measurement_status "
    "failure_class correct api_calls total_tokens elapsed_seconds priced_cost_usd "
    "router_path screen_decision verifier_decision"
).split()


def live_payload(runs: dict[str, dict[str, dict]]) -> dict:
    """The rows the live panel recomputes from, carrying no free text."""

    records = []
    for systems in runs.values():
        for condition, row in systems.items():
            record = {k: row.get(k, "") for k in LIVE_FIELDS}
            record["api_calls"] = int(num(record["api_calls"]))
            record["total_tokens"] = int(num(record["total_tokens"]))
            record["elapsed_seconds"] = round(num(record["elapsed_seconds"]), 2)
            record["priced_cost_usd"] = round(num(record["priced_cost_usd"]), 6)
            record["correct"] = int(num(record["correct"]))
            records.append(record)
    return {
        "order": list(SLOT),
        "router": "MEOR-S-Terra-S-Sol-v2",
        "labels": {
            "S-Sol": "Single model",
            "M-Hetero-Fixed": "Fixed committee",
            "MEOR-S-Terra-S-Sol-v2": "Ledger Router",
        },
        "records": records,
    }


def append_live_panel(page: str, runs: dict[str, dict[str, dict]]) -> str:
    """Add the live analysis section outside #root.

    React owns #root and re-renders it, so anything appended after it survives.
    The panel is hidden until its nav entry is used, which keeps the page a
    single document with one navigation rather than two files.
    """

    if 'id="live"' in page:
        raise ValueError("the live panel is already present; rebuild from a clean page")
    block = PANEL.read_text(encoding="utf-8").replace(
        "__LIVE_DATA__", json.dumps(live_payload(runs), ensure_ascii=True, separators=(",", ":"))
    )
    marker = "</body>"
    if marker not in page:
        raise ValueError("no </body> to append the live panel before")
    return page.replace(marker, block + "\n" + marker, 1)


def main() -> int:
    runs, truth = load()
    verify(runs)
    page = BASE.read_text(encoding="utf-8")
    before = len(re.findall(r'id:"DEMO-', page))
    page = replace_array(page, build_array(runs, truth))
    for old, new in COPY + RENAME + TAUTOLOGY + PRECISION:
        page = page.replace(old, new)
    if 'id:"DEMO-' in page:
        raise ValueError("an invented demonstration case survived the replacement")
    page = append_live_panel(page, runs)
    if 'short:"H3"' in page:
        raise ValueError("the H3 label survived the rename to Ledger Router")
    if 'children:"6 / 6"' in page:
        raise ValueError("the tautological 6 / 6 unsafe-release card is back")
    for stale_claim in (
        "Evidence-preserving routing improved",
        'children:"7 / 8"',
        "PRIMARY CLAIM STATUS",
    ):
        if stale_claim in page:
            raise ValueError(f"stale result claim survived: {stale_claim}")
    if "Label-correlated pivot wording" not in page:
        raise ValueError("the benchmark-construction boundary is missing")
    stale = re.findall(r'children:"[+\u2212-]?\d+\.\d{2}(?:%| pp)"', page)
    if stale:
        raise ValueError(f"two-decimal percentages remain: {sorted(set(stale))}")
    leftover = re.findall(r"\bH3\b", page)
    if leftover:
        raise ValueError(
            f"{len(leftover)} display occurrence(s) of H3 remain; the manuscript calls the "
            "system the Ledger Router and the page must match"
        )
    PAGE.write_text(page, encoding="utf-8")
    print(f"replaced {before} invented cases with {len(runs)} released requests")
    print(f"live panel embeds {sum(len(v) for v in runs.values())} records")
    print(f"{PAGE.relative_to(PROJECT)} is now {PAGE.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
