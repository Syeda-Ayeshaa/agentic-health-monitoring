"""Durable, episode-scoped clinician agent."""

import asyncio
import hashlib
import json
import re
from uuid import UUID, uuid4

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.errors import GraphRecursionError
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.clients.container import Clients
from app.core.errors import AppError, ErrorCode
from app.models.assistant import AssistantAnswer, AssistantQuery
from app.services.agents.factory import create_project_agent
from app.services.agents.investigator import (
    CitedFinding,
    _extract_json,
    authorized_episode_evidence_ids,
    investigate_episode,
    validate_cited_findings,
)
from app.services.agents.prompts import ORCHESTRATOR_PROMPT, ORCHESTRATOR_PROMPT_VERSION
from app.services.agents.tools import build_investigate_episode_tool, build_investigator_tools
from app.services.episodes import get_episode


class Findings(BaseModel):
    findings: list[CitedFinding] = Field(max_length=8)


async def query_assistant(
    clients: Clients, neo4j_database: str, data: AssistantQuery
) -> AssistantAnswer:
    if clients.sessions is None or clients.checkpointer is None:
        raise AppError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Assistant memory is unavailable.", 503)
    session_id = data.session_id or uuid4()
    scope = json.dumps([data.clinician_ref, str(data.episode_id), str(session_id)])
    digest = hashlib.sha256(scope.encode()).digest()
    thread_id = f"assistant:{digest.hex()}"
    lock = int.from_bytes(digest[:8], "big", signed=True)
    tools = build_investigator_tools(
        clients.sessions, clients, neo4j_database, scoped_episode_id=data.episode_id
    )
    tools.append(
        build_investigate_episode_tool(
            clients.sessions, clients, neo4j_database, investigate_episode, data.episode_id
        )
    )
    agent = create_project_agent(
        clients,
        tools=tools,
        system_prompt=ORCHESTRATOR_PROMPT,
        checkpointer=clients.checkpointer,
    )
    answer = AssistantAnswer(
        episode_id=data.episode_id,
        session_id=session_id,
        status="abstained",
        answer="I could not verify an answer from this episode's records.",
        prompt_version=ORCHESTRATOR_PROMPT_VERSION,
    )
    async with clients.sessions.begin() as session:
        await get_episode(session, data.episode_id)
        if not await session.scalar(select(func.pg_try_advisory_xact_lock(lock))):
            raise AppError(ErrorCode.RESOURCE_CONFLICT, "This assistant session is busy.", 409)
        try:
            async with asyncio.timeout(90):
                result = await agent.ainvoke(
                    {
                        "messages": [
                            {
                                "role": "user",
                                "content": json.dumps(
                                    {
                                        "episode_id": str(data.episode_id),
                                        "question": data.question,
                                    }
                                ),
                            }
                        ]
                    },
                    {"configurable": {"thread_id": thread_id}, "recursion_limit": 12},
                )
        except (GraphRecursionError, TimeoutError):
            return answer
        last = result["messages"][-1]
        if not isinstance(last, AIMessage) or last.tool_calls:
            return answer
        try:
            findings = Findings.model_validate(_extract_json(last.text)).findings
        except ValueError:
            return answer
        authorized, _ = await authorized_episode_evidence_ids(
            session, clients.neo4j, neo4j_database, data.episode_id
        )
        # Require citations to appear in returned evidence as well as the episode's allowlist.
        tool_evidence = " ".join(m.text for m in result["messages"] if isinstance(m, ToolMessage))
        returned_ids = set(
            re.findall(
                r"(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
                tool_evidence,
            )
        )
        status, ids, _ = validate_cited_findings(findings, authorized & returned_ids)
        if status == "accepted":
            return answer.model_copy(
                update={
                    "status": "accepted",
                    "answer": "\n".join(finding.statement for finding in findings),
                    "citations": [UUID(i) for i in ids],
                }
            )
        return answer
