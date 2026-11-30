"""The price check must fail on a stale table, or it is decoration."""
from __future__ import annotations
import sys
from pathlib import Path
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import preflight_profile_smoke as pre  # noqa: E402
from benchmark_profiles import LUNA, SOL  # noqa: E402


class _Config:
    base_url = "https://openrouter.ai/api/v1"
    api_key = "not-a-real-key"


def _listing(monkeypatch, pricing: dict[str, dict[str, str]]) -> None:
    class _Response:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"data": [{"id": k, "pricing": v} for k, v in pricing.items()]}

    monkeypatch.setattr(pre.httpx, "get", lambda *a, **k: _Response())


def test_matching_prices_pass(monkeypatch) -> None:
    """OpenRouter resells Sol at $2.50/$15.00; the vendor lists $5.00/$30.00."""
    _listing(monkeypatch, {SOL: {"prompt": "0.0000025", "completion": "0.000015"}})
    assert pre._check_prices(_Config(), {SOL}) is True


def test_the_vendor_card_is_not_what_the_reseller_endpoint_verifies(monkeypatch) -> None:
    """Checking OpenRouter's listing against OpenAI's list price must fail.

    The two cards genuinely disagree on Sol. Silently accepting either would
    defeat the point of having a check at all.
    """
    _listing(monkeypatch, {SOL: {"prompt": "0.0000025", "completion": "0.000015"}})
    assert pre._check_prices(_Config(), {SOL}, card="openai") is False


def test_a_stale_table_fails(monkeypatch) -> None:
    """A reseller that has stopped discounting: listing now matches list price."""
    _listing(monkeypatch, {SOL: {"prompt": "0.000005", "completion": "0.00003"}})
    assert pre._check_prices(_Config(), {SOL}) is False


def test_a_model_the_provider_does_not_offer_fails(monkeypatch) -> None:
    _listing(monkeypatch, {SOL: {"prompt": "0.0000025", "completion": "0.000015"}})
    assert pre._check_prices(_Config(), {SOL, LUNA}) is False


def test_an_unreachable_listing_is_not_treated_as_verified(monkeypatch) -> None:
    def _boom(*a, **k):
        raise RuntimeError("network down")
    monkeypatch.setattr(pre.httpx, "get", _boom)
    assert pre._check_prices(_Config(), {SOL}) is False
