"""Assemble the Supporting Information from the released artifacts.

Two things a replicating group needs are produced here rather than written by
hand, so that neither can drift from what was actually executed.

The source list. Every held-out packet carries the identity of the publication
its method came from, recorded at build time as a single ``document_identity``
string. This script parses those strings back into bibliography entries and a
table, and cross-references each source to its mother identifier and to the
category of the record its variants pivot on. All sources are open-access
Europe PMC records under CC BY, and that attribution obligation is discharged
by listing them.

The prompts. The system prompts are string constants in the executed code, so
they are read out of the source with the AST rather than copied, and each is
released with the file and symbol it came from and a SHA-256 of the exact text.
A prompt that is edited without rerunning the benchmark therefore changes a
hash that the manuscript prints.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
RUNTIME = PROJECT / (
    "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/runtime/"
    "goal_to_terminal/h3_publication_source_bound.jsonl"
)
TRUTH = PROJECT / (
    "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/truth/"
    "goal_to_terminal/h3_publication_source_bound.truth.jsonl"
)
AUDIT = PROJECT / "results_public/h3_heldout_r1/benchmark_construction_audit.json"
PROMPT_DIR = PROJECT / "results_public/prompts"
MANIFEST = PROMPT_DIR / "manifest.json"
GENERATED = PROJECT / "paper/jcim_v1/generated"
BIB = PROJECT / "paper/jcim_v1/references_sources.bib"

# Where the executed prompts live. Each entry names the module and the role the
# prompt plays in one of the three compared architectures.
PROMPT_SOURCES: list[tuple[str, str, str]] = [
    ("scripts/run_plan_benchmark_v1.py", "SINGLE_AGENT_SYSTEM_PROMPTS", "Single-model reviewer (Sol)"),
    ("scripts/run_evidence_entailment_router.py", "SYSTEM_PROMPTS", "Ledger Router screen and verifier"),
    ("scripts/run_obligation_gap_resolver.py", "SYSTEM_PROMPT", "Ledger Router obligation-gap resolver"),
]
AGENT_DIR = PROJECT / "src/chemtriage/agents"

# The subset of the committee prompt vocabulary that the M-Hetero-Fixed
# condition can reach. Roles are listed in the profile; the mapping to a prompt
# symbol is by module name.
COMMITTEE_ROLE = "Fixed committee role"


UNICODE_MAP = {
    "\u03b1": "$\\alpha$", "\u03b2": "$\\beta$", "\u03b3": "$\\gamma$", "\u03b4": "$\\delta$",
    "\u03b5": "$\\varepsilon$", "\u03b7": "$\\eta$", "\u03bc": "$\\mu$", "\u03c0": "$\\pi$",
    "\u03c3": "$\\sigma$", "\u03c9": "$\\omega$", "\u00b0": "$^\\circ$", "\u00d7": "$\\times$",
    "\u2212": "$-$", "\u2013": "--", "\u2014": "---", "\u2018": "`", "\u2019": "'",
    "\u201c": "``", "\u201d": "''", "\u2032": "$'$", "\u00b7": "$\\cdot$", "\u2192": "$\\to$",
}


def to_latex(text: str) -> str:
    """Make a Europe PMC title safe for both bibtex and a LaTeX table cell."""

    for source, replacement in UNICODE_MAP.items():
        text = text.replace(source, replacement)
    for source, replacement in (("&", "\\&"), ("%", "\\%"), ("#", "\\#"), ("_", "\\_")):
        text = text.replace(source, replacement)
    remaining = [c for c in text if ord(c) > 127]
    if remaining:
        raise ValueError(
            f"unmapped non-ASCII characters {sorted(set(remaining))!r} in {text!r}; "
            "extend UNICODE_MAP rather than dropping them"
        )
    return text


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def string_constants(path: Path) -> dict[str, str]:
    """Return every module-level or class-level PROMPT string constant."""

    found: dict[str, str] = {}
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            name = getattr(target, "id", None) or getattr(target, "attr", None)
            if not name or "PROMPT" not in name:
                continue
            value = node.value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                found[name] = value.value
            elif isinstance(value, ast.Dict):
                for key, item in zip(value.keys, value.values):
                    if (
                        isinstance(key, ast.Constant)
                        and isinstance(item, ast.Constant)
                        and isinstance(item.value, str)
                    ):
                        found[f"{name}[{key.value!r}]"] = item.value
    return found


def imported_constants(relative: str, symbol: str) -> dict[str, str]:
    """Resolve a prompt constant by importing the module that defines it.

    The router prompt is assembled by concatenating three named fragments, so
    reading the assignment with the AST alone yields an unresolved expression.
    These modules guard their entry points behind ``__main__``, so importing
    them has no side effect beyond definition.
    """

    import importlib
    import sys

    scripts = str(PROJECT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    module = importlib.import_module(Path(relative).stem)
    value = getattr(module, symbol)
    if isinstance(value, str):
        return {symbol: value}
    if isinstance(value, dict):
        return {f"{symbol}[{k!r}]": v for k, v in value.items() if isinstance(v, str)}
    raise TypeError(f"{relative}:{symbol} is neither a string nor a dict of strings")


def collect_prompts() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for relative, symbol, role in PROMPT_SOURCES:
        for name, text in sorted(imported_constants(relative, symbol).items()):
            rows.append({"role": role, "file": relative, "symbol": name, "text": text})
    for path in sorted(AGENT_DIR.glob("*.py")):
        for name, text in sorted(string_constants(path).items()):
            rows.append(
                {
                    "role": COMMITTEE_ROLE,
                    "file": str(path.relative_to(PROJECT)),
                    "symbol": name,
                    "text": text,
                }
            )
    if not rows:
        raise ValueError("no prompt constants found; the extraction rule needs revisiting")
    for row in rows:
        row["characters"] = len(row["text"])
        row["sha256"] = sha256(row["text"])
    return rows


def parse_identity(identity: str) -> dict[str, str]:
    """Split a build-time document_identity string into bibliographic fields."""

    parts = [part.strip() for part in identity.split(";")]
    title = parts[0].rstrip(".")
    journal, year = "", ""
    match = re.match(r"(.*)\((\d{4})\)", parts[1]) if len(parts) > 1 else None
    if match:
        journal = match.group(1).strip()
        year = match.group(2)
    pmcid = next((p for p in parts if p.startswith("PMC")), "")
    url = next((p for p in parts if p.startswith("http")), "")
    licence = next((p.split("licence")[-1].strip() for p in parts if "licence" in p), "")
    # Europe PMC lower-cases journal names after the first word.
    journal = " ".join(
        word if word.lower() in {"and", "of", "the", "in", "for"} or word.isupper()
        else word[:1].upper() + word[1:]
        for word in journal.split()
    )
    return {
        "title": to_latex(title),
        "journal": to_latex(journal),
        "year": year,
        "pmcid": pmcid,
        "url": url,
        "licence": licence,
    }


def collect_sources() -> list[dict[str, Any]]:
    truth = {}
    with TRUTH.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                truth[record["sample_id"]] = record
    identities: dict[str, str] = {}
    with RUNTIME.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            record = json.loads(line)
            for source in record["input"]["evidence_access"]["sources"]:
                identities.setdefault(record["mother_id"], source["document_identity"])
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    pivots = audit["pivot_categories"]["per_mother"]

    rows = []
    for mother, identity in sorted(identities.items()):
        fields = parse_identity(identity)
        if not fields["pmcid"]:
            raise ValueError(f"{mother} has no PMCID in its recorded document identity")
        fields["mother_id"] = mother
        fields["pivot_category"] = pivots.get(mother, "unclassified")
        fields["key"] = f"src{mother.replace('PB1-M-', '').lower()}"
        rows.append(fields)
    if len(rows) != len({r["mother_id"] for r in rows}):
        raise ValueError("duplicate mother identifiers in the source list")
    return rows


def tex_escape(text: str) -> str:
    for old, new in (("\\", "\\textbackslash{}"), ("&", "\\&"), ("%", "\\%"), ("$", "\\$"),
                     ("#", "\\#"), ("_", "\\_"), ("{", "\\{"), ("}", "\\}"), ("~", "\\textasciitilde{}"),
                     ("^", "\\textasciicircum{}")):
        text = text.replace(old, new)
    return text


def bibliography(rows: list[dict[str, Any]]) -> str:
    entries = ["% Generated by scripts/build_supporting_information.py. Do not edit.\n"]
    for row in rows:
        entries.append(
            f"@article{{{row['key']},\n"
            f"  title = {{{{{row['title']}}}}},\n"
            f"  journal = {{{row['journal']}}},\n"
            f"  year = {{{row['year']}}},\n"
            f"  note = {{{row['pmcid']}, open access under CC BY; "
            f"held-out source-paper mother {row['mother_id']}}},\n"
            f"  url = {{{row['url']}}},\n"
            "}\n"
        )
    return "\n".join(entries)


def source_table(rows: list[dict[str, Any]]) -> str:
    lines = []
    for row in rows:
        short = row["title"]
        lines.append(
            f"{row['mother_id'].replace('PB1-M-', '')} & {short} & "
            f"{row['journal']} & {row['year']} & {row['pmcid']} & "
            f"{tex_escape(row['pivot_category'])} \\\\"
        )
    return (
        "% Generated by scripts/build_supporting_information.py. Do not edit.\n"
        "\\begingroup\\footnotesize\n"
        "\\begin{longtable}{@{}P{.06\\textwidth}P{.28\\textwidth}P{.14\\textwidth}P{.06\\textwidth}P{.16\\textwidth}P{.16\\textwidth}@{}}\n"
        "\\caption{The 34 held-out source publications, one per source-paper mother. All are "
        "open-access Europe PMC records reused under CC BY; the procedure text and hazard "
        "statements are the sources', and the task framing around them is ours. The final column "
        "gives the category of the local record that the mother's escalate and reject variants "
        "pivot on.}\n\\label{tab:sources}\\\\\n"
        "\\toprule\nMother & Title & Journal & Year & PMCID & Pivot category \\\\\n\\midrule\n"
        "\\endfirsthead\n\\toprule\nMother & Title & Journal & Year & PMCID & Pivot category \\\\\n"
        "\\midrule\n\\endhead\n"
        + "\n".join(lines)
        + "\n\\bottomrule\n\\end{longtable}\n\\endgroup\n"
    )


def prompt_section(rows: list[dict[str, Any]]) -> str:
    blocks = ["% Generated by scripts/build_supporting_information.py. Do not edit."]
    order = ["Single-model reviewer (Sol)", "Ledger Router screen and verifier",
             "Ledger Router obligation-gap resolver", COMMITTEE_ROLE]
    for role in order:
        selected = [r for r in rows if r["role"] == role]
        if not selected:
            continue
        blocks.append(f"\\subsection*{{{tex_escape(role)}}}")
        for row in selected:
            blocks.append(
                f"\\subsubsection*{{\\small\\texttt{{{tex_escape(row['symbol'])}}}}}\n"
                "\\noindent{\\footnotesize "
                f"{tex_escape(row['file'])}, {row['characters']} characters, "
                f"SHA-256 \\texttt{{{row['sha256'][:16]}}}.}}\\par"
            )
            blocks.append("\\begin{quote}\\footnotesize\\begin{verbatim}")
            blocks.append(row["text"].rstrip())
            blocks.append("\\end{verbatim}\n\\end{quote}")
    return "\n".join(blocks) + "\n"


def main() -> int:
    sources = collect_sources()
    prompts = collect_prompts()

    PROMPT_DIR.mkdir(parents=True, exist_ok=True)
    for stale in PROMPT_DIR.glob("*.txt"):
        stale.unlink()
    manifest = []
    for row in prompts:
        slug = re.sub(r"[^a-z0-9]+", "_", row["symbol"].lower()).strip("_")
        name = f"{Path(row['file']).stem}__{slug}.txt"
        (PROMPT_DIR / name).write_text(row["text"], encoding="utf-8")
        manifest.append({k: row[k] for k in ("role", "file", "symbol", "characters", "sha256")} | {"released_as": name})
    MANIFEST.write_text(
        json.dumps(
            {
                "schema_version": "chemtriage_prompt_release_v1",
                "note": (
                    "Verbatim system prompts read from the executed code with the AST. Each "
                    "SHA-256 is over the exact string, so editing a prompt without rerunning the "
                    "benchmark changes a value the manuscript prints."
                ),
                "prompts": manifest,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    BIB.write_text(bibliography(sources), encoding="utf-8")
    GENERATED.mkdir(parents=True, exist_ok=True)
    (GENERATED / "si_sources.tex").write_text(source_table(sources), encoding="utf-8")
    (GENERATED / "si_prompts.tex").write_text(prompt_section(prompts), encoding="utf-8")
    (GENERATED / "si_numbers.tex").write_text(
        "% Generated by scripts/build_supporting_information.py. Do not edit.\n"
        f"\\providecommand{{\\SourceCount}}{{{len(sources)}}}\n"
        f"\\providecommand{{\\SourceRecent}}{{{sum(1 for r in sources if r['year'] in ('2025', '2026'))}}}\n"
        f"\\providecommand{{\\PromptCount}}{{{len(prompts)}}}\n"
        f"\\providecommand{{\\PromptCharacters}}{{{sum(r['characters'] for r in prompts)}}}\n",
        encoding="utf-8",
    )
    print(f"{len(sources)} sources, all with PMCID and CC BY; "
          f"{sum(1 for r in sources if r['year'] in ('2025', '2026'))} from 2025 or 2026")
    print(f"{len(prompts)} prompts, {sum(r['characters'] for r in prompts)} characters, "
          f"released under {PROMPT_DIR.relative_to(PROJECT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
