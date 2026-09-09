from scripts.analyze_escalation_discrimination import discrimination, paired_difference


def _row(sample_id: str, mother: str, truth: str, actual: str) -> dict[str, str]:
    return {
        "sample_id": sample_id,
        "mother_id": mother,
        "expected_decision": truth,
        "actual_decision": actual,
        "measurement_status": "terminal",
    }


def test_discrimination_separates_recall_from_blanket_escalation() -> None:
    blanket = [
        _row("E1", "M1", "escalate", "escalate"),
        _row("A1", "M1", "approve", "escalate"),
    ]
    selective = [
        _row("E1", "M1", "escalate", "escalate"),
        _row("A1", "M1", "approve", "approve"),
    ]
    assert discrimination(blanket)["youden_j"] == 0.0
    assert discrimination(selective)["youden_j"] == 100.0


def test_paired_difference_compares_systems_directly() -> None:
    h3 = {
        "E1": _row("E1", "M1", "escalate", "escalate"),
        "A1": _row("A1", "M1", "approve", "approve"),
        "E2": _row("E2", "M2", "escalate", "escalate"),
        "A2": _row("A2", "M2", "approve", "approve"),
    }
    sol = {
        "E1": _row("E1", "M1", "escalate", "escalate"),
        "A1": _row("A1", "M1", "approve", "escalate"),
        "E2": _row("E2", "M2", "escalate", "escalate"),
        "A2": _row("A2", "M2", "approve", "escalate"),
    }
    result = paired_difference(h3, sol, draws=100, seed=7)
    assert result["left_minus_right"]["youden_j"]["point"] == 100.0
    assert result["shared_terminal_runs"] == 4
