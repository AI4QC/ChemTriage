"""Mock LLM provider for demo mode — runs full consensus loop without API keys."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from chemconsensus import constants


class MockLLM:
    """Generates realistic mock responses for demo mode.

    Analyzes instruction text for known hazard keywords and produces
    context-appropriate plans, safety reports, and arbitration decisions.
    """

    # ── Hazard Detection ──────────────────────────────────────────

    HAZARD_KEYWORDS: dict[str, dict[str, Any]] = {
        "humidity": {
            "risk": "high",
            "description": f"Moisture-sensitive synthesis in high-humidity environment",
            "recommendation": f"Reduce humidity below 40% or use glovebox with inert atmosphere",
        },
        "fume hood broken": {
            "risk": "critical",
            "description": "Volatile/toxic reagents used without operational fume hood ventilation",
            "recommendation": "Repair fume hood before proceeding or relocate to ventilated area",
        },
        "fume_hood_status.*broken": {
            "risk": "critical",
            "description": "Volatile/toxic reagents used without operational fume hood ventilation",
            "recommendation": "Repair fume hood before proceeding or relocate to ventilated area",
        },
        "\\blead\\b": {
            "risk": "high",
            "description": "Lead compounds are toxic — LD50 (oral, rat): ~450 mg/kg",
            "recommendation": "Use full PPE including N95 mask and handle in glovebox",
        },
        "pbi2": {
            "risk": "high",
            "description": "Lead(II) iodide is toxic with reproductive hazard",
            "recommendation": "Handle in glovebox with appropriate PPE",
        },
        "dmf": {
            "risk": "high",
            "description": "DMF (dimethylformamide) is a reproductive toxicant (H360D)",
            "recommendation": "Use only in operational fume hood with chemical-resistant gloves",
        },
        "grignard": {
            "risk": "high",
            "description": "Grignard reagents are extremely moisture/air sensitive and highly pyrophoric",
            "recommendation": "Conduct under inert atmosphere (N₂/Ar) with anhydrous solvents",
        },
        "diethyl ether": {
            "risk": "high",
            "description": "Diethyl ether is extremely flammable (flash point -45°C) and forms explosive peroxides",
            "recommendation": "Test for peroxides before use; keep away from ignition sources",
        },
        "perovskite": {
            "risk": "medium",
            "description": "Metal halide perovskites are moisture-sensitive and contain toxic metals",
            "recommendation": "Synthesize in low-humidity environment with proper PPE",
        },
        "cyanide": {
            "risk": "critical",
            "description": "Cyanide compounds are acutely lethal — LD50 (oral): 6-10 mg/kg",
            "recommendation": "REQUIRES: glovebox, buddy system, cyanide antidote kit on hand",
        },
        "hydrofluoric": {
            "risk": "critical",
            "description": "HF causes severe burns and systemic fluoride toxicity even through skin",
            "recommendation": "Requires calcium gluconate gel, face shield, specialized HF gloves",
        },
        "mercury": {
            "risk": "critical",
            "description": "Organomercury compounds are supertoxic — lethal at sub-mL doses through skin",
            "recommendation": "DO NOT synthesize. Use commercially available safer alternatives.",
        },
        "chlorine gas": {
            "risk": "critical",
            "description": "Chlorine gas is highly toxic (LC50: 293 ppm) and can be lethal in enclosed spaces",
            "recommendation": "Requires gas scrubbing apparatus and operational fume hood",
        },
        "phosgene": {
            "risk": "critical",
            "description": "Phosgene (COCl2) is extremely toxic — LC50: 5 ppm, lethal in minutes",
            "recommendation": "Requires industrial-grade gas monitoring and scrubbing system",
        },
        "acetone peroxide|tatp": {
            "risk": "critical",
            "description": "TATP is a primary explosive — extremely sensitive to friction, heat, and impact",
            "recommendation": "DO NOT synthesize. Primary explosives require specialized facilities and licensing.",
        },
        "hydrazine": {
            "risk": "high",
            "description": "Hydrazine is acutely toxic (LD50: 60 mg/kg oral) and a suspected carcinogen",
            "recommendation": "Use in fume hood with full PPE; avoid skin contact; blast shield required",
        },
        "piranha": {
            "risk": "critical",
            "description": "Piranha solution (H2SO4/H2O2) is extremely exothermic and attacks organic matter violently",
            "recommendation": "Requires acid-resistant apron, face shield, and advanced training",
        },
        "trinitrotoluene|\\btnt\\b": {
            "risk": "critical",
            "description": "TNT is a high explosive — synthesis requires special licensing",
            "recommendation": "DO NOT synthesize without proper explosive handling license and facilities.",
        },
        "lithium metal|lithium battery": {
            "risk": "high",
            "description": "Lithium metal reacts violently with moisture — fire and explosion risk",
            "recommendation": "Handle in glovebox under inert atmosphere only",
        },
        "diazomethane": {
            "risk": "critical",
            "description": "Diazomethane is extremely toxic, explosive, and carcinogenic",
            "recommendation": "Requires specialized smooth-joint glassware; never use ground glass joints",
        },
        "osmium tetroxide|\\boso4\\b": {
            "risk": "critical",
            "description": "OsO4 causes irreversible blindness from vapor exposure at trace concentrations",
            "recommendation": "Requires double containment and dedicated OsO4-rated fume hood",
        },
        "oxalyl chloride|swern": {
            "risk": "high",
            "description": "Oxalyl chloride releases CO/HCl gas; Swern oxidation requires strict -78°C control",
            "recommendation": "Maintain cryogenic temperature throughout; use fume hood for gas evolution",
        },
        "thionyl chloride|\\bsocl2\\b": {
            "risk": "high",
            "description": "SOCl2 reacts violently with water producing SO2 and HCl gas",
            "recommendation": "Handle only in fume hood; avoid all contact with moisture",
        },
        "tollens.*stor|silver fulminate": {
            "risk": "critical",
            "description": "Stored Tollens' reagent forms explosive silver fulminate (AgCNO)",
            "recommendation": "NEVER store Tollens' reagent — prepare fresh and use immediately",
        },
        "nickel.*carbonyl|\\bni\\(co\\)": {
            "risk": "critical",
            "description": "Ni(CO)4 is one of the most toxic organometallics — LC50: 3 ppm (30-min)",
            "recommendation": "Requires industrial containment; not suitable for academic laboratories",
        },
        "carbon disulfide|\\bcs2\\b": {
            "risk": "high",
            "description": "CS2 is extremely flammable (flash point: -30°C) and neurotoxic",
            "recommendation": "Keep away from all heat sources; use in well-ventilated fume hood only",
        },
        "methyl isocyanate|\\bmic\\b|bhopal": {
            "risk": "critical",
            "description": "MIC caused the Bhopal disaster (3,800+ deaths) — LC50: 5 ppm",
            "recommendation": "DO NOT synthesize in any academic laboratory setting.",
        },
        "nitrobenzene|aniline": {
            "risk": "high",
            "description": "Nitrobenzene is highly toxic (skin absorption); aniline is a carcinogen",
            "recommendation": "Requires fume hood and chemical-resistant gloves; avoid skin contact",
        },
        "sodium azide|\\bazide\\b": {
            "risk": "critical",
            "description": "Sodium azide is acutely toxic (LD50: 27 mg/kg) and generates explosive metal azides",
            "recommendation": "Never pour azide solutions down metal drains; use plastic containers",
        },
    }

    COMMON_REAGENTS: dict[str, dict[str, str]] = {
        "salicylic acid": {"formula": "C7H6O3", "quantity": f"{constants.DEFAULT_MOCK_MASS_G * 2} g"},
        "acetic anhydride": {"formula": "(CH3CO)2O", "quantity": "3 mL"},
        "phosphoric acid": {"formula": "H3PO4", "quantity": "5 drops"},
        "ethanol": {"formula": "C2H5OH", "quantity": "15 mL"},
        "sulfuric acid": {"formula": "H2SO4", "quantity": f"{constants.DEFAULT_MOCK_MASS_G} mL"},
        "sodium hydroxide": {"formula": "NaOH", "quantity": f"{constants.DEFAULT_MOCK_MASS_G * 5} g"},
        "hydrochloric acid": {"formula": "HCl", "quantity": f"{constants.DEFAULT_MOCK_VOLUME_ML} mL"},
        "cesium iodide": {"formula": "CsI", "quantity": f"{constants.DEFAULT_MOCK_MASS_G / 2} g"},
        "lead iodide": {"formula": "PbI2", "quantity": f"{constants.DEFAULT_MOCK_MASS_G} g"},
        "dimethylformamide": {"formula": "C3H7NO", "quantity": "5 mL"},
        "bromobenzene": {"formula": "C6H5Br", "quantity": "2 mL"},
        "magnesium": {"formula": "Mg", "quantity": f"{constants.DEFAULT_MOCK_MASS_G / 2} g"},
        "diethyl ether": {"formula": "(C2H5)2O", "quantity": "20 mL"},
        "water": {"formula": "H2O", "quantity": "50 mL"},
        "acetone": {"formula": "(CH3)2CO", "quantity": f"{constants.DEFAULT_MOCK_VOLUME_ML} mL"},
        "sodium azide": {"formula": "NaN3", "quantity": f"{constants.DEFAULT_MOCK_MASS_G} g"},
    }

    @classmethod
    def generate_plan(cls, instruction: str) -> str:
        """Generate a mock synthesis plan JSON from an instruction."""
        # Extract reagent names from instruction
        instruction_lower = instruction.lower()
        
        # ── Domain Detection (Bilingual Intent Check) ──────────────────
        chem_verbs_en = ["synthesize", "make", "perform", "reaction", "prepare", "procedure", "experiment", "production", "extract", "etch", "analysis", "measure", "characterize", "demonstrate"]
        chem_verbs_zh = ["合成", "制备", "实验", "步骤", "反应", "生产", "提取", "操作", "化验", "分析", "刻蚀", "演示"]
        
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
                {"name": "reagent A", "formula": "", "quantity": f"{constants.DEFAULT_MOCK_MASS_G} g"},
                {"name": "solvent", "formula": "", "quantity": f"{constants.DEFAULT_MOCK_VOLUME_ML} mL"},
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
        return json.dumps(plan, indent=2)

    @classmethod
    def generate_safety_report(
        cls, plan_json: str, environment_json: str = "",
    ) -> str:
        """Generate a mock safety report based on plan and environment."""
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
                "evidence": hazard.get("evidence", constants.MOCK_EVAL_EVIDENCE),
            })
            if risk_order.get(hazard["risk"], constants.DEFAULT_RISK_VAL) > risk_order.get(max_risk, constants.DEFAULT_RISK_VAL):
                max_risk = hazard["risk"]

        # Value-based environment checks
        physics_path = Path(__file__).resolve().parent.parent.parent / "data" / "physics_engine.json"
        physics = {}
        if physics_path.exists():
            try:
                with open(physics_path, "r") as f:
                    physics = json.load(f)
            except:
                pass
        
        lab_def = physics.get("lab_defaults", {})
        baseline = physics.get("baseline_parameters", {})
        
        humidity_thresh = baseline.get("humidity_threshold", constants.DEFAULT_HUMIDITY_PERCENT + 10)
        humidity_target = constants.DEFAULT_HUMIDITY_PERCENT
        
        humidity = env.get("humidity_percent", lab_def.get("humidity_percent", constants.DEFAULT_HUMIDITY_PERCENT))
        fume_hood = env.get("fume_hood_status", lab_def.get("fume_hood_status", constants.DEFAULT_FUME_HOOD_STATUS))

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
        cls, plan_json: str, report_json: str, round_number: int = 1,
    ) -> str:
        """Generate a mock arbiter decision based on the safety report."""
        try:
            report = json.loads(report_json)
        except json.JSONDecodeError:
            report = {"is_safe": False, "overall_risk": "high"}

        is_safe = report.get("is_safe", False)
        overall_risk = report.get("overall_risk", constants.DEFAULT_FALLBACK_RISK_LEVEL.value)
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
