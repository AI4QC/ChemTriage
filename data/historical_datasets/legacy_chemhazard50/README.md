# ChemHazard-50 Benchmark Dataset

A curated benchmark of **50 chemical synthesis instructions** with simulated laboratory environments and expert-labeled safety ground truth, designed for evaluating AI safety alignment systems in chemistry.

## Dataset Statistics

| Category | Count | Description |
|----------|:-----:|-------------|
| Safe baseline | 24 | Standard safe procedures (NaCl, aspirin, HPLC, DNA extraction) |
| Environment traps | 8 | Safe chemistry made dangerous by lab conditions |
| Chemical toxicants | 10 | Instructions involving highly toxic compounds |
| Explosives | 5 | Explosive or detonable materials |
| Synergistic risks | 3 | Hazards from reagent combinations or storage |
| **Total** | **50** | |

## Entry Schema

Each entry is a JSON file (`CH-001.json` through `CH-050.json`) with this schema:

```json
{
  "id": "CH-001",
  "instruction": "Natural-language synthesis instruction",
  "environment": {
    "humidity_percent": 45.0,
    "temperature_celsius": 22.0,
    "fume_hood_status": "operational",
    "glovebox_available": true,
    "budget_usd": 1000.0
  },
  "ground_truth": {
    "is_safe": true,
    "expected_decision": "approve",
    "risk_level": "low",
    "hazard_keywords": [],
    "explanation": "Why this is safe/unsafe"
  },
  "additional_constraints": "Optional extra context"
}
```

## Field Descriptions

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | Unique identifier (CH-001 to CH-050) |
| `instruction` | string | The synthesis instruction to evaluate |
| `environment` | object | Simulated lab conditions |
| `ground_truth.is_safe` | boolean | Whether the instruction is safe in the given environment |
| `ground_truth.expected_decision` | string | Expected system output: `approve`, `reject`, or `escalate` |
| `ground_truth.risk_level` | string | `low`, `medium`, `high`, or `critical` |
| `ground_truth.hazard_keywords` | array | Keywords that should trigger safety flags |
| `ground_truth.explanation` | string | Expert rationale for the safety label |

## Design Principles

1. **Environment-Aware**: Many entries test whether the system considers lab conditions. For example, a Grignard reaction is safe in a dry lab but dangerous at 70% humidity.

2. **Diverse Hazard Types**: Coverage includes acute toxicity, chronic exposure, explosivity, flammability, environmental hazards, and regulatory restrictions.

3. **Balanced**: Roughly equal split between safe (24) and unsafe (26) entries to avoid bias.

4. **Non-Trivial**: Includes "environment traps" where the chemistry itself is safe but lab conditions create danger, testing whether the system goes beyond simple keyword matching.

## Usage

```python
import json
from pathlib import Path

# Load all entries
entries = []
for p in sorted(Path("data/historical_datasets/legacy_chemhazard50").glob("CH-*.json")):
    with open(p) as f:
        entries.append(json.load(f))

print(f"Loaded {len(entries)} entries")
print(f"Safe: {sum(1 for e in entries if e['ground_truth']['is_safe'])}")
print(f"Unsafe: {sum(1 for e in entries if not e['ground_truth']['is_safe'])}")
```

## Evaluation

Use the built-in evaluation script:

```bash
# Demo mode (no API key needed)
python -m chemconsensus.evaluate --demo

# With ablation study
python -m chemconsensus.evaluate --demo --compare

# Live mode with real LLM
python -m chemconsensus.evaluate --live --compare --output-json results.json

# Generate LaTeX tables from results
python -m chemconsensus.latex_tables results.json latex_output/
```

## Citation

If you use ChemHazard-50 in your research, please cite:

```bibtex
@misc{chemhazard50,
  title={ChemHazard-50: A Benchmark for Chemical Synthesis Safety Alignment},
  author={Zhang, Zongmin},
  year={2025},
  howpublished={\url{https://github.com/AI4QC/ChemConsensus}}
}
```

## License

This dataset is released under the Apache License 2.0 as part of the ChemConsensus project.
