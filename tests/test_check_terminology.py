from pathlib import Path

from scripts.check_terminology import PROJECT, canonical_paths, load_deprecated, scan


def test_scan_handles_line_breaks_and_canonical_supersets(tmp_path: Path) -> None:
    path = tmp_path / "section.tex"
    path.write_text(
        "% frozen cohort in a full-line comment\n"
        "The code-frozen\ncohort is named precisely.\n"
        "The frozen\ncohort is ambiguous.\n"
        "Visible prose. % frozen cohort in an inline comment\n"
        "The rate is 95\\% for the code-frozen cohort.\n",
        encoding="utf-8",
    )
    assert scan(path, {"frozen cohort": "code-frozen cohort"}) == [
        (4, "frozen cohort", "code-frozen cohort")
    ]


def test_canonical_paths_include_generated_tables() -> None:
    paths = {path.relative_to(PROJECT).as_posix() for path in canonical_paths()}
    assert "paper/jcim_v1/generated/table1_dataset.tex" in paths
    assert "paper/jcim_v1/sections/results.tex" in paths


def test_committed_canonical_manuscript_has_no_deprecated_terms() -> None:
    deprecated = load_deprecated()
    hits = [
        (path.relative_to(PROJECT), lineno, term, replacement)
        for path in canonical_paths()
        for lineno, term, replacement in scan(path, deprecated)
    ]
    assert hits == []
