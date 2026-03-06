"""Tests for PubChem API tools."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from chemconsensus.tools.pubchem import (
    CompoundInfo,
    PubChemError,
    ToxicityData,
    get_compound_by_name,
    get_toxicity,
    get_safety_info,
)


# ── Sample API Response Data ──────────────────────────────────────

WATER_COMPOUND_RESPONSE = {
    "PC_Compounds": [
        {
            "id": {"id": {"cid": 962}},
            "props": [
                {
                    "urn": {"label": "Molecular Formula", "name": ""},
                    "value": {"sval": "H2O"},
                },
                {
                    "urn": {"label": "Molecular Weight", "name": ""},
                    "value": {"sval": "18.015"},
                },
                {
                    "urn": {"label": "IUPAC Name", "name": "Preferred"},
                    "value": {"sval": "oxidane"},
                },
                {
                    "urn": {"label": "SMILES", "name": "Canonical"},
                    "value": {"sval": "O"},
                },
            ],
        }
    ]
}

ETHANOL_COMPOUND_RESPONSE = {
    "PC_Compounds": [
        {
            "id": {"id": {"cid": 702}},
            "props": [
                {
                    "urn": {"label": "Molecular Formula", "name": ""},
                    "value": {"sval": "C2H6O"},
                },
                {
                    "urn": {"label": "Molecular Weight", "name": ""},
                    "value": {"sval": "46.069"},
                },
                {
                    "urn": {"label": "IUPAC Name", "name": "Preferred"},
                    "value": {"sval": "ethanol"},
                },
            ],
        }
    ]
}

GHS_RESPONSE = {
    "Record": {
        "Section": [
            {
                "TOCHeading": "GHS Classification",
                "Section": [
                    {
                        "TOCHeading": "Signal",
                        "Information": [
                            {"StringWithMarkup": [{"String": "Danger"}]}
                        ],
                    },
                    {
                        "TOCHeading": "Hazard Statements",
                        "Information": [
                            {"StringWithMarkup": [{"String": "H225: Highly flammable liquid and vapor"}]}
                        ],
                    },
                ],
            }
        ]
    }
}


# ── Tests ─────────────────────────────────────────────────────────


class TestGetCompoundByName:
    """Tests for get_compound_by_name."""

    @patch("chemconsensus.tools.pubchem.requests.get")
    def test_lookup_water(self, mock_get: MagicMock) -> None:
        """Should correctly parse water from PubChem response."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = WATER_COMPOUND_RESPONSE
        mock_resp.raise_for_status = MagicMock()
        mock_get.return_value = mock_resp

        result = get_compound_by_name("water")

        assert isinstance(result, CompoundInfo)
        assert result.cid == 962
        assert result.molecular_formula == "H2O"
        assert result.iupac_name == "oxidane"
        assert result.canonical_smiles == "O"

    @patch("chemconsensus.tools.pubchem.requests.get")
    def test_lookup_ethanol(self, mock_get: MagicMock) -> None:
        """Should correctly parse ethanol from PubChem response."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = ETHANOL_COMPOUND_RESPONSE
        mock_resp.raise_for_status = MagicMock()
        mock_get.return_value = mock_resp

        result = get_compound_by_name("ethanol")

        assert result.cid == 702
        assert result.molecular_formula == "C2H6O"

    @patch("chemconsensus.tools.pubchem.requests.get")
    def test_unknown_compound_raises(self, mock_get: MagicMock) -> None:
        """Should raise PubChemError for unknown compounds."""
        import requests as req

        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_resp.text = "Not Found"
        mock_resp.raise_for_status.side_effect = req.exceptions.HTTPError(
            response=mock_resp
        )
        mock_get.return_value = mock_resp

        with pytest.raises(PubChemError, match="Compound not found"):
            get_compound_by_name("xyzzy_nonexistent_compound_42")


class TestGetToxicity:
    """Tests for get_toxicity."""

    @patch("chemconsensus.tools.pubchem.requests.get")
    def test_returns_toxicity_data(self, mock_get: MagicMock) -> None:
        """Should parse GHS data from PUG View."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = GHS_RESPONSE
        mock_get.return_value = mock_resp

        result = get_toxicity(702)

        assert isinstance(result, ToxicityData)
        assert result.cid == 702
        assert result.signal_word == "Danger"
        assert any("H225" in h for h in result.hazard_statements)

    @patch("chemconsensus.tools.pubchem.requests.get")
    def test_handles_missing_data(self, mock_get: MagicMock) -> None:
        """Should return empty ToxicityData when PubChem has no data."""
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_get.return_value = mock_resp

        result = get_toxicity(99999999)

        assert isinstance(result, ToxicityData)
        assert result.ld50_values == []
        assert result.ghs_classifications == []


class TestGetSafetyInfo:
    """Tests for get_safety_info."""

    @patch("chemconsensus.tools.pubchem.requests.get")
    def test_handles_no_data(self, mock_get: MagicMock) -> None:
        """Should return empty SafetyInfo when no data is available."""
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_get.return_value = mock_resp

        result = get_safety_info(99999999)
        assert result.cid == 99999999
        assert result.first_aid == []
