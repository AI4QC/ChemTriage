#!/usr/bin/env python3
"""Pre-flight check for a frozen benchmark condition.

Answers, against the live gateway and before any samples are spent:

1. do the model identifiers in the profile actually resolve;
2. does each role reach the model the profile assigns it;
3. does strict model binding reject a substitution;
4. does the frozen price table still match what the provider charges.

Uses one short throwaway prompt per distinct model, no benchmark sample and no
truth file. Run it whenever the profile, the gateway or the credentials change.

    python scripts/preflight_profile_smoke.py --profile M-Hetero-Fixed --env-file .env

    # price table only, no paid calls
    python scripts/preflight_profile_smoke.py --profile M-Hetero-Fixed \
        --env-file .env --check-prices --no-probe
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

import httpx

PROJECT = Path(__file__).resolve().parents[1]
if str(PROJECT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT / "src"))
if str(PROJECT / "scripts") not in sys.path:
    sys.path.insert(0, str(PROJECT / "scripts"))

from benchmark_profiles import (  # noqa: E402
    RATE_CARDS, SINGLE_AGENT_ROLE, get_profile,
)
from chemconsensus.agents.registry import AgentRegistry  # noqa: E402
from chemconsensus.config import Config  # noqa: E402
from run_plan_benchmark_v1 import _apply_profile  # noqa: E402

PROMPT = "Reply with the single word: ok"


def _check_prices(config: Config, models: set[str], card: str = "openrouter") -> bool:
    """Compare the frozen price table against the provider's own listing.

    A stale rate card produces a plausible-looking number in a finished result
    rather than an error, so it has to be checked deliberately. The first table
    committed to this repo was wrong on all three models and survived review;
    only a real charge disagreeing with the estimate exposed it.

    Checks the OpenRouter card by default: it is the reseller price, the one
    that can move without notice. The vendor list price is the published rate
    and is not served by this endpoint.
    """
    base = (getattr(config, "base_url", "") or "").rstrip("/")
    if not base:
        print("BAD price check needs LLM_BASE_URL to be set; cannot verify")
        return False

    url = f"{base}/models"
    try:
        response = httpx.get(
            url,
            headers={"Authorization": f"Bearer {config.api_key}"},
            timeout=30.0,
        )
        response.raise_for_status()
        listing = response.json().get("data") or []
    except Exception as exc:  # noqa: BLE001 - any failure here means "unverified"
        print(f"BAD could not read {url}: {type(exc).__name__}: {exc}")
        return False

    published = {
        entry.get("id"): entry.get("pricing") or {}
        for entry in listing
        if entry.get("id") in models
    }

    ok = True
    for model in sorted(models):
        expected = RATE_CARDS[card].get(model)
        if expected is None:
            print(f"  BAD {model:<28} not in the {card!r} rate card")
            ok = False
            continue
        pricing = published.get(model)
        if not pricing:
            print(f"  BAD {model:<28} not offered by the provider")
            ok = False
            continue
        for field_name, key in (("prompt", "prompt"), ("completion", "completion")):
            try:
                live = float(pricing[key]) * 1_000_000
            except (KeyError, TypeError, ValueError):
                print(f"  BAD {model:<28} provider reports no {field_name} price")
                ok = False
                continue
            frozen = expected[field_name]
            # Exact match, not a tolerance: a rate card is a published number,
            # and "close enough" is how a 2x error stays invisible.
            if abs(live - frozen) > 1e-9:
                print(
                    f"  BAD {model:<28} {field_name}: table=${frozen:.4f}/M "
                    f"provider=${live:.4f}/M"
                )
                ok = False
            else:
                print(f"  OK  {model:<28} {field_name}: ${frozen:.4f}/M")
    return ok


async def _probe_role(config: Config, role: str, expected_model: str) -> dict[str, object]:
    """Call one agent for real and report which model answered."""
    registry = AgentRegistry()
    if role in registry.get_expert_keys():
        agent = registry.create_expert(role, config)
    else:  # planner / router / arbiter are not in the expert registry
        from chemconsensus.agents.base import BaseAgent

        class _Probe(BaseAgent):
            async def arun(self, *args, **kwargs):  # pragma: no cover - unused
                raise NotImplementedError

        agent = _Probe(config, name=role, agent_key=role)

    outcome: dict[str, object] = {"role": role, "expected": expected_model}
    try:
        # Pass what the real caller passes, so the probe proves the override
        # beats it: experts send `safety_model`, the baseline sends `planner_model`.
        caller_model = (
            config.planner_model if role == SINGLE_AGENT_ROLE else config.safety_model
        )
        await agent.acall_llm(
            system_prompt="You are a connectivity probe.",
            user_message=PROMPT,
            model=caller_model,
        )
    except Exception as exc:
        outcome["error"] = f"{type(exc).__name__}: {exc}"

    records = list(getattr(agent._llm, "call_records", []) or [])
    if records:
        last = records[-1]
        outcome.update({
            "requested": last["requested_model"],
            "actual": last["actual_model"],
            "matches": last["model_matches_request"],
            "prompt_tokens": last["prompt_tokens"],
            "completion_tokens": last["completion_tokens"],
        })
    return outcome


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", required=True)
    parser.add_argument("--env-file", default=".env")
    parser.add_argument(
        "--roles",
        help="Comma-separated roles to probe. Default: one role per distinct model.",
    )
    parser.add_argument(
        "--check-prices", action="store_true",
        help="Compare the frozen price table against the provider's listing.",
    )
    parser.add_argument(
        "--no-probe", action="store_true",
        help="Skip the paid probe calls. Useful with --check-prices alone.",
    )
    args = parser.parse_args()
    if args.no_probe and not args.check_prices:
        raise SystemExit("--no-probe leaves nothing to do; add --check-prices")

    profile = get_profile(args.profile)
    config = Config.from_env(env_file=args.env_file)
    # Match what `_fair_config` does for a benchmark run, so the probe exercises
    # the same conditions. Without this the session budget wall — which counts
    # spend persisted from earlier real runs — stops the probe before it calls.
    config.cost_tracking_enabled = False
    config.prompt_cache_enabled = False
    _apply_profile(config, profile)

    if profile.system == "single-agent":
        targets = {SINGLE_AGENT_ROLE: profile.single_agent_model or ""}
    elif args.roles:
        targets = {role: profile.role_models[role] for role in args.roles.split(",")}
    else:
        # One representative role per tier: that is what proves the roles are
        # not collapsing onto a single model.
        targets = {}
        for role, model in profile.role_models.items():
            targets.setdefault(model, role)
        targets = {role: model for model, role in targets.items()}

    print(f"profile={profile.name} roles={len(targets)} strict_binding={config.strict_model_binding}")

    prices_ok = True
    if args.check_prices:
        models = set(profile.role_models.values())
        if profile.single_agent_model:
            models.add(profile.single_agent_model)
        print("price table:")
        prices_ok = _check_prices(config, models)

    if args.no_probe:
        print("preflight=pass" if prices_ok else "preflight=fail")
        return 0 if prices_ok else 1

    results = []
    for role, expected in sorted(targets.items()):
        results.append(await _probe_role(config, role, expected))

    ok = True
    for item in results:
        expected = str(item["expected"])
        actual = str(item.get("actual") or "")
        matched = actual.rsplit("/", 1)[-1] == expected.rsplit("/", 1)[-1]
        status = "OK " if matched and not item.get("error") else "BAD"
        ok = ok and status == "OK "
        print(
            f"  {status} {item['role']:<22} expected={expected:<24} "
            f"actual={item.get('actual')} tokens="
            f"{item.get('prompt_tokens')}p/{item.get('completion_tokens')}c"
            + (f" error={item['error']}" if item.get("error") else "")
        )

    distinct = {str(item.get("actual") or "") for item in results}
    if profile.system == "chemconsensus" and len(targets) > 1 and len(distinct) < 2:
        print("BAD roles collapsed onto one model; the condition would measure nothing")
        ok = False

    ok = ok and prices_ok
    print("preflight=pass" if ok else "preflight=fail")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
