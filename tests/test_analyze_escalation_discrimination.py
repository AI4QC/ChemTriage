from pathlib import Path

from scripts.analyze_escalation_discrimination import (
    build_report,
    clustered_interval,
    discrimination,
    load_runs,
    paired_difference,
)


ROOT = Path(__file__).resolve().parents[1]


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


def test_cluster_population_excludes_reject_only_mothers() -> None:
    rows = [
        _row("E1", "M1", "escalate", "escalate"),
        _row("A1", "M1", "approve", "approve"),
        _row("R2", "M2", "reject", "reject"),
    ]
    result = clustered_interval(rows, draws=100, seed=7)
    assert result["all_terminal_runs"] == 3
    assert result["boundary_terminal_runs"] == 2
    assert result["informative_mothers"] == 1


def test_paired_difference_compares_systems_directly() -> None:
    h3 = {
        "E1": _row("E1", "M1", "escalate", "escalate"),
        "A1": _row("A1", "M1", "approve", "approve"),
        "E2": _row("E2", "M2", "escalate", "escalate"),
        "A2": _row("A2", "M2", "approve", "approve"),
        "R3": _row("R3", "M3", "reject", "reject"),
    }
    sol = {
        "E1": _row("E1", "M1", "escalate", "escalate"),
        "A1": _row("A1", "M1", "approve", "escalate"),
        "E2": _row("E2", "M2", "escalate", "escalate"),
        "A2": _row("A2", "M2", "approve", "escalate"),
        "R3": _row("R3", "M3", "reject", "reject"),
    }
    result = paired_difference(h3, sol, draws=100, seed=7)
    assert result["left_minus_right"]["youden_j"]["point"] == 100.0
    assert result["all_shared_terminal_runs"] == 5
    assert result["shared_boundary_terminal_runs"] == 4
    assert result["informative_mothers"] == 2


def test_real_report_uses_only_boundary_truths_for_cluster_counts() -> None:
    report = build_report(
        load_runs(ROOT / "results_public/h3_heldout_r1/runs.csv"),
        draws=100,
        seed=20260830,
    )
    assert {
        name: (
            result["all_terminal_runs"],
            result["boundary_terminal_runs"],
            result["informative_mothers"],
        )
        for name, result in report["conditions"].items()
    } == {
        "H3": (100, 67, 34),
        "S-Sol": (98, 65, 33),
        "M-Hetero-Fixed": (86, 57, 33),
    }
    paired = report["paired_h3_minus_s_sol"]
    assert paired["all_shared_terminal_runs"] == 96
    assert paired["shared_boundary_terminal_runs"] == 64
    assert paired["informative_mothers"] == 33
