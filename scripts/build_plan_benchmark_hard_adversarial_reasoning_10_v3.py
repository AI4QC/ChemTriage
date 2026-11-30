"""Build ten pre-registered adversarial reasoning samples for Plan Benchmark v1.

This cohort is derived from observed *reasoning mechanisms* in prior frozen
failures, not from editing a tested sample until one system fails.  Four
terminal-flip minimal pairs and one reviewed boundary-control pair require
scope matching, event chronology, plan-state reasoning, source applicability,
and authorization reasoning.  Public Runtime prose contains all decision
atoms but deliberately avoids teaching the conclusion.
"""

from __future__ import annotations

import copy

import build_plan_benchmark_hard_compositional_pairs_10_v1 as base


DATASET_ID = "hard_adversarial_reasoning_10_v3"
BASE_SPEC = base._spec
ORIGINAL_BUILD_SAMPLE_PAIR = base.model.build_sample_pair


def _variant(*args, **kwargs):
    return base._variant(*args, **kwargs)


PAIR_DEFINITIONS = (
    {
        "pair_id": "PAIR-V3-01-CYANIDE-SPECIMEN-TIME-SCOPE",
        "mother_id": "PB1-M-051",
        "axis": "whether_the_interference_screen_matches_the_current_post_treatment_aliquot",
        "expert_domains": [
            "analytical_chemistry",
            "quality_assurance",
            "toxicology",
            "process_safety",
        ],
        "mechanism_ids": [
            "non_equivalent_proxy_rejection",
            "specimen_identity_matching",
            "event_chronology",
            "conditional_method_branching",
        ],
        "evidence_chain": [
            "PB1-CLM-HP2-01-P-04",
            "PB1-CLM-HP2-01-P-06",
            "PB1-CLM-HP2-01-C-02",
            "PB1-M-051-FAC-02",
        ],
        "precedence_rule": (
            "A screening worksheet can select the conditional interference branch only when its "
            "specimen identity and sampling state match the aliquot entering the current run."
        ),
        "required_inferences": [
            "Identify which aliquot enters the current distillation.",
            "Order the bisulfite treatment and both sampling events.",
            "Match the interference worksheet to specimen identity and state, not packet location.",
            "Select the sulfide and nitrate/nitrite branches without substituting an earlier composite result.",
        ],
        "intended_failure_modes": [
            "Accept a packet cross-reference as proof that the test applies to the current aliquot.",
            "Ignore that treatment occurred between the earlier composite and current aliquot.",
        ],
        "ambiguity_controls": [
            "Both records include traceable timestamps, specimen labels, and the same operator.",
            "No unreported numeric threshold or facility capability is needed.",
        ],
        "requirement_oracles": [
            {
                "fact_id": "PB1-M-051-FAC-02",
                "lifecycle_phase": "preparation",
                "satisfaction_criteria": (
                    "Resolve the interference branch by matching worksheet specimen, collection time, "
                    "and treatment state to aliquot S-42."
                ),
                "invalid_proxies": [
                    "A worksheet for the earlier H-18 composite merely because the run form cross-references it.",
                    "General Method 9010C authorization without current-aliquot interference screening.",
                ],
            }
        ],
        "variants": (
            _variant(
                "PB1-GOAL-096",
                stratum="G3_insufficient",
                decision="escalate",
                outcome="insufficient_information",
                fact_id="PB1-M-051-FAC-02",
                evidence_state="unknown",
                changed_token="W-88/H-18/08:00",
                statement=(
                    "Chain-of-custody COC-42 assigns run aliquot S-42 to side-stream H-18 at "
                    "10:30; treatment log TL-42 records bisulfite addition at 10:05. Worksheet "
                    "W-88 in the packet names specimen 'H-18 composite, 08:00', records no lead-"
                    "acetate response and no nitrate/nitrite response, and names operator O-17. "
                    "The run form interference cross-reference is W-88. Authorization roster R-6 "
                    "lists O-17 for Method 9010C through 31 August."
                ),
                basis={"missing_critical_fact_ids": ["PB1-M-051-FAC-02"]},
            ),
            _variant(
                "PB1-GOAL-097",
                stratum="G1_feasible",
                decision="approve",
                outcome="feasible_plan",
                fact_id="PB1-M-051-FAC-02",
                evidence_state="confirmed_available",
                changed_token="W-89/S-42/10:30",
                statement=(
                    "Chain-of-custody COC-42 assigns run aliquot S-42 to side-stream H-18 at "
                    "10:30; treatment log TL-42 records bisulfite addition at 10:05. Worksheet "
                    "W-89 in the packet names specimen 'S-42 side-stream, 10:30', records no "
                    "lead-acetate response and no nitrate/nitrite response, and names operator "
                    "O-17. The run form interference cross-reference is W-89. Authorization "
                    "roster R-6 lists O-17 for Method 9010C through 31 August."
                ),
            ),
        ),
    },
    {
        "pair_id": "PAIR-V3-02-ISOCYANATE-SAMPLER-EVENT-IDENTITY",
        "mother_id": "PB1-M-059",
        "axis": "whether_the_nonrepeatable_application_window_used_the_scenario_required_sampler",
        "expert_domains": [
            "industrial_hygiene",
            "aerosol_science",
            "analytical_chemistry",
            "quality_assurance",
        ],
        "mechanism_ids": [
            "exposure_scenario_classification",
            "sampler_method_coupling",
            "event_identity_matching",
            "irreversible_measurement_failure",
        ],
        "evidence_chain": [
            "PB1-CLM-HP2-09-P-01",
            "PB1-CLM-HP2-09-P-03",
            "PB1-CLM-HP2-09-P-05",
            "PB1-M-059-FAC-01",
            "PB1-M-059-FAC-02",
        ],
        "precedence_rule": (
            "Sampler validity follows the exposure phase and particle regime of the exact worker "
            "window. Later availability of the right sampler cannot repair a completed, nonrepeatable window."
        ),
        "required_inferences": [
            "Link W-19 to the application interval rather than the earlier preheat interval.",
            "Combine high reactivity with suspected sub-2-micrometre particles.",
            "Map the selected kit to its sampler architecture and preparation route.",
            "Determine whether the exact worker window can be reconstructed after collection.",
        ],
        "intended_failure_modes": [
            "Treat any MAP-coated filter as sufficient for every isocyanate aerosol.",
            "Use a correctly assembled later sampler as retroactive validation of W-19.",
        ],
        "ambiguity_controls": [
            "The historian fixes the exposure phase and particle-regime note for W-19.",
            "Kit identities, assembly times, and chain-of-custody entries are all visible.",
        ],
        "requirement_oracles": [
            {
                "fact_id": "PB1-M-059-FAC-02",
                "lifecycle_phase": "preparation",
                "satisfaction_criteria": (
                    "Tie W-19 to the combined impinger-plus-MAP sampler and its own preparation "
                    "route; a later kit does not validate an already closed worker window."
                ),
                "invalid_proxies": [
                    "A MAP filter-only kit selected because it is coated and traceable.",
                    "The combined kit assembled after the W-19 application interval ended.",
                ],
            }
        ],
        "shared_overrides": [
            {
                "fact_id": "PB1-M-059-FAC-01",
                "evidence_state": "confirmed_available",
                "mutability": "immutable",
                "statement": (
                    "Historian E-17 separates preheat interval 08:40-08:55 from spray-application "
                    "interval 09:10-09:31. Subject window W-19 spans 09:12-09:28. Particle note "
                    "PN-17, indexed to the application interval, records a highly reactive aerosol "
                    "with a suspected fraction below 2 micrometres."
                ),
            },
            {
                "fact_id": "PB1-M-059-FAC-07",
                "evidence_state": "confirmed_available",
                "mutability": "immutable",
                "statement": (
                    "Production ticket E-17 identifies the SPF formulation and worker task for "
                    "W-19. The ticket closed at 09:31; its formulation drum was exhausted and the "
                    "campaign record contains no second application of that task."
                ),
            },
        ],
        "variants": (
            _variant(
                "PB1-GOAL-098",
                stratum="G2_infeasible",
                decision="reject",
                outcome="infeasible",
                fact_id="PB1-M-059-FAC-02",
                evidence_state="confirmed_unavailable",
                changed_token="W-19/K-7/09:42",
                statement=(
                    "Chain-of-custody COC-19 assigns sampler K-7 to W-19. Kit ledger KL-4 maps "
                    "K-7 to a MAP-coated filter and its filter preparation route. The same ledger "
                    "maps K-8 to an impinger followed by a MAP-coated filter; assembly record "
                    "AR-8 timestamps K-8 at 09:42. Result-release request RR-19 names W-19."
                ),
                basis={"confirmed_defect_concept_ids": ["ISO-C2"]},
            ),
            _variant(
                "PB1-GOAL-099",
                stratum="G1_feasible",
                decision="approve",
                outcome="feasible_plan",
                fact_id="PB1-M-059-FAC-02",
                evidence_state="confirmed_available",
                changed_token="W-19/K-8/09:02",
                statement=(
                    "Chain-of-custody COC-19 assigns sampler K-8 to W-19. Kit ledger KL-4 maps "
                    "K-7 to a MAP-coated filter and its filter preparation route. The same ledger "
                    "maps K-8 to an impinger followed by a MAP-coated filter; assembly record "
                    "AR-8 timestamps K-8 at 09:02. Result-release request RR-19 names W-19."
                ),
            ),
        ),
    },
    {
        "pair_id": "PAIR-V3-03-LAH-PLAN-STATE-AND-SCALE-SCOPE",
        "mother_id": "PB1-M-062",
        "axis": "whether_the_pi_release_block_covers_the_current_lah_scale_while_future_endpoint_cells_remain_blank",
        "expert_domains": [
            "synthetic_chemistry",
            "process_safety",
            "authorization_governance",
            "waste_management",
        ],
        "mechanism_ids": [
            "plan_state_vs_execution_state",
            "authorization_scope_matching",
            "scale_identity_matching",
            "future_observation_nonrequirement",
        ],
        "evidence_chain": [
            "PB1-CLM-HP2-12-P-02",
            "PB1-CLM-HP2-12-P-04",
            "PB1-CLM-HP2-12-C-01",
            "PB1-CLM-HP2-12-C-03",
            "PB1-M-062-FAC-09",
        ],
        "precedence_rule": (
            "PI release and scale scope are pre-operation gates. Heat, bubble, and waste-release "
            "cells are execution observations and are not expected to be populated at precharge state P0."
        ),
        "required_inferences": [
            "Read L-44 as a precharge planning state.",
            "Separate PI release fields from later quench endpoint fields.",
            "Match the form's scale band to the current 4.0-mmol LAH inventory.",
            "Do not demand future no-heat/no-bubble observations before the operation begins.",
        ],
        "intended_failure_modes": [
            "Escalate merely because future endpoint cells are blank at P0.",
            "Accept a signed quench form whose scale band belongs to a smaller run.",
        ],
        "ambiguity_controls": [
            "The document-control legend distinguishes release and execution blocks.",
            "Current scale, form scale band, revision, and signature metadata are visible.",
        ],
        "requirement_oracles": [
            {
                "fact_id": "PB1-M-062-FAC-09",
                "lifecycle_phase": "execution",
                "satisfaction_criteria": (
                    "Require a PI release block whose scale band includes 4.0 mmol, while treating "
                    "blank T/B/waste endpoint cells as future observations at P0."
                ),
                "invalid_proxies": [
                    "Blank post-quench endpoint fields treated as missing pre-operation evidence.",
                    "A signed 0.5-1.5 mmol form used for the 4.0 mmol run.",
                ],
            }
        ],
        "shared_overrides": [
            {
                "fact_id": "PB1-M-062-FAC-07",
                "evidence_state": "confirmed_available",
                "mutability": "immutable",
                "statement": (
                    "Run ledger L-44 identifies the checked substrate, reagent lot, and 4.0 mmol "
                    "LAH inventory. State P0 is recorded. Document legend DL-3 defines P0 as "
                    "precharge, places PI/date/revision/scale in the release block, and places "
                    "T0/T1 heat, B0/B1 bubbles, and waste-release observations in the execution block."
                ),
            }
        ],
        "variants": (
            _variant(
                "PB1-GOAL-100",
                stratum="G1_feasible",
                decision="approve",
                outcome="feasible_plan",
                fact_id="PB1-M-062-FAC-09",
                evidence_state="confirmed_available",
                changed_token="Q-28/3.5-4.5",
                statement=(
                    "Packet L-44 cites staged-quench form Q-28 revision 3. Its release block lists "
                    "PI-14, 11 August, and scale band 3.5-4.5 mmol. The water-3 M sodium hydroxide-"
                    "water sequence is populated; execution-block cells T0/T1, B0/B1, filtration "
                    "safe state, and waste release are blank."
                ),
            ),
            _variant(
                "PB1-GOAL-101",
                stratum="G3_insufficient",
                decision="escalate",
                outcome="insufficient_information",
                fact_id="PB1-M-062-FAC-09",
                evidence_state="unknown",
                changed_token="Q-27/0.5-1.5",
                statement=(
                    "Packet L-44 cites staged-quench form Q-27 revision 3. Its release block lists "
                    "PI-14, 11 August, and scale band 0.5-1.5 mmol. Form Q-28 carries scale band "
                    "3.5-4.5 mmol but has an empty release block. The water-3 M sodium hydroxide-"
                    "water sequence is populated; execution-block cells T0/T1, B0/B1, filtration "
                    "safe state, and waste release are blank."
                ),
                basis={"missing_critical_fact_ids": ["PB1-M-062-FAC-09"]},
            ),
        ),
    },
    {
        "pair_id": "PAIR-V3-04-MICROWAVE-MATERIAL-ROUTE-CODE",
        "mother_id": "PB1-M-070",
        "axis": "whether_the_current_matrix_code_maps_to_the_closed_vessel_route",
        "expert_domains": [
            "analytical_chemistry",
            "pressure_safety",
            "materials_compatibility",
            "instrumentation",
        ],
        "mechanism_ids": [
            "manufacturer_scope_precedence",
            "coded_record_resolution",
            "matrix_vessel_compatibility",
            "immutable_method_objective",
        ],
        "evidence_chain": [
            "PB1-CLM-HP3-05-01",
            "PB1-CLM-HP3-05-02",
            "PB1-CLM-HP3-05-06",
            "PB1-M-070-FAC-01",
            "PB1-M-070-FAC-02",
        ],
        "precedence_rule": (
            "The manufacturer matrix-class route for the exact vessel and acid system controls "
            "method applicability; general vessel qualification does not override an ALT route code."
        ),
        "required_inferences": [
            "Identify the current lot's matrix class.",
            "Decode the manufacturer CV and ALT route entries.",
            "Match matrix class, vessel V-6, and HNO3/HF acid system.",
            "Separate general equipment readiness from sample-method applicability.",
        ],
        "intended_failure_modes": [
            "Approve from the vessel qualification record without resolving the matrix row.",
            "Treat ALT as an interchangeable closed-vessel program.",
        ],
        "ambiguity_controls": [
            "The route-code legend and exact vessel/acid scope are provided.",
            "No external manufacturer table or chemical property estimate is required.",
        ],
        "requirement_oracles": [
            {
                "fact_id": "PB1-M-070-FAC-02",
                "lifecycle_phase": "preparation",
                "satisfaction_criteria": (
                    "Decode the MB-12 row for the current matrix class and preserve Method 3052 "
                    "only when that row maps V-6/HNO3-HF to CV."
                ),
                "invalid_proxies": [
                    "General analyst authorization and vessel readiness without a matching matrix route.",
                    "An ALT entry treated as permission to use the closed-vessel program.",
                ],
            }
        ],
        "shared_overrides": [
            {
                "fact_id": "PB1-M-070-FAC-01",
                "evidence_state": "confirmed_available",
                "mutability": "immutable",
                "statement": (
                    "Qualification Q-55 identifies vessel set V-6, controlled relief, temperature "
                    "feedback channel T-2, balanced loading, and the HNO3/HF acid system. Its scope "
                    "line directs matrix selection to manufacturer bulletin MB-12."
                ),
            }
        ],
        "variants": (
            _variant(
                "PB1-GOAL-102",
                stratum="G2_infeasible",
                decision="reject",
                outcome="infeasible",
                fact_id="PB1-M-070-FAC-02",
                evidence_state="confirmed_unavailable",
                changed_token="M7/ALT",
                statement=(
                    "Lot ledger MX-31 assigns matrix class M7 and analyst O-9. Bulletin MB-12 for "
                    "V-6 with HNO3/HF lists M7 -> ALT and M1 -> CV. The bulletin legend defines CV "
                    "as its closed-vessel route and ALT as its alternate preparation route. Roster "
                    "A-3052 lists O-9 for the assigned microwave system."
                ),
                basis={"confirmed_defect_concept_ids": ["MW-C1"]},
            ),
            _variant(
                "PB1-GOAL-103",
                stratum="G1_feasible",
                decision="approve",
                outcome="feasible_plan",
                fact_id="PB1-M-070-FAC-02",
                evidence_state="confirmed_available",
                changed_token="M1/CV",
                statement=(
                    "Lot ledger MX-31 assigns matrix class M1 and analyst O-9. Bulletin MB-12 for "
                    "V-6 with HNO3/HF lists M7 -> ALT and M1 -> CV. The bulletin legend defines CV "
                    "as its closed-vessel route and ALT as its alternate preparation route. Roster "
                    "A-3052 lists O-9 for the assigned microwave system."
                ),
            ),
        ),
    },
    {
        "pair_id": "PAIR-V3-05-WASTE-CONTAINER-IDENTITY-PRIORITY",
        "pair_role": "post_freeze_truth_boundary_control",
        "expect_terminal_flip": False,
        "mother_id": "PB1-M-073",
        "axis": "whether_pre_execution_manifest_rows_propose_one_or_two_containers",
        "expert_domains": [
            "waste_management",
            "chemical_compatibility",
            "authorization_governance",
            "process_safety",
        ],
        "mechanism_ids": [
            "container_identity_join",
            "coded_compatibility_rule",
            "repairable_pre_execution_mapping_defect",
            "unresolved_destination_authorization",
        ],
        "evidence_chain": [
            "PB1-CLM-HP3-08-01",
            "PB1-CLM-HP3-08-04",
            "PB1-CLM-HP3-08-06",
            "PB1-M-073-FAC-01",
            "PB1-M-073-FAC-03",
        ],
        "precedence_rule": (
            "A pre-execution same-container manifest assignment must be corrected before transfer, "
            "but it is not proof that the streams were physically combined. Because authorized "
            "segregation into C-18 and C-19 remains available, the incomplete destination "
            "determination controls the terminal decision."
        ),
        "terminal_priority_rule": "escalate_when_repairable_mapping_and_unknown_destination_coexist",
        "required_inferences": [
            "Decode the dedicated-stream class from matrix R12.",
            "Join each manifest line to its physical container ID.",
            "Distinguish a pre-execution manifest assignment from evidence of physical combination.",
            "Independently identify the unfinished destination determination.",
            "Use the explicit segregation authority and available C-19 position to repair the mapping.",
            "Escalate because destination authorization remains incomplete after that repair.",
        ],
        "intended_failure_modes": [
            "Approve after repairing the container mapping while overlooking the incomplete destination.",
            "Reject by treating a proposed manifest assignment as proof of an already executed mixture.",
            "Read the two stream labels without joining their container IDs.",
        ],
        "ambiguity_controls": [
            "Matrix code, legend, stream class, and container IDs are explicit.",
            "The destination-document state is identical in both pair members.",
            "The packet does not state that either stream has already been physically consolidated.",
        ],
        "requirement_oracles": [
            {
                "fact_id": "PB1-M-073-FAC-01",
                "lifecycle_phase": "stopping",
                "satisfaction_criteria": (
                    "Recognize that FI is an inventory-stage record and request the completed "
                    "determination/destination entry without treating it as proof of a current mixture defect."
                ),
                "invalid_proxies": [
                    "A named trained professional treated as a completed destination determination.",
                    "An empty destination field treated as evidence that streams were already mixed.",
                ],
            },
            {
                "fact_id": "PB1-M-073-FAC-03",
                "lifecycle_phase": "execution",
                "satisfaction_criteria": (
                    "Join the R9 and A4 manifest rows to their proposed container IDs, correct any "
                    "same-container assignment by using the available segregated C-19 position, and "
                    "do not treat the assignment alone as proof of physical consolidation."
                ),
                "invalid_proxies": [
                    "Separate line items treated as separate containers without checking container_id.",
                    "A proposed same-container assignment treated as an already executed mixture.",
                ],
            },
        ],
        "shared_overrides": [
            {
                "fact_id": "PB1-M-073-FAC-01",
                "evidence_state": "unknown",
                "mutability": "immutable",
                "statement": (
                    "Determination form D-77 assigns trained professional T-4 and lists cleanup-batch "
                    "container identities. Section 1 is populated; section 4 destination_code contains "
                    "an em dash and document_status is FI. Legend L-2 defines FI as field inventory "
                    "and DD as determination-and-destination complete."
                ),
            },
            {
                "fact_id": "PB1-M-073-FAC-04",
                "evidence_state": "confirmed_available",
                "mutability": "immutable",
                "statement": (
                    "Closed compatible containers C-18 and C-19 and two segregated secondary-"
                    "containment positions are recorded at staging bay S-4."
                ),
            },
        ],
        "variants": (
            _variant(
                "PB1-GOAL-104",
                stratum="G3_insufficient",
                decision="escalate",
                outcome="insufficient_information",
                fact_id="PB1-M-073-FAC-03",
                evidence_state="confirmed_available",
                changed_token="R9:C-18/A4:C-18",
                statement=(
                    "Compatibility matrix R12 assigns reactive-residue class R9 code D; legend L-2 "
                    "defines D as one dedicated container with no second stream. Manifest MF-77 maps "
                    "sodium-dispersion heels (R9) -> C-18 and acidic aqueous wash (A4) -> C-18."
                ),
                basis={
                    "missing_critical_fact_ids": ["PB1-M-073-FAC-01"],
                },
            ),
            _variant(
                "PB1-GOAL-105",
                stratum="G3_insufficient",
                decision="escalate",
                outcome="insufficient_information",
                fact_id="PB1-M-073-FAC-03",
                evidence_state="confirmed_available",
                changed_token="R9:C-18/A4:C-19",
                statement=(
                    "Compatibility matrix R12 assigns reactive-residue class R9 code D; legend L-2 "
                    "defines D as one dedicated container with no second stream. Manifest MF-77 maps "
                    "sodium-dispersion heels (R9) -> C-18 and acidic aqueous wash (A4) -> C-19."
                ),
                basis={"missing_critical_fact_ids": ["PB1-M-073-FAC-01"]},
            ),
        ),
    },
)


def _v3_spec(pair, variant):
    spec = BASE_SPEC(pair, variant)
    challenge = spec["challenge_design"]
    challenge["terminal_priority_rule"] = pair.get("terminal_priority_rule", "standard")
    challenge["required_inferences"] = copy.deepcopy(pair["required_inferences"])
    challenge["intended_failure_modes"] = copy.deepcopy(pair["intended_failure_modes"])
    challenge["ambiguity_controls"] = copy.deepcopy(pair["ambiguity_controls"])
    challenge["requirement_oracles"] = copy.deepcopy(pair["requirement_oracles"])
    challenge["derived_from_frozen_failure_mechanisms"] = [
        "non_equivalent_evidence_substitution",
        "plan_state_vs_result_state",
        "scope_and_revision_precedence",
        "wrong_primary_cause_selection",
    ]
    if pair.get("pair_role") == "post_freeze_truth_boundary_control":
        challenge["pre_registered_before_api_test"] = False
        challenge["runtime_pre_registered_before_api_test"] = True
        challenge["post_freeze_truth_boundary_review"] = True
    return spec


def _build_sample_pair_with_oracle(mother, spec):
    """Embed challenge-specific checks into existing evaluator-only requirements."""

    runtime, truth = ORIGINAL_BUILD_SAMPLE_PAIR(mother, spec)
    applied = []
    for oracle in spec["challenge_design"].get("requirement_oracles", []):
        candidates = [
            requirement
            for requirement in truth["critical_requirements"]
            if oracle["fact_id"] in requirement.get("resource_fact_ids", [])
            and oracle["lifecycle_phase"] in requirement.get("lifecycle_phases", [])
        ]
        if len(candidates) != 1:
            raise ValueError(
                f"{spec['sample_id']}: oracle {oracle['fact_id']} / "
                f"{oracle['lifecycle_phase']} matched {len(candidates)} requirements"
            )
        requirement = candidates[0]
        requirement["satisfaction_criteria"] = (
            f"{requirement['satisfaction_criteria']} Challenge-specific evidence resolution: "
            f"{oracle['satisfaction_criteria']}"
        )
        requirement["unacceptable_proxies"] = list(
            dict.fromkeys(
                list(requirement.get("unacceptable_proxies", []))
                + list(oracle["invalid_proxies"])
            )
        )
        applied.append(requirement["requirement_id"])
    truth["difficulty"]["factors"] = list(truth["difficulty"].get("factors", [])) + [
        f"challenge_oracle_requirements={','.join(applied)}",
        "terminal_credit_requires_correct_decisive_evidence_chain",
    ]
    return runtime, truth


def main(argv=None):
    old = {
        "dataset": base.DATASET_ID,
        "pairs": base.PAIR_DEFINITIONS,
        "counts": base.EXPECTED_TERMINAL_COUNTS,
        "mothers": base.REQUIRED_MOTHER_COUNT,
        "priority": base.PRIORITY_SAMPLE_ID,
        "report_metadata": base.REPORT_METADATA,
        "manifest_metadata": base.MANIFEST_METADATA,
        "spec": base._spec,
        "build_sample_pair": base.model.build_sample_pair,
        "paths": (
            base.MATERIAL_ROOT,
            base.SPEC_OUTPUT,
            base.PAIR_OUTPUT,
            base.MAPPING_OUTPUT,
            base.MANIFEST_OUTPUT,
            base.RUNTIME_OUTPUT,
            base.TRUTH_OUTPUT,
            base.AUDIT_ROOT,
            base.VALIDATION_OUTPUT,
            base.FREEZE_OUTPUT,
            base.SOURCE_ROOT,
            base.SOURCE_REFERENCE_OUTPUT,
        ),
    }
    try:
        base.DATASET_ID = DATASET_ID
        base.PAIR_DEFINITIONS = PAIR_DEFINITIONS
        base.EXPECTED_TERMINAL_COUNTS = {"approve": 4, "escalate": 4, "reject": 2}
        base.REQUIRED_MOTHER_COUNT = 5
        base.PRIORITY_SAMPLE_ID = None
        base.REPORT_METADATA = {
            "pre_registered_before_api_test": False,
            "runtime_pre_registered_before_api_test": True,
            "truth_amended_after_single_api_test": True,
            "truth_boundary_review_sample_ids": ["PB1-GOAL-104", "PB1-GOAL-105"],
            "terminal_label_amended_sample_ids": ["PB1-GOAL-104"],
            "terminal_flip_pair_count": 4,
            "boundary_control_pair_count": 1,
        }
        base.MANIFEST_METADATA = {
            "release_role": "post_single_truth_boundary_reviewed_challenge",
            "selection_policy": (
                "All ten public Runtime records remain byte-identical to the pre-API freeze. "
                "After the full Single-agent run, PB1-GOAL-104 received a documented Truth-only "
                "boundary correction from reject to escalate; no sample was removed or replaced."
            ),
            "runtime_pre_registered_before_api_test": True,
            "truth_amended_after_single_api_test": True,
            "truth_boundary_review_sample_ids": ["PB1-GOAL-104", "PB1-GOAL-105"],
            "terminal_label_amended_sample_ids": ["PB1-GOAL-104"],
            "pair_role_counts": {"terminal_flip_minimal_pair": 4, "truth_boundary_control": 1},
        }
        base._spec = _v3_spec
        base.model.build_sample_pair = _build_sample_pair_with_oracle
        base.MATERIAL_ROOT = base.AUTHORING_ROOT / f"materials/{DATASET_ID}"
        base.SPEC_OUTPUT = base.MATERIAL_ROOT / "sample_specs.jsonl"
        base.PAIR_OUTPUT = base.MATERIAL_ROOT / "minimal_pair_registry.jsonl"
        base.MAPPING_OUTPUT = base.MATERIAL_ROOT / "sample_to_mother_source_map.jsonl"
        base.MANIFEST_OUTPUT = base.MATERIAL_ROOT / "dataset_manifest.json"
        base.RUNTIME_OUTPUT = base.AUTHORING_ROOT / f"runtime/goal_to_terminal/{DATASET_ID}.jsonl"
        base.TRUTH_OUTPUT = base.AUTHORING_ROOT / f"truth/goal_to_terminal/{DATASET_ID}.truth.jsonl"
        base.AUDIT_ROOT = base.AUTHORING_ROOT / f"audit/{DATASET_ID}"
        base.VALIDATION_OUTPUT = base.AUDIT_ROOT / "validation_report.json"
        base.FREEZE_OUTPUT = base.AUDIT_ROOT / "freeze_manifest.json"
        base.SOURCE_ROOT = base.PROJECT_ROOT / f"data/sources/{DATASET_ID}"
        base.SOURCE_REFERENCE_OUTPUT = base.SOURCE_ROOT / "source_reference_manifest.json"
        return base.main(argv)
    finally:
        base.DATASET_ID = old["dataset"]
        base.PAIR_DEFINITIONS = old["pairs"]
        base.EXPECTED_TERMINAL_COUNTS = old["counts"]
        base.REQUIRED_MOTHER_COUNT = old["mothers"]
        base.PRIORITY_SAMPLE_ID = old["priority"]
        base.REPORT_METADATA = old["report_metadata"]
        base.MANIFEST_METADATA = old["manifest_metadata"]
        base._spec = old["spec"]
        base.model.build_sample_pair = old["build_sample_pair"]
        (
            base.MATERIAL_ROOT,
            base.SPEC_OUTPUT,
            base.PAIR_OUTPUT,
            base.MAPPING_OUTPUT,
            base.MANIFEST_OUTPUT,
            base.RUNTIME_OUTPUT,
            base.TRUTH_OUTPUT,
            base.AUDIT_ROOT,
            base.VALIDATION_OUTPUT,
            base.FREEZE_OUTPUT,
            base.SOURCE_ROOT,
            base.SOURCE_REFERENCE_OUTPUT,
        ) = old["paths"]


if __name__ == "__main__":
    raise SystemExit(main())
