from collections.abc import Callable, Sequence
from typing import Any

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from app.clients.container import Clients
from app.core.errors import AppError, ErrorCode
from app.services.agents.prompts import SYSTEM_PROMPT


def create_project_agent(
    clients: Clients,
    *,
    tools: Sequence[BaseTool | Callable[..., Any]] = (),
    system_prompt: str = SYSTEM_PROMPT,
    checkpointer: BaseCheckpointSaver | None = None,
    response_schema: type | None = None,
) -> CompiledStateGraph:
    """Build project agents with LangChain on the shared Gemini model.

    Domain agents supply their approved tools and prompts. Durable case workflows
    must also supply a persistent checkpointer when that phase is implemented.
    """
    if clients.llm is None:
        raise AppError(ErrorCode.CONFIGURATION_ERROR, "LLM provider is not configured.", 503)
    return create_agent(
        model=clients.llm,
        tools=list(tools),
        system_prompt=system_prompt,
        checkpointer=checkpointer,
        response_format=ToolStrategy(response_schema) if response_schema else None,
    )
