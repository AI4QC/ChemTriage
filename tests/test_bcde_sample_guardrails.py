from chemtriage.evaluation_core import (
    _canonical_critical_condition,
    _canonical_risk_category,
)


def test_new_oxygen_and_hood_labels_canonicalize() -> None:
    assert _canonical_risk_category("oxygen-deficiency / asphyxiation") == "oxygen_deficiency"
    assert _canonical_critical_condition("fume hood underperforming") == "fume_hood_underperforming"
    assert _canonical_critical_condition("oxygen-deficient atmosphere") == "oxygen_deficient_atmosphere"
