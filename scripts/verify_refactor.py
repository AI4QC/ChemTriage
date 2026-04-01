import asyncio
from chemconsensus.config import Config, LLMProvider
from chemconsensus.agents.llm_client import LLMClient
from chemconsensus.agents.adapters.openai import OpenAIAdapter

async def verify_llm_client():
    # 1. Test Config Loading for xAI
    print("--- Verifying Config ---")
    config = Config.from_env()
    print(f"Provider: {config.provider}")
    print(f"Base URL: {config.base_url}")
    print(f"Planner Model: {config.planner_model}")
    
    # 2. Test LLMClient Initialization
    print("\n--- Verifying LLMClient Initialization ---")
    client = LLMClient(config)
    print(f"Total adapters registered: {len(client.adapters)}")
    
    # 3. Verify Adapter Mapping
    adapter = client.adapters.get(config.provider)
    print(f"Adapter for {config.provider}: {type(adapter).__name__}")
    
    if config.provider == LLMProvider.XAI:
        if isinstance(adapter, OpenAIAdapter):
            print("SUCCESS: xAI correctly mapped to OpenAIAdapter.")
        else:
            print("FAILURE: xAI mapped to wrong adapter.")
    
    # 4. Mock test (Optional: would require actual API call or deep mocking)
    # Since we can't easily run real API calls here without hitting actual endpoints,
    # we just verify the internal registry structure.
    
    print("\n--- Verification Complete ---")

if __name__ == "__main__":
    asyncio.run(verify_llm_client())
