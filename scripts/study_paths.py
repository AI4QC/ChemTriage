"""Resolve paths recorded before study materials were reorganized."""

from pathlib import Path

_REVIEW_MARKERS = (
    "candidate_pool", "postbuild", "source_bound_review_packet",
    "source_bound_summary", "source_audited", "source_audit_answers",
    "round3_", "round4_", "round5_",
)


def resolve_study_path(path_text: str, root: Path) -> Path:
    """Map historical ideas paths without modifying frozen source records."""
    path = Path(path_text)
    if path.parts and path.parts[0] == "ideas":
        remainder = path.parts[1:]
        if remainder and remainder[-1].startswith("jcim_"):
            # Released files dropped the former "jcim_" name prefix.
            remainder = (*remainder[:-1], remainder[-1][len("jcim_"):])
        if remainder and remainder[0] == "human_review_targeted_20260928":
            return root / "data/review/targeted" / Path(*remainder[1:])
        if remainder and remainder[0] == "provider_failures":
            return root / "data/review/provider_failures" / Path(*remainder[1:])
        if remainder and any(marker in remainder[-1] for marker in _REVIEW_MARKERS):
            return root / "data/review/benchmark" / Path(*remainder)
        return root / "data/protocols" / Path(*remainder)
    return path if path.is_absolute() else root / path
