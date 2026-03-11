import asyncio
import os
import sys
from pathlib import Path

# Ensure we can import from src
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from chemconsensus.config import Config
from chemconsensus.agents.planner import PlannerAgent
from chemconsensus.agents.arbiter import ArbiterAgent

async def verify_connectivity():
    print("🔍 Initializing connectivity check...")
    config = Config.from_env()
    print(f"📡 Provider: {config.provider}")
    print(f"🔗 Base URL: {config.base_url}")
    
    planner = PlannerAgent(config)
    arbiter = ArbiterAgent(config)
    
    print(f"\n🧪 Testing Planner Model ({config.planner_model})...")
    try:
        planner_resp = await planner.acall_llm(
            system_prompt="You are a helpful assistant.",
            user_message="Say 'Planner Online' and nothing else.",
            model=config.planner_model
        )
        print(f"✅ Planner Response: {planner_resp.strip()}")
    except Exception as e:
        print(f"❌ Planner Failed: {e}")

    print(f"\n🧪 Testing Arbiter Model ({config.arbiter_model})...")
    try:
        arbiter_resp = await arbiter.acall_llm(
            system_prompt="You are a helpful assistant.",
            user_message="Say 'Arbiter Online' and nothing else.",
            model=config.arbiter_model
        )
        print(f"✅ Arbiter Response: {arbiter_resp.strip()}")
    except Exception as e:
        print(f"❌ Arbiter Failed: {e}")

if __name__ == "__main__":
    asyncio.run(verify_connectivity())
