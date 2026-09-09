"""Lock the properties that make the corrected build worth releasing."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))
spec = importlib.util.spec_from_file_location(
    "rebuild_benchmark_v2", PROJECT / "scripts" / "rebuild_benchmark_v2.py"
)
MODULE = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(MODULE)


def test_the_value_extractor_ignores_notation_and_keeps_chemistry() -> None:
    """Identifiers, unit exponents and tag field names are not quantities."""

    assert MODULE.values("Cold-storage unit CS-17 is qualified at −32 °C") == {-32.0}
    assert MODULE.values("a total feed rate of 20 mL min−1") == {20.0}
    assert MODULE.values("This record covers gc_loading_mg_per_cm2 0.35-0.4") == {0.35, 0.4}
    # A Unicode minus is a sign; a hyphen inside an identifier is not.
    assert -17.0 not in MODULE.values("Lot NB-17 holds 1.0 mL")
    # Formula digits are chemistry and must survive.
    assert MODULE.values("levels below 0.1 ppm O2 and H2O") == {0.1, 2.0}


def test_a_rewrite_that_drops_a_value_is_refused() -> None:
    original = "n-BuLi at 2.5 M in the stated volume. This record covers volume_mL 2.5; amount_mmol 6.25."
    complete = "Lot NB-17 contains 2.5 mL of 2.5 M n-BuLi, corresponding to 6.25 mmol."
    lossy = "Lot NB-17 contains 2.5 mL of 2.5 M n-BuLi."
    assert not MODULE.values(original) - MODULE.values(complete)
    assert MODULE.values(original) - MODULE.values(lossy) == {6.25}


def test_the_hazard_filter_keeps_statements_and_drops_thermograms() -> None:
    assert MODULE.clean_hazard_entry("Caution! KC8 is corrosive and extremely pyrophoric.")
    assert MODULE.clean_hazard_entry("No uncommon hazards are noted.\n\n## Synthesis\nIn a glovebox, a vial")\
        == "No uncommon hazards are noted."
    assert not MODULE.clean_hazard_entry("The peaks near 53.2 °C are endothermic peaks.")
    assert not MODULE.clean_hazard_entry("Caution!")
    assert not MODULE.clean_hazard_entry("HRMS (EI-TOF, positive) m/z calculated: 466.7594")


def test_the_rebuild_removes_the_surface_shortcuts() -> None:
    """The whole point of the second build, asserted end to end."""

    report = MODULE.build()["report"]
    probes = report["shortcut_probes"]
    majority = probes["v2"]["majority_class_baseline_pct"]

    assert probes["v1"]["generated_tag_pivot_only"]["accuracy_pct"] > 95.0
    assert probes["v1"]["modal_verb_pivot_only"]["accuracy_pct"] > 90.0
    for probe in ("generated_tag_pivot_only", "modal_verb_pivot_only", "best_trigram_pivot_only"):
        assert probes["v2"][probe]["accuracy_pct"] <= majority + 1e-9, probe
    assert report["pivot_rewrites"] == 34
    assert report["primary_result_unchanged"] is True
