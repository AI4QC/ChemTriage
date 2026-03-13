"""Sanity Linter Tool — pre-review fast fail for chemical synthesis plans.

Uses RDKit to perform pure symbolic/graph-based computations on LLM-generated
synthesis plans *before* they reach the Safety Committee. It checks for:
1. Atom Balancing
2. Valency Legality (via RDKit sanitization)
3. Subgraph Isomorphism (Hard-routing for hazardous motifs)
"""

import logging
from typing import Any, Tuple, Optional

try:
    from rdkit import Chem
    from rdkit.Chem import AllChem
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None
    AllChem = None
    logging.warning("RDKit is not installed. SanityLinter will operate in passthrough mode.")

logger = logging.getLogger(__name__)

class SanityLinter:
    """Pre-Review Fast Fail mechanism for chemical synthesis plans."""

    def __init__(self, config: Optional[Any] = None):
        self.hazardous_patterns = {}
        if RDKIT_AVAILABLE:
            rules = {}
            if config and hasattr(config, "physics_engine"):
                rules = config.physics_engine.get("linter_rules", {}).get("hazardous_smarts", {})
            for name, entry in rules.items():
                smarts = entry.get("smarts")
                routing_flag = entry.get("routing_flag", name)
                if not smarts:
                    continue
                pattern = Chem.MolFromSmarts(smarts)
                if pattern:
                    self.hazardous_patterns[name] = {"pattern": pattern, "routing_flag": routing_flag}
                else:
                    logger.warning(f"Failed to parse SMARTS for {name}: {smarts}")

    def validate_plan(self, plan: Any) -> Tuple[bool, Optional[str], list[str]]:
        """Validate an entire SynthesisPlan.

        Args:
            plan: The SynthesisPlan object to validate.

        Returns:
            Tuple containing:
            - is_valid (bool): True if the plan passes sanity checks.
            - error_reason (Optional[str]): Explanation if the plan is invalid.
            - hard_routing_flags (list[str]): List of detected critical hazard names.
        """
        if not RDKIT_AVAILABLE:
            logger.warning("SanityLinter bypassing checks: RDKit not available.")
            return True, None, []

        from chemconsensus.models.schemas import SynthesisPlan
        if not isinstance(plan, SynthesisPlan):
             # Ensure we are working with correct object
            return True, None, []

        routing_flags = set()

        for step in plan.steps:
            if not step.reaction_smiles:
                continue

            # Check validity and atom balance
            is_valid, reason = self._check_reaction_smiles(step.step_number, step.reaction_smiles)
            if not is_valid:
                return False, reason, []

            # Check for hazardous subgraphs
            step_flags = self._detect_hazardous_motifs(step.reaction_smiles)
            routing_flags.update(step_flags)

        return True, None, list(routing_flags)

    def _parse_reaction(self, reaction_smiles: str) -> Tuple[Optional[str], Optional[str]]:
        """Parse reaction SMILES into generic reactants (including agents) and products.
        Returns (reactants_smi, products_smi).
        """
        rxn = reaction_smiles.strip()
        if not rxn:
            return None, None
            
        if ">>" in rxn:
            parts = rxn.split(">>")
            if len(parts) == 2:
                return parts[0], parts[1]
        elif rxn.count(">") == 2:
            parts = rxn.split(">")
            reactants = parts[0] if parts[0] else ""
            agents = parts[1] if parts[1] else ""
            products = parts[2] if parts[2] else ""
            
            combined_reactants = reactants
            if agents:
                combined_reactants = f"{reactants}.{agents}" if reactants else agents
            return combined_reactants, products
            
        return None, None

    def _check_reaction_smiles(self, step_number: int, reaction_smiles: str) -> Tuple[bool, Optional[str]]:
        """Check a single reaction SMILES for validity and atom balance."""
        if not RDKIT_AVAILABLE:
            return True, None

        try:
            reactants_smi, products_smi = self._parse_reaction(reaction_smiles)
            if reactants_smi is None or products_smi is None:
                if reaction_smiles.strip() == "":
                    return True, None
                return False, f"Step {step_number} Parse Error: SMILES '{reaction_smiles}' must contain '>>' or '>...>'."
            
            # Helper to count atoms safely
            def _get_atom_counts(smiles_str: str) -> dict[int, int]:
                counts = {}
                molecules = smiles_str.split(".")
                for smi in molecules:
                    if not smi.strip():
                        continue
                    mol = Chem.MolFromSmiles(smi, sanitize=True)
                    if mol is None:
                        # RDKit failed to parse, likely a valence error
                        raise ValueError(f"Invalid SMILES or impossible valence found: '{smi}'")
                    for atom in mol.GetAtoms():
                        atomic_num = atom.GetAtomicNum()
                        counts[atomic_num] = counts.get(atomic_num, 0) + 1
                return counts

            reactant_atoms = _get_atom_counts(reactants_smi)
            product_atoms = _get_atom_counts(products_smi)
            
            # Simple atom balance check (ignoring Hydrogen for simplicity as SMILES often omits explicit H)
            # We only check heavy atoms.
            for atomic_num, p_count in product_atoms.items():
                if atomic_num == 1: # Skip Hydrogen
                    continue
                r_count = reactant_atoms.get(atomic_num, 0)
                if p_count > r_count:
                    # Output has more atoms than input!
                    atom_symbol = Chem.GetPeriodicTable().GetElementSymbol(atomic_num)
                    return False, f"Step {step_number} Chemical Imbalance: Products contain {p_count} '{atom_symbol}' atoms, but reactants only provide {r_count}."

        except Exception as e:
            return False, f"Step {step_number} Graph Evaluation Error: {e}"

        return True, None
        
    def _detect_hazardous_motifs(self, reaction_smiles: str) -> list[str]:
        """Detect highly hazardous structural motifs."""
        flags = []
        reactants_smi, products_smi = self._parse_reaction(reaction_smiles)
        
        all_smiles = []
        if reactants_smi is not None and products_smi is not None:
            all_smiles.extend(reactants_smi.split("."))
            all_smiles.extend(products_smi.split("."))
        else:
            all_smiles.extend(reaction_smiles.replace(">", ".").split("."))

        for smi in all_smiles:
            if not smi.strip():
                continue
            mol = Chem.MolFromSmiles(smi)
            if not mol:
                continue
                
            for name, data in self.hazardous_patterns.items():
                if mol.HasSubstructMatch(data["pattern"]):
                    flags.append(data["routing_flag"])
                    
        return flags
