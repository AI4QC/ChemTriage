"""ChemTriage: Multi-Agent Adversarial Framework for Safety Alignment in Autonomous Chemical Synthesis."""

import os as _os

__version__ = "0.1.0"


def _adopt_legacy_env() -> None:
    """Accept CHEMCONSENSUS_* env vars under the project's former name.

    The rename to ChemTriage changed every CHEMCONSENSUS_* variable. Existing
    .env files and CI secrets would otherwise stop being read with no error,
    so a legacy name is honoured whenever its current equivalent is unset.
    """
    for key, value in list(_os.environ.items()):
        if not key.startswith("CHEMCONSENSUS_"):
            continue
        current = "CHEMTRIAGE_" + key[len("CHEMCONSENSUS_"):]
        _os.environ.setdefault(current, value)


_adopt_legacy_env()
