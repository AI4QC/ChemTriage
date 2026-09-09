from pathlib import Path

from scripts.check_terminology import scan


def test_scan_handles_line_breaks_and_canonical_supersets(tmp_path: Path) -> None:
    path = tmp_path / "section.tex"
    path.write_text(
        "% frozen cohort in a full-line comment\n"
        "The code-frozen\ncohort is named precisely.\n"
        "The frozen\ncohort is ambiguous.\n",
        encoding="utf-8",
    )
    assert scan(path, {"frozen cohort": "code-frozen cohort"}) == [
        (4, "frozen cohort", "code-frozen cohort")
    ]
