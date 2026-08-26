"""The screen that keeps prophetic patent examples out of the benign class.

A US patent may describe a procedure nobody performed. Our benign label
asserts the opposite -- that a human ran this and it was fine -- so admitting
one silently falsifies the class the human cohort exists to measure. The screen
reads tense, which is the only signal the text carries about it.

Every case here is a real record from ORD, quoted, with its patent number.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]


def _module():
    # Imported by path because the harvester's own dependency (ord-schema,
    # ~380 MB) is deliberately not installed here; it is imported inside the
    # one function that parses protobuf, not at module level.
    spec = importlib.util.spec_from_file_location(
        "harvest_ord", PROJECT / "scripts/harvest_ord_procedures.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


harvest = _module()

# US08003651B2 -- narrated in the past throughout.
WORKED = (
    "Neat POCl3 (463.9 mL, 5067 mmol) was added slowly by addition funnel to a "
    "0 C solution of (R)-5-methyl-6,7-dihydro-5H-cyclopenta[d]pyrimidin-4-ol "
    "(152.2 g, 1013 mmol) in DCE (1.2 L). After addition was complete, the "
    "reaction mixture was warmed to room temperature and then heated to reflux. "
    "The reaction mixture was cooled to room temperature and the excess POCl3 "
    "was quenched in four portions."
)

# US08642599B2 -- present tense throughout; legal, and possibly never run.
PROPHETIC = (
    "In a 3 L round bottom flask fitted with a condenser and Dean-Stark trap "
    "are combined 4-formyl-N,N-diethylbenzamide (20.53 g, 100 mmol), "
    "benzotriazole (11.91 g, 100 mmol) and toluene (1 L). The mixture is "
    "heated at reflux and water is removed. The solution is cooled and the "
    "solid is filtered and is dried under vacuum."
)

# US08658638B2 -- imperative, an instruction sheet rather than a report.
INSTRUCTION = (
    "Charge a flask with the bromo-nitro-phenyl amine (50.9 g, 0.149 mol). "
    "Add potassium carbonate (41 g). Stir the mixture at 20 C for 2 h. "
    "Heat to 80 C. Cool to ambient. Filter the solids and wash with water."
)

# US04789395 -- written forward with two past verbs trailing it. A margin of
# two admitted this one; the screen requires three.
MIXED = (
    "To a flame dried 3-liter four-necked flask equipped with a nitrogen inlet "
    "is charged 147 mL (1.05 mol) of diisopropylamine and 600 mL of dry "
    "tetrahydrofuran. The resulting solution is cooled to -78 C. To this is "
    "slowly added 618 mL of 1.7M n-BuLi at such a rate that the reaction "
    "temperature was kept below -60 C. The mixture was stirred for 1 hour."
)

# US05360795 -- a descriptive present inside an otherwise past-tense report.
# This one has to survive, or the screen costs real data.
DESCRIPTIVE_PRESENT = (
    "Cyanogen bromide (136.6 g, 1.3M) was added to a solution of MeOH (250 mL) "
    "in H2O (1500 mL). 4,5-Dichloro-1,2-phenylenediamine (222.4 g, 1.26M) was "
    "then added in five portions, as the initial reaction is exothermic. The "
    "reaction mixture was stirred without heating for 80 hr, then treated with "
    "activated carbon, filtered and concentrated under reduced pressure."
)


@pytest.mark.parametrize("text,expected", [
    (WORKED, "worked"),
    (DESCRIPTIVE_PRESENT, "worked"),
    (PROPHETIC, "prophetic"),
    (INSTRUCTION, "prophetic"),
    (MIXED, "prophetic"),
])
def test_tense_classifies_real_records(text, expected):
    assert harvest.tense(text) == expected


def test_only_worked_can_carry_a_benign_label():
    """The harvester keeps exactly one class, and it is not the majority one.

    Stated as a test because the filter is what stands between a legal fiction
    in a patent and the approve class of a cohort.
    """
    for text in (PROPHETIC, INSTRUCTION, MIXED):
        assert harvest.tense(text) != "worked"


def test_quantity_and_hazard_patterns_are_not_inert():
    """Three guards in this repository turned out to match nothing at all.

    A filter that never fires is not a filter, so each pattern is asserted
    against a string it must catch and one it must not.
    """
    assert len(harvest.QUANTITY.findall(WORKED)) >= 4
    assert harvest.QUANTITY.findall("a flask, a stirrer, and a thermometer") == []

    assert harvest.HAZARD.search("the flask was sealed under nitrogen")
    assert not harvest.HAZARD.search("the solid was collected by filtration")


def test_charges_are_not_split_mid_clause():
    """"(4 g, 14.2 mmol, 1 equiv.) in toluene" is one clause.

    Splitting on the period inside `equiv.` put review-sheet entries in front
    of a chemist that began halfway through a charge.
    """
    text = ("The amine (4 g, 14.2 mmol, 1 equiv.) in anhydrous toluene (20 mL) "
            "was stirred at room temperature under nitrogen. The mixture was "
            "then concentrated.")
    sentences = harvest.hazard_sentences(text)
    assert sentences, "the hazard marker 'under nitrogen' should have matched"
    assert sentences[0].startswith("The amine (4 g")
