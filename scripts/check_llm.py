"""Run an explicit NVIDIA connection and LangChain tool-agent smoke test.

    python -m scripts.check_llm

Uses synthetic data only. Prints no credentials, provider error bodies, or reasoning.
"""

import asyncio
import json
from time import perf_counter

from langchain_core.tools import tool

from app.clients.container import managed_clients
from app.services.agents.factory import create_project_agent
from app.settings import get_settings


@tool
def connection_probe() -> str:
    """Return the harmless connection-test marker. No external side effects."""
    return "NVIDIA_TOOL_OK"


async def check_connection() -> bool:
    settings = get_settings()
    if not settings.openai_api_key.get_secret_value():
        print("OPENAI_API_KEY is empty; set it to your NVIDIA API key in .env.")
        return False
    # This check exercises only the LLM, regardless of database flags in .env.
    settings = settings.model_copy(update={"postgres_enabled": False, "neo4j_enabled": False})
    started = perf_counter()
    stage = "initialization"
    try:
        async with asyncio.timeout(settings.llm_timeout_seconds * 3):
            async with managed_clients(settings) as clients:
                stage = "model_request"
                response = await clients.llm.ainvoke(
                    "Connection test: respond with exactly NVIDIA_CONNECTION_OK."
                )
                if "NVIDIA_CONNECTION_OK" not in str(response.content):
                    print(json.dumps({"stage": stage, "status": "unexpected_response"}))
                    return False
                print(json.dumps({"stage": stage, "status": "passed", "model": settings.llm_model}))
                stage = "langchain_tool_agent"
                agent = create_project_agent(
                    clients,
                    tools=[connection_probe],
                    system_prompt=(
                        "You are a connection-test agent. Call connection_probe exactly once, "
                        "then return its result. Do not answer without calling the tool."
                    ),
                )
                result = await agent.ainvoke(
                    {"messages": [{"role": "user", "content": "Run the connection probe."}]},
                    config={"recursion_limit": 6},
                )
                messages = result["messages"]
                tool_results = [m for m in messages if m.type == "tool"]
                if len(tool_results) != 1 or tool_results[0].content != "NVIDIA_TOOL_OK":
                    print(json.dumps({"stage": stage, "status": "tool_not_executed_once"}))
                    return False
                if "NVIDIA_TOOL_OK" not in str(messages[-1].content):
                    print(json.dumps({"stage": stage, "status": "unexpected_final_response"}))
                    return False
                print(
                    json.dumps(
                        {
                            "stage": stage,
                            "status": "passed",
                            "tool_calls": 1,
                            "elapsed_seconds": round(perf_counter() - started, 2),
                        }
                    )
                )
        return True
    except Exception as exc:
        # Never print str(exc): provider errors can contain request or credential data.
        print(
            json.dumps({"stage": stage, "status": "failed", "exception_type": type(exc).__name__})
        )
        return False


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(check_connection()) else 1)
