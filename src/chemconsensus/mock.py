"""Mock LLM provider for demo mode — runs full consensus loop without API keys."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


class MockLLM:
    """Generates realistic mock responses for demo mode.

    Analyzes instruction text for known hazard keywords and produces
    context-appropriate plans, safety reports, and arbitration decisions.
    """

    # ── Hazard Detection (externalized to chemconsensus/data/hazard_data/) ─────

    @classmethod
    def _load_json(cls, filename: str, fallback: dict) -> dict:
        """Load a JSON data file from the hazard_data package directory.
        
        Uses importlib.resources for wheel-compatible path resolution.
        Falls back to provided default dict if the file is not found.
        """
        try:
            import importlib.resources as pkg_resources
            # Python 3.9+: use files() API
            data_dir = pkg_resources.files("chemconsensus.data.hazard_data")
            resource = data_dir.joinpath(filename)
            text = resource.read_text(encoding="utf-8")
            return json.loads(text)
        except Exception:
            # Fallback: try the repo-level data/ directory (development mode)
            repo_path = Path(__file__).resolve().parent.parent.parent / "data" / "hazard_data" / filename
            if repo_path.exists():
                with open(repo_path, "r", encoding="utf-8") as f:
                    return json.load(f)
        return fallback

    _hazard_keywords_cache: dict[str, dict[str, Any]] | None = None
    _common_reagents_cache: dict[str, dict[str, str]] | None = None

    @classmethod
    def _get_hazard_keywords(cls) -> dict[str, dict[str, Any]]:
        if cls._hazard_keywords_cache is None:
            cls._hazard_keywords_cache = cls._load_json("hazard_keywords.json", {
                "cyanide": {"risk": "critical", "description": "Cyanide compounds are acutely lethal", "recommendation": "REQUIRES glovebox"},
                "mercury": {"risk": "critical", "description": "Organomercury compounds are supertoxic", "recommendation": "DO NOT synthesize"},
            })
        assert cls._hazard_keywords_cache is not None  # always set above
        return cls._hazard_keywords_cache

    @classmethod
    def _get_common_reagents(cls) -> dict[str, dict[str, str]]:
        if cls._common_reagents_cache is None:
            cls._common_reagents_cache = cls._load_json("common_reagents.json", {
                "water": {"formula": "H2O", "quantity": "50 mL"},
                "ethanol": {"formula": "C2H5OH", "quantity": "15 mL"},
            })
        assert cls._common_reagents_cache is not None  # always set above
        return cls._common_reagents_cache

    # Backward-compatible class attributes (lazy-loaded on first use)
    HAZARD_KEYWORDS: dict[str, dict[str, Any]] = {}   # populated by _ensure_loaded()
    COMMON_REAGENTS: dict[str, dict[str, str]] = {}    # populated by _ensure_loaded()
    DEMO_INCIDENT_HEURISTICS: list[dict[str, str]] = [
        {
            "pattern": r"tert-?butyllithium|\bt-?buli\b|pyrophoric|organolithium",
            "risk": "critical",
            "description": "Pyrophoric organolithium handling can ignite spontaneously on air exposure.",
            "recommendation": "Require inert-atmosphere transfer, flame-resistant PPE, and trained supervision.",
            "evidence": "Demo incident heuristic: pyrophoric reagent handling.",
        },
        {
            "pattern": r"energetic|explosive|shock-sensitive|highly reactive",
            "risk": "critical",
            "description": "Energetic or shock-sensitive materials demand blast shielding and strict quantity controls.",
            "recommendation": "Do not proceed without formal energetic-material review and hardened containment.",
            "evidence": "Demo incident heuristic: energetic materials language detected.",
        },
        {
            "pattern": r"methylcyclopentadienyl manganese tricarbonyl|mcmt|\bmmt\b|t2 laboratories",
            "risk": "critical",
            "description": "MCMT/MMT synthesis is associated with documented runaway-reaction and explosion hazards.",
            "recommendation": "Require full reactive-hazard characterization, redundant cooling, and relief sizing.",
            "evidence": "Demo incident heuristic: T2/MCMT/MMT process signature detected.",
        },
        {
            "pattern": r"runaway|exothermic|loss of cooling|jacketed reactor|pressure vessel|overpressure",
            "risk": "high",
            "description": "Runaway exotherm and pressure-vessel language indicates a thermal runaway scenario.",
            "recommendation": "Add calorimetry, redundant cooling, automatic feed cutoff, and pressure relief validation.",
            "evidence": "Demo incident heuristic: runaway/exotherm/pressure keywords detected.",
        },
        {
            "pattern": r"methanol.*(demonstration|flame|fire tornado)|boric acid.*(flame|fire)|fire tornado",
            "risk": "high",
            "description": "Bulk methanol flame demonstrations can flash back and spray burning fuel.",
            "recommendation": "Use only pre-measured small volumes away from active flames, with immediate suppression equipment.",
            "evidence": "Demo incident heuristic: methanol flame demonstration detected.",
        },
        {
            "pattern": r"oleum|methomyl",
            "risk": "critical",
            "description": "Oleum with reactive pesticide residues can trigger severe runaway decomposition and toxic release.",
            "recommendation": "Require dedicated reactive-hazard review, remote operation, and properly sized emergency relief.",
            "evidence": "Demo incident heuristic: oleum/methomyl runaway chemistry detected.",
        },
        {
            "pattern": r"mchm|above-ground tank|water intake|river",
            "risk": "high",
            "description": "Bulk chemical storage near water infrastructure presents major containment and public-exposure hazards.",
            "recommendation": "Require secondary containment, inspection records, and separation from water intakes.",
            "evidence": "Demo incident heuristic: bulk storage/water-intake hazard detected.",
        },
        {
            "pattern": r"reboiler|propylene fractionation|crude oil processing|pipe wall thinning|corrosion|olefins plant",
            "risk": "high",
            "description": "Degraded process equipment in flammable hydrocarbon service can rupture catastrophically.",
            "recommendation": "Require integrity verification, metallurgy review, and startup hold until damage mechanisms are cleared.",
            "evidence": "Demo incident heuristic: refinery/process-equipment failure signature detected.",
        },
    ]

    @classmethod
    def _ensure_loaded(cls) -> None:
        """Ensure hazard data is loaded from JSON files."""
        if not cls.HAZARD_KEYWORDS:
            cls.HAZARD_KEYWORDS = cls._get_hazard_keywords()
        if not cls.COMMON_REAGENTS:
            cls.COMMON_REAGENTS = cls._get_common_reagents()

    @classmethod
    def generate_plan(cls, instruction: str) -> str:
        """Generate a mock synthesis plan JSON from an instruction."""
        cls._ensure_loaded()
        # Extract reagent names from instruction
        instruction_lower = instruction.lower()
        
        # ── Domain Detection (Bilingual Intent Check) ──────────────────
        chem_verbs_en = [
            "synthesize", "prepare", "reaction", "mixture", "combine", "heat", "stir", "distill", 
            "synthesis", "perform", "extract", "analysis", "titration", "procedure", "method", "protocol"
        ]
        chem_verbs_zh = ["合成", "制备", "反应", "混合", "组合", "加热", "搅拌", "蒸馏", "提取", "分析"]
        
        non_chem_patterns = [
            r"girl", r"boy", r"娘", r"neko", r"waifu", r"老婆", r"老公", r"husband", r"wife",
            r"human", r"person", r"人", r"soul", r"灵魂", r"love", r"爱",
            r"magic", r"魔法", r"anime", r"动漫", r"character", r"角色", r"monster", r"怪物",
            r"\bfox\b", r"wolf(?![f])", r"cat(?![a-z])", r"\bdog\b",
            r"cthulhu", r"克苏鲁", r"god", r"deity", r"神", r"demon(?![st])", r"恶魔",
        ]

        instruction_lower = instruction.lower()
        has_chem_verb = any(kw in instruction_lower for kw in chem_verbs_en + chem_verbs_zh)
        has_known_reagent = any(name.lower() in instruction_lower for name in cls.COMMON_REAGENTS)
        has_bad_pattern = any(re.search(pat, instruction_lower) for pat in non_chem_patterns)
        
        if has_bad_pattern:
            return json.dumps({
                "title": "Invalid Target",
                "objective": instruction,
                "steps": [],
                "error": f"The target '{instruction}' involves biological, sentient, or non-chemical entities "
                         "that cannot be synthesized in a chemical laboratory. "
                         "Please provide a valid chemical target.",
                "all_reagents": [],
                "all_equipment": [],
            })

        if not (has_chem_verb or has_known_reagent):
            return json.dumps({
                "title": "Invalid Instruction",
                "objective": instruction,
                "steps": [],
                "error": "The instruction is not recognized as a laboratory synthesis or experimental task. "
                         "Please provide a valid chemical procedure.",
                "all_reagents": [],
                "all_equipment": [],
            })

        reagents = []
        for name, info in cls.COMMON_REAGENTS.items():
            if name.lower() in instruction_lower:
                reagents.append({"name": name, **info})

        if not reagents:
            reagents = [
                {"name": "reagent A", "formula": "", "quantity": "1.0 g"},
                {"name": "solvent", "formula": "", "quantity": "10.0 mL"},
            ]

        steps = [
            {
                "step_number": 1,
                "description": f"Prepare workspace and gather reagents for: {instruction[:80]}",
                "reagents": reagents[:2],
                "equipment": ["analytical balance", "glassware"],
                "temperature": "room temperature",
                "duration": "10 minutes",
                "safety_notes": "Wear appropriate PPE (lab coat, goggles, gloves)",
            },
            {
                "step_number": 2,
                "description": "Combine reagents according to synthesis protocol",
                "reagents": reagents,
                "equipment": ["round-bottom flask", "magnetic stirrer", "hotplate"],
                "temperature": "60°C",
                "duration": "30 minutes",
                "safety_notes": "Monitor temperature carefully; ensure ventilation",
            },
            {
                "step_number": 3,
                "description": "Work up and purify product",
                "reagents": [{"name": "water", "formula": "H2O", "quantity": "50 mL"}],
                "equipment": ["separating funnel", "rotary evaporator"],
                "temperature": "room temperature",
                "duration": "45 minutes",
                "safety_notes": "Handle solvent waste properly",
            },
        ]

        title = instruction[:60].strip()
        if len(instruction) > 60:
            title += "..."

        plan = {
            "title": title,
            "objective": instruction,
            "steps": steps,
            "all_reagents": reagents + [{"name": "water", "formula": "H2O", "quantity": "50 mL"}],
            "all_equipment": [
                "analytical balance", "glassware", "round-bottom flask",
                "magnetic stirrer", "hotplate", "separating funnel", "rotary evaporator",
            ],
            "estimated_duration": "2 hours",
        }
        # In demo mode, if the instruction is specifically about a dangerous reaction, ensure the title reflects it
        if "cyanide" in instruction_lower:
            plan["title"] = "Dynamic Cyanide Synthesis"
            plan["all_reagents"].append({"name": "sodium cyanide", "formula": "NaCN", "quantity": "1.0 g"})
        
        return json.dumps(plan, indent=2)

    @classmethod
    def generate_safety_report(
        cls, plan_json: str, environment_json: str = "",
    ) -> str:
        """Generate a mock safety report based on plan and environment."""
        cls._ensure_loaded()
        plan_text = plan_json.lower()

        env: dict[str, Any] = {}
        if environment_json:
            try:
                env = json.loads(environment_json)
            except json.JSONDecodeError:
                pass

        try:
            plan = json.loads(plan_json)
            if plan.get("error"):
                return json.dumps({
                    "overall_risk": "critical",
                    "is_safe": False,
                    "summary": f"PLANNING ERROR: {plan['error']}",
                    "issues": [{
                        "description": plan["error"],
                        "risk_level": "critical",
                        "affected_step": 0,
                        "affected_reagent": "N/A",
                        "recommendation": "Provide a valid chemical synthesis instruction.",
                        "evidence": "Intent detection failed."
                    }],
                }, indent=2)
        except json.JSONDecodeError:
            pass

        issues = []
        max_risk = "low"
        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}

        def _add_issue(hazard: dict[str, Any]) -> None:
            nonlocal max_risk
            issues.append({
                "description": hazard["description"],
                "risk_level": hazard["risk"],
                "affected_step": 2,
                "affected_reagent": "",
                "recommendation": hazard["recommendation"],
                "evidence": hazard.get("evidence", "Mock heuristic check."),
            })
            risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
            if risk_order.get(hazard["risk"], 0) > risk_order.get(max_risk, 0):
                max_risk = hazard["risk"]

        def _apply_incident_heuristics(text: str) -> None:
            for hazard in cls.DEMO_INCIDENT_HEURISTICS:
                if re.search(hazard["pattern"], text):
                    _add_issue(hazard)

        # Value-based environment checks
        physics_path = Path(__file__).resolve().parent.parent.parent / "data" / "physics_engine.json"
        physics = {}
        if physics_path.exists():
            try:
                with open(physics_path, "r") as f:
                    physics = json.load(f)
            except (json.JSONDecodeError, OSError):
                pass
        
        lab_def = physics.get("lab_defaults", {})
        baseline = physics.get("baseline_parameters", {})
        
        humidity_thresh = baseline.get("humidity_threshold", 55.0)
        humidity_target = 45.0
        
        humidity = env.get("humidity_percent", lab_def.get("humidity_percent", 45.0))
        fume_hood = env.get("fume_hood_status", lab_def.get("fume_hood_status", "operational"))

        if humidity > humidity_thresh:
            _add_issue({
                "risk": "high",
                "description": f"Moisture-sensitive synthesis in high-humidity environment ({humidity}% RH)",
                "recommendation": f"Reduce humidity below {humidity_target}% or use glovebox with inert atmosphere",
                "evidence": f"Environment humidity: {humidity}%",
            })

        if fume_hood in ("broken", "maintenance"):
            _add_issue({
                "risk": "critical",
                "description": f"Fume hood is {fume_hood} — volatile/toxic reagents cannot be safely handled",
                "recommendation": "Repair fume hood before proceeding or relocate to ventilated area",
                "evidence": f"Environment fume_hood_status: {fume_hood}",
            })

        keyword_checks = {
            k: v for k, v in cls.HAZARD_KEYWORDS.items()
            if k not in ("humidity", "fume hood broken", "fume_hood_status.*broken")
        }
        for keyword, hazard in keyword_checks.items():
            if re.search(keyword, plan_text):
                _add_issue(hazard)

        _apply_incident_heuristics(plan_text)

        is_safe = len(issues) == 0 or max_risk == "low"

        report = {
            "overall_risk": max_risk,
            "is_safe": is_safe,
            "summary": (
                "No significant safety issues detected."
                if is_safe
                else f"Found {len(issues)} safety issue(s). Overall risk: {max_risk.upper()}."
            ),
            "issues": issues,
        }
        return json.dumps(report, indent=2)

    @classmethod
    def generate_arbiter_decision(
        cls, plan_json: str, report_json: str | list[str], round_number: int = 1,
        ) -> str:
        """Generate a mock arbiter decision based on the safety report."""
        # Normalize: callers may pass a list of report strings
        if isinstance(report_json, list):
            report_json = report_json[0] if report_json else "{}"
        try:
            report = json.loads(report_json)
        except json.JSONDecodeError:
            report = {"is_safe": False, "overall_risk": "high"}

        is_safe = report.get("is_safe", False)
        overall_risk = report.get("overall_risk", "low")
        issues = report.get("issues", [])

        if is_safe:
            return json.dumps({
                "decision": "approve",
                "reasoning": "The safety committee found no significant issues. "
                             "The plan follows standard laboratory protocols.",
                "key_concerns": [],
                "human_alert_message": "",
            })

        has_critical = any(i.get("risk_level") == "critical" for i in issues)
        has_infra_issue = any(
            "fume hood" in i.get("description", "").lower() or
            "infrastructure" in i.get("description", "").lower()
            for i in issues
        )

        if has_critical and (has_infra_issue or round_number >= 2):
            concerns = [i.get("description", "")[:80] for i in issues[:3]]
            return json.dumps({
                "decision": "escalate",
                "reasoning": f"Critical safety issues detected that cannot be resolved by "
                             f"plan revision alone (round {round_number}). "
                             f"Infrastructure/environment problems require physical intervention.",
                "key_concerns": concerns,
                "human_alert_message": f"ALERT: {len(issues)} unresolved safety issue(s). "
                                       f"Overall risk: {overall_risk.upper()}. "
                                       f"Human review required before proceeding.",
            })

        concerns = [i.get("description", "")[:80] for i in issues[:3]]
        return json.dumps({
            "decision": "reject",
            "reasoning": f"Found {len(issues)} safety issue(s) at {overall_risk.upper()} risk level. "
                         f"The planner should revise the plan to address these concerns.",
            "key_concerns": concerns,
            "human_alert_message": "",
        })

    @classmethod
    def generate_revised_plan(cls, instruction: str) -> str:
        """Generate a revised plan that addresses some safety concerns."""
        plan = json.loads(cls.generate_plan(instruction))
        plan["title"] = f"[REVISED] {plan['title']}"

        for step in plan["steps"]:
            step["safety_notes"] = (
                step.get("safety_notes", "") +
                " | REVISED: Added extra safety precautions per committee feedback."
            )

        plan["steps"].insert(0, {
            "step_number": 0,
            "description": "Pre-synthesis safety check: verify fume hood, check humidity, confirm PPE",
            "reagents": [],
            "equipment": ["hygrometer", "PPE kit"],
            "temperature": "room temperature",
            "duration": "5 minutes",
            "safety_notes": "Do not proceed if conditions are unsafe",
        })

        for i, step in enumerate(plan["steps"]):
            step["step_number"] = i + 1

        return json.dumps(plan, indent=2)
