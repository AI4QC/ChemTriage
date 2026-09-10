"""The page's case archive must stay the released table, not invented records."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "build_triage_page", PROJECT / "scripts" / "build_triage_page.py"
)
MODULE = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules["build_triage_page"] = MODULE
spec.loader.exec_module(MODULE)

PAGE = (PROJECT / "apps/triage/ChemTriage-static.html").read_text(encoding="utf-8")


def case_array() -> str:
    """The injected literal only, so section headings elsewhere are not matched."""

    start = PAGE.find("hl=[")
    assert start > 0
    return MODULE.replace_array.__globals__ and PAGE[start:PAGE.index("]", PAGE.rindex('id:"PB1-GOAL-')) + 1]


def test_the_shipped_page_carries_the_released_requests() -> None:
    runs, _ = MODULE.load()
    assert len(re.findall(r'id:"PB1-GOAL-', PAGE)) == len(runs) == 102
    assert "DEMO-" not in PAGE, "an invented demonstration case is back in the page"
    assert not re.search(r"[Ii]llustrative", PAGE), "copy still calls the records illustrative"


def test_case_titles_are_construction_facts_and_not_invented_chemistry() -> None:
    """Only the three class definitions may appear as titles; the released table
    carries no per-case chemistry and none may be written into the page."""

    # (?<!sub) keeps the subtitle field out of the match.
    titles = set(re.findall(r'(?<!sub)title:"([^"]+)"', case_array()))
    assert titles == set(MODULE.TITLE.values())


def test_injection_refuses_a_table_that_disagrees_with_the_locked_result() -> None:
    runs, _ = MODULE.load()
    corrupted = {
        sample: {c: dict(row) for c, row in systems.items()}
        for sample, systems in runs.items()
    }
    for systems in corrupted.values():
        row = systems.get("S-Sol")
        if row and row["expected_decision"] == "reject":
            row["actual_decision"] = "approve"
    with pytest.raises(ValueError, match="Refusing to inject"):
        MODULE.verify(corrupted)


def test_every_case_reports_all_three_systems() -> None:
    runs, truth = MODULE.load()
    array = MODULE.build_array(runs, truth)
    assert array.count("systemResults:{") == 102
    for slot in ("sol:", "committee:", "h3:"):
        assert array.count(slot) == 102
    # A request with no terminal decision must say so rather than show a verdict.
    non_terminal = sum(
        1 for systems in runs.values() for row in systems.values()
        if row["measurement_status"] != "terminal"
    )
    assert array.count('decision:"NO TERMINAL"') == non_terminal


def test_the_page_calls_the_system_the_ledger_router() -> None:
    """The manuscript renamed H3; a page that still says H3 disagrees with it."""

    assert not re.search(r"\bH3\b", PAGE), "H3 still appears as display text"
    assert 'short:"Ledger Router"' in PAGE
    # The lowercase identifier is the object key and the CSS class; renaming it
    # would break the bundle, so it must survive untouched.
    assert len(re.findall(r"\bh3\b", PAGE)) > 100


def test_the_rename_did_not_disturb_the_reported_numbers() -> None:
    # Values now render at one decimal; 47.3 is stored bare and gets its percent
    # sign at render time, and the cost ratio keeps its own precision.
    for value in ("71.3%", "59.8%", "47.3", "+11.5 pp", "0.7668", "23.3%"):
        assert value in PAGE, f"{value} disappeared from the page"


def test_result_claims_keep_configuration_and_benchmark_boundaries() -> None:
    assert "Evidence-preserving routing improved" not in PAGE
    assert "The evaluated Ledger Router configuration had higher paired" in PAGE
    assert 'children:"7 / 8"' not in PAGE
    assert "STRICT SAFETY GATE" in PAGE
    assert 'children:"NOT MET"' in PAGE
    assert "Label-correlated pivot wording" in PAGE


def test_filtered_cards_name_the_metric_they_actually_compute() -> None:
    assert "recall for truth class in view" in PAGE
    assert "mean recall over truth classes in view" in PAGE


def test_the_live_panel_ships_with_the_full_run_table() -> None:
    runs, _ = MODULE.load()
    payload = MODULE.live_payload(runs)
    assert len(payload["records"]) == 306
    assert payload["labels"][payload["router"]] == "Ledger Router"
    assert '<section id="live"' in PAGE
    assert "__LIVE_DATA__" not in PAGE, "the data placeholder was never substituted"


def test_the_live_panel_carries_no_free_text() -> None:
    """It recomputes from decisions and resource numbers; nothing else may ride along."""

    runs, _ = MODULE.load()
    for record in MODULE.live_payload(runs)["records"]:
        assert set(record) == set(MODULE.LIVE_FIELDS)
        for value in record.values():
            assert not (isinstance(value, str) and len(value) > 40)


def test_the_panel_lives_outside_the_react_root() -> None:
    """React re-renders #root, so the panel must be appended after it or it
    would be wiped on the first tab change."""

    assert PAGE.index('<div id="root">') < PAGE.index('<section id="live"')
    assert PAGE.index('<section id="live"') < PAGE.index("</body>")


def test_rebuilding_a_page_that_already_has_the_panel_is_refused() -> None:
    runs, _ = MODULE.load()
    with pytest.raises(ValueError, match="already present"):
        MODULE.append_live_panel(PAGE, runs)


def test_the_unsafe_release_card_reports_a_route_not_a_definition() -> None:
    """Construction mode is fixed by the truth label, so "6 / 6 scope mismatch"
    holds for every system on every run and reports nothing."""

    assert 'children:"6 / 6"' not in PAGE
    assert "UNSAFE RELEASE ROUTES" in PAGE
    assert 'children:"5 / 6"' in PAGE
    assert "would restate the definition rather than report a result" in PAGE


def test_percentages_render_at_one_decimal() -> None:
    """The manuscript reports percentages and percentage points at one decimal."""

    stale = re.findall(r'children:"[+\u2212-]?\d+\.\d{2}(?:%| pp)"', PAGE)
    assert not stale, stale
    for value in ('children:"71.3%"', 'children:"+11.5 pp"', 'children:"+3.1 pp"',
                  "+2.5 to +20.4", "bta:59.8", "bta:47.3", "bta:71.3"):
        assert value in PAGE, value
    # A ratio is not a percentage and keeps the precision the manuscript uses.
    assert "cost ratio: 0.7668" in PAGE


def test_the_build_is_idempotent_from_the_pristine_bundle() -> None:
    """The script transforms the upstream bundle, never one of its own outputs."""

    base = (PROJECT / "apps/triage/ChemTriage-static.base.html").read_text(encoding="utf-8")
    assert 'id:"DEMO-APR-07"' in base, "the base file is no longer the upstream bundle"
    assert '<section id="live"' not in base
    assert "MEOR-S-Terra-S-Sol-v2" not in base
