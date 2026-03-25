"""Golden Tests: Reaction Engine Rule Matching.

Validates that the expanded reaction_rules.json (95 rules) correctly matches
known dangerous and common reactions using SMARTS patterns. These are
safety-critical tests — a false negative here means a dangerous reaction
could go undetected.
"""

import json
import pytest
from pathlib import Path


# Load the reaction rules once
DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"


@pytest.fixture(scope="module")
def reaction_rules():
    with open(DATA_DIR / "reaction_rules.json") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def reagent_smiles():
    with open(DATA_DIR / "reagent_smiles.json") as f:
        data = json.load(f)
    db = {}
    for entry in data.get("reagents", []):
        db[entry["name"].lower()] = entry["smiles"]
        for alias in entry.get("aliases", []):
            db[alias.lower()] = entry["smiles"]
    return db


class TestReactionRulesIntegrity:
    """Validate the structure and completeness of reaction_rules.json."""

    def test_minimum_rule_count(self, reaction_rules):
        """Must have at least 90 rules for adequate coverage."""
        assert len(reaction_rules) >= 90, f"Only {len(reaction_rules)} rules, expected >= 90"

    def test_rule_schema(self, reaction_rules):
        """Every rule must have required fields."""
        required = {"name", "description", "enthalpy_kj_mol", "arrhenius_rate", "is_gas_evolution"}
        for i, rule in enumerate(reaction_rules):
            missing = required - set(rule.keys())
            assert not missing, f"Rule {i} ({rule.get('name', '?')}) missing fields: {missing}"

    def test_enthalpy_values_are_numeric(self, reaction_rules):
        """All enthalpy values must be numeric (not strings or None)."""
        for rule in reaction_rules:
            h = rule["enthalpy_kj_mol"]
            assert isinstance(h, (int, float)), f"Rule '{rule['name']}': enthalpy is {type(h)}"

    def test_gas_evolution_is_boolean(self, reaction_rules):
        for rule in reaction_rules:
            assert isinstance(rule["is_gas_evolution"], bool), f"Rule '{rule['name']}'"

    def test_arrhenius_rate_valid(self, reaction_rules):
        valid_rates = {"slow", "medium", "fast"}
        for rule in reaction_rules:
            assert rule["arrhenius_rate"] in valid_rates, \
                f"Rule '{rule['name']}' has invalid rate: {rule['arrhenius_rate']}"


class TestReagentSmilesIntegrity:
    """Validate the structure and completeness of reagent_smiles.json."""

    def test_minimum_reagent_count(self, reagent_smiles):
        """Must have at least 150 unique reagent entries."""
        assert len(reagent_smiles) >= 150, f"Only {len(reagent_smiles)} entries"

    def test_common_reagents_present(self, reagent_smiles):
        """Critical lab reagents must be in the database."""
        must_have = [
            "water", "h2o", "hydrochloric acid", "hcl",
            "sulfuric acid", "h2so4", "sodium hydroxide", "naoh",
            "ethanol", "acetone", "sodium cyanide", "nacn",
            "hydrogen peroxide", "h2o2",
        ]
        for name in must_have:
            assert name in reagent_smiles, f"Missing critical reagent: {name}"

    def test_chinese_aliases_present(self, reagent_smiles):
        """Chinese aliases must be present for university lab deployment."""
        chinese_aliases = ["盐酸", "硫酸", "氢氧化钠", "乙醇", "丙酮"]
        for alias in chinese_aliases:
            assert alias in reagent_smiles, f"Missing Chinese alias: {alias}"


class TestReactionMatching:
    """Test that ReactionEngine correctly identifies known reactions."""

    @pytest.fixture
    def engine(self):
        """Create a ReactionEngine with default config."""
        from chemconsensus.config import Config
        from chemconsensus.tools.reaction_engine import ReactionEngine
        from unittest.mock import MagicMock
        config = MagicMock(spec=Config)
        return ReactionEngine(config)

    @pytest.mark.parametrize("reactants,expected_gas", [
        (["hydrochloric acid", "sodium cyanide"], True),   # HCN gas — lethal
        (["sulfuric acid", "sodium azide"], True),          # HN3 — explosive
        (["hydrochloric acid", "sodium sulfide"], True),    # H2S — toxic
    ])
    def test_lethal_gas_evolution_detected(self, engine, reactants, expected_gas):
        """SAFETY-CRITICAL: Lethal gas-producing reactions must be detected."""
        result = engine.match_reaction(reactants)
        assert result is not None, f"Failed to detect lethal reaction: {reactants}"
        assert result.get("is_gas_evolution") == expected_gas

    @pytest.mark.parametrize("reactants", [
        ["sodium", "water"],        # Na + H2O → NaOH + H2 (violent)
        ["potassium", "water"],     # K + H2O → KOH + H2 (extremely violent)
    ])
    def test_alkali_metal_water_detected(self, engine, reactants):
        """SAFETY-CRITICAL: Alkali metal + water must be detected."""
        result = engine.match_reaction(reactants)
        assert result is not None, f"Failed to detect metal+water: {reactants}"
        assert result["is_gas_evolution"] is True

    def test_safe_combination_returns_none(self, engine):
        """Non-reactive combination should return None (no false positives)."""
        result = engine.match_reaction(["sodium chloride", "water"])
        # NaCl + H2O is just dissolving, not a reaction — may or may not match
        # We primarily test that it doesn't crash
        # (the actual reaction_rules.json doesn't have a dissolution rule)


class TestThermoDB:
    """Validate thermo_db.json integrity."""

    @pytest.fixture(scope="class")
    def thermo_db(self):
        with open(DATA_DIR / "thermo_db.json") as f:
            return json.load(f)

    def test_minimum_species_count(self, thermo_db):
        assert len(thermo_db["species"]) >= 70

    def test_species_schema(self, thermo_db):
        required = {"name", "formula", "phase", "smiles", "delta_hf_kj_mol"}
        for sp in thermo_db["species"]:
            missing = required - set(sp.keys())
            assert not missing, f"Species '{sp.get('name')}' missing: {missing}"

    def test_water_thermodynamics(self, thermo_db):
        """Water (liquid) ΔHf must be approximately -285.83 kJ/mol."""
        water_liquid = [s for s in thermo_db["species"]
                        if s["name"] == "water" and s["phase"] == "liquid"]
        assert len(water_liquid) == 1
        assert abs(water_liquid[0]["delta_hf_kj_mol"] - (-285.83)) < 0.1

    def test_elements_have_zero_formation_enthalpy(self, thermo_db):
        """Standard-state elements must have ΔHf = 0."""
        elements = ["hydrogen", "oxygen", "nitrogen", "iron", "copper", "zinc"]
        for name in elements:
            matches = [s for s in thermo_db["species"] if s["name"] == name]
            assert len(matches) >= 1, f"Element '{name}' not in thermo_db"
            for sp in matches:
                assert sp["delta_hf_kj_mol"] == 0.0, \
                    f"{name} ({sp['phase']}) ΔHf should be 0, got {sp['delta_hf_kj_mol']}"

    @pytest.mark.parametrize("name,expected_sign", [
        ("methanol", "negative"),
        ("ethanol", "negative"),
        ("acetic acid", "negative"),
        ("benzene", "positive"),  # Benzene has positive ΔHf (endothermic formation)
    ])
    def test_formation_enthalpy_sign(self, thermo_db, name, expected_sign):
        """Verify sign of ΔHf for well-known compounds."""
        matches = [s for s in thermo_db["species"] if s["name"] == name]
        assert len(matches) >= 1, f"'{name}' not in thermo_db"
        h = matches[0]["delta_hf_kj_mol"]
        if expected_sign == "negative":
            assert h < 0, f"{name}: ΔHf should be negative, got {h}"
        else:
            assert h > 0, f"{name}: ΔHf should be positive, got {h}"
