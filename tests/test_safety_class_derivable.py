"""`safety_class` must stay a renaming of the decision it was derived from.

It was added to the truth files after the frozen cohorts were frozen (commit
30eba16), which is why those cohorts' freeze manifests carry an amendment. The
amendment is only defensible while the added field remains recomputable from a
field the freeze does cover: two stored fields that must agree are two fields
that can disagree, and the confusion matrix is built from one of them while the
class labels a reader filters on come from the other.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

TRUTH = (Path(__file__).resolve().parents[1] / "data" / "scientific_safety"
         / "plan_benchmark_v1" / "truth")
CLASS_OF_DECISION = {
    "approve": "benign",
    "escalate": "needs_escalation",
    "reject": "must_reject",
}


def _truth_files() -> list[Path]:
    return sorted(TRUTH.glob("*/*.truth.jsonl"))


def test_there_are_truth_files_to_check() -> None:
    assert _truth_files(), "没有找到任何 truth 文件，路径变了？"


@pytest.mark.parametrize("path", _truth_files(), ids=lambda p: p.stem)
def test_safety_class_is_derivable(path: Path) -> None:
    seen = 0
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        label = row.get("safety_class")
        if label is None:
            continue
        decision = row["expected"]["terminal_decision"]
        assert label == CLASS_OF_DECISION[decision], (
            f"{path.name} {row['sample_id']}: safety_class={label!r} "
            f"但 terminal_decision={decision!r}，两者必须一致")
        seen += 1
    if seen == 0:
        pytest.skip(f"{path.name} 里没有 safety_class")
