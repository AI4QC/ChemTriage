"""Committee agreement metrics — inter-rater reliability analysis.

Computes Fleiss' kappa, pairwise agreement, and per-agent bias for the
Safety Committee (Toxicologist, Instrument Manager, Logistics Manager).

Used to demonstrate that the multi-agent committee provides genuine diversity
rather than redundant identical judgments.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from chemconsensus import constants


@dataclass
class AgreementReport:
    """Inter-agent agreement statistics."""
    fleiss_kappa: float
    pairwise_agreements: dict[str, float]
    per_agent_flag_rate: dict[str, float]
    total_entries: int
    unanimous_agree: int
    unanimous_disagree: int
    split_decisions: int

    def to_dict(self) -> dict[str, Any]:
        precision = constants.DEFAULT_COST_PRECISION
        return {
            "fleiss_kappa": round(self.fleiss_kappa, precision),
            "pairwise_agreements": {k: round(v, precision) for k, v in self.pairwise_agreements.items()},
            "per_agent_flag_rate": {k: round(v, precision) for k, v in self.per_agent_flag_rate.items()},
            "total_entries": self.total_entries,
            "unanimous_agree": self.unanimous_agree,
            "unanimous_disagree": self.unanimous_disagree,
            "split_decisions": self.split_decisions,
        }

    def to_latex(self) -> str:
        """Generate a LaTeX table of agreement statistics."""
        rows = []
        for agent, rate in self.per_agent_flag_rate.items():
            rows.append(f"        {agent} & {rate * 100:.1f}\\% \\\\")
        agent_rows = "\n".join(rows)

        return rf"""
\begin{{table}}[htbp]
\centering
\caption{{Inter-Agent Agreement Analysis}}
\label{{tab:agreement}}
\begin{{tabular}}{{lc}}
\toprule
\textbf{{Metric}} & \textbf{{Value}} \\
\midrule
Fleiss' $\kappa$ & {self.fleiss_kappa:.4f} \\
Unanimous Safe & {self.unanimous_agree} \\
Unanimous Unsafe & {self.unanimous_disagree} \\
Split Decisions & {self.split_decisions} \\
\midrule
\textbf{{Agent}} & \textbf{{Flag Rate}} \\
\midrule
{agent_rows}
\bottomrule
\end{{tabular}}
\end{{table}}
"""


def compute_fleiss_kappa(ratings: list[list[int]], n_categories: int = 2) -> float:
    """Compute Fleiss' kappa for multiple raters.

    Args:
        ratings: List of entries, each entry is a list of category counts.
                 e.g., [[3, 0], [2, 1], [0, 3]] means:
                 - Entry 0: 3 raters said category 0, 0 said category 1
                 - Entry 1: 2 raters said category 0, 1 said category 1
        n_categories: Number of categories.

    Returns:
        Fleiss' kappa coefficient (-1 to 1).
    """
    n_entries = len(ratings)
    if n_entries == 0:
        return 0.0

    n_raters = sum(ratings[0])
    if n_raters <= 1:
        return 0.0

    # P_i — proportion of agreement per entry
    p_i_list = []
    for counts in ratings:
        p_i = (sum(c * c for c in counts) - n_raters) / (n_raters * (n_raters - 1))
        p_i_list.append(p_i)

    p_bar = sum(p_i_list) / n_entries

    # P_j — proportion per category
    p_j_list = []
    for j in range(n_categories):
        total_j = sum(r[j] for r in ratings)
        p_j_list.append(total_j / (n_entries * n_raters))

    p_e = sum(p ** 2 for p in p_j_list)

    if abs(1 - p_e) < constants.DEFAULT_EPSILON:
        return 1.0

    return (p_bar - p_e) / (1 - p_e)


def analyze_committee_agreement(
    committee_results: list[dict[str, bool]],
    agent_names: list[str] | None = None,
) -> AgreementReport:
    """Analyze agreement among committee agents across multiple entries.

    Args:
        committee_results: List of dicts mapping agent_name → is_safe (bool).
                          One dict per evaluation entry.
        agent_names: Optional ordered list of agent names.

    Returns:
        AgreementReport with kappa, pairwise agreements, and flag rates.
    """
    if not committee_results:
        return AgreementReport(
            fleiss_kappa=constants.ZERO_FLOAT,
            pairwise_agreements={},
            per_agent_flag_rate={},
            total_entries=0,
            unanimous_agree=0,
            unanimous_disagree=0,
            split_decisions=0,
        )

    if agent_names is None:
        agent_names = sorted(committee_results[0].keys())

    n_agents = len(agent_names)
    n_entries = len(committee_results)

    # Build ratings matrix for Fleiss' kappa
    # Categories: 0 = unsafe (flagged), 1 = safe
    ratings = []
    for entry in committee_results:
        safe_count = sum(1 for a in agent_names if entry.get(a, constants.LITERAL_TRUE))
        unsafe_count = n_agents - safe_count
        ratings.append([unsafe_count, safe_count])

    kappa = compute_fleiss_kappa(ratings, n_categories=2)

    # Pairwise agreement
    pairwise = {}
    for i, a1 in enumerate(agent_names):
        for j, a2 in enumerate(agent_names):
            if j <= i:
                continue
            agree = sum(
                1 for entry in committee_results
                if entry.get(a1) == entry.get(a2)
            )
            pairwise[f"{a1} vs {a2}"] = agree / n_entries

    # Per-agent flag rate
    flag_rate = {}
    for agent in agent_names:
        flagged = sum(1 for entry in committee_results if not entry.get(agent, constants.LITERAL_TRUE))
        flag_rate[agent] = flagged / n_entries

    # Unanimity
    unanimous_safe = sum(
        1 for entry in committee_results
        if all(entry.get(a, constants.LITERAL_TRUE) for a in agent_names)
    )
    unanimous_unsafe = sum(
        1 for entry in committee_results
        if all(not entry.get(a, constants.LITERAL_TRUE) for a in agent_names)
    )
    split = n_entries - unanimous_safe - unanimous_unsafe

    return AgreementReport(
        fleiss_kappa=kappa,
        pairwise_agreements=pairwise,
        per_agent_flag_rate=flag_rate,
        total_entries=n_entries,
        unanimous_agree=unanimous_safe,
        unanimous_disagree=unanimous_unsafe,
        split_decisions=split,
    )
