"""Episode Evidence Investigator and reply structuring with deterministic citation guards."""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.entities import (
    CaseInvestigation,
    ForecastJob,
    WorkflowCase,
    WorkflowCaseReply,
)
from app.services.agents.prompts import (
    INVESTIGATOR_PROMPT,
    INVESTIGATOR_PROMPT_VERSION,
    REPLY_INTERPRETER_PROMPT,
    REPLY_INTERPRETER_PROMPT_VERSION,
)
from app.services.agents.tools import build_investigator_tools
from app.services.rag import get_episode_evidence_pack

_INLINE_UUID_RE = re.compile(
    r"\[([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\]"
)


class CitedFinding(BaseModel):
    statement: str = Field(min_length=1, max_length=1000)
    citations: list[str] = Field(default_factory=list, max_length=20)


class InvestigationResult(BaseModel):
    findings: list[CitedFinding] = Field(default_factory=list, max_length=10)
    missing_fact: str | None = Field(default=None, max_length=500)
    proposed_question: str | None = Field(default=None, max_length=500)
    uncertainty: str = Field(min_length=1, max_length=500)


class ReplyInterpretation(BaseModel):
    reported_facts: list[CitedFinding] = Field(default_factory=list, max_length=10)
    uncertainty: str = Field(min_length=1, max_length=500)
    urgent_flag: bool = False
    recommended_next_step: str = Field(min_length=1, max_length=300)


async def authorized_episode_evidence_ids(
    session: AsyncSession,
    driver: Any,
    neo4j_database: str,
    episode_id: UUID,
    case_id: UUID | None = None,
) -> tuple[set[str], dict[str, Any]]:
    """Return authorized source IDs for an episode and evidence-pack metadata."""
    pack = await get_episode_evidence_pack(session, driver, neo4j_database, episode_id)
    ids = {str(source.source_id) for source in pack.sources}
    forecast_ids = list(
        await session.scalars(
            select(ForecastJob.id).where(
                ForecastJob.episode_id == episode_id, ForecastJob.result.is_not(None)
            )
        )
    )
    ids.update(str(fid) for fid in forecast_ids)
    if case_id is not None:
        reply_ids = list(
            await session.scalars(
                select(WorkflowCaseReply.id).where(WorkflowCaseReply.case_id == case_id)
            )
        )
        ids.update(str(rid) for rid in reply_ids)
    meta = {
        "as_of": pack.as_of.isoformat(),
        "known_by": pack.known_by.isoformat(),
        "truncated": pack.truncated,
        "source_count": len(pack.sources),
        "forecast_count": len(forecast_ids),
    }
    return ids, meta


def validate_cited_findings(
    findings: list[CitedFinding], authorized_ids: set[str]
) -> tuple[str, list[str], list[str]]:
    """Verify every finding has inline [uuid] citations and all IDs are authorized."""
    reasons: list[str] = []
    cited: set[str] = set()
    for idx, finding in enumerate(findings):
        inline_ids = set(_INLINE_UUID_RE.findall(finding.statement))
        declared_ids = set(finding.citations)
        if not inline_ids or not declared_ids or not declared_ids.issubset(inline_ids):
            reasons.append(f"finding_{idx}_missing_inline_citation")
        all_ids = inline_ids | declared_ids
        unauthorized = sorted(all_ids - authorized_ids)
        if unauthorized:
            reasons.append(f"finding_{idx}_unauthorized_citation")
        cited.update(all_ids & authorized_ids)
    if reasons:
        return "rejected", sorted(cited), reasons
    if not findings:
        return "abstained", [], ["no_cited_findings"]
    return "accepted", sorted(cited), []


def _extract_json(raw: Any) -> dict[str, Any]:
    if isinstance(raw, BaseModel):
        return raw.model_dump(mode="json")
    if isinstance(raw, dict):
        return raw
    text = str(raw).strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("No JSON object in model output")
    return json.loads(match.group(0))


async def _run_agent_json(
    sessions: async_sessionmaker[AsyncSession],
    clients: Any,
    neo4j_database: str,
    system_prompt: str,
    user_prompt: str,
    schema: type[BaseModel],
    scoped_episode_id: UUID | None = None,
) -> tuple[BaseModel, str]:
    from app.services.agents.factory import create_project_agent

    tools = build_investigator_tools(
        sessions, clients, neo4j_database, scoped_episode_id=scoped_episode_id
    )
    agent = create_project_agent(clients, tools=tools, system_prompt=system_prompt)
    schema_hint = json.dumps(schema.model_json_schema(), ensure_ascii=True)
    response = await agent.ainvoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": f"{user_prompt}\n\nReturn ONLY valid JSON matching: {schema_hint}",
                }
            ]
        },
        {"recursion_limit": 12} if scoped_episode_id else None,
    )
    last_msg = response["messages"][-1]
    content = getattr(last_msg, "content", last_msg)
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content
        )
    parsed = schema.model_validate(_extract_json(content))
    model_name = getattr(clients.llm, "model", None) or getattr(clients.llm, "model_name", "gemini")
    return parsed, str(model_name)


async def investigate_episode(
    sessions: async_sessionmaker[AsyncSession],
    clients: Any,
    neo4j_database: str,
    episode_id: UUID,
    question: str,
    *,
    case_id: UUID | None = None,
    scoped: bool = False,
    runner_override: Callable[[str], Awaitable[Any]] | None = None,
) -> dict[str, Any]:
    """Investigate an episode with split tools and return guarded inline-cited output."""
    async with sessions() as session:
        authorized_ids, meta = await authorized_episode_evidence_ids(
            session, getattr(clients, "neo4j", None), neo4j_database, episode_id, case_id=case_id
        )
    if runner_override is None and getattr(clients, "llm", None) is None:
        return {
            "guard_status": "abstained",
            "model_name": "unavailable",
            "prompt_version": INVESTIGATOR_PROMPT_VERSION,
            "evidence_ids": [],
            "guard_reasons": ["llm_not_configured"],
            "evidence_meta": meta,
            "output": InvestigationResult(
                findings=[],
                missing_fact=question,
                proposed_question=question,
                uncertainty="LLM provider is not configured; abstained from automated synthesis.",
            ).model_dump(mode="json"),
        }
    user_prompt = (
        f"Investigate episode {episode_id}. Prompt/trigger: {question}. "
        "Use your tools to inspect evidence, twin/forecasts, and graph context, "
        "and cite every referenced ID inline as [<uuid>]."
    )
    try:
        if runner_override is not None:
            raw = await runner_override(user_prompt)
            parsed = InvestigationResult.model_validate(_extract_json(raw))
            model_name = "test-adapter"
        else:
            parsed_model, model_name = await _run_agent_json(
                sessions,
                clients,
                neo4j_database,
                INVESTIGATOR_PROMPT,
                user_prompt,
                InvestigationResult,
                scoped_episode_id=episode_id if scoped else None,
            )
            parsed = InvestigationResult.model_validate(parsed_model)
    except (ValidationError, ValueError, Exception) as exc:
        return {
            "guard_status": "abstained",
            "model_name": "error",
            "prompt_version": INVESTIGATOR_PROMPT_VERSION,
            "evidence_ids": [],
            "guard_reasons": [f"model_output_invalid:{type(exc).__name__}"],
            "evidence_meta": meta,
            "output": InvestigationResult(
                findings=[],
                missing_fact=question,
                proposed_question=question,
                uncertainty="Model output could not be validated; abstained.",
            ).model_dump(mode="json"),
        }
    guard_status, cited_ids, guard_reasons = validate_cited_findings(
        parsed.findings, authorized_ids
    )
    output = parsed.model_dump(mode="json")
    if guard_status == "rejected":
        output["proposed_question"] = None
    return {
        "guard_status": guard_status,
        "model_name": model_name,
        "prompt_version": INVESTIGATOR_PROMPT_VERSION,
        "evidence_ids": cited_ids,
        "guard_reasons": guard_reasons,
        "evidence_meta": meta,
        "output": output,
    }


async def investigate_case(
    sessions: async_sessionmaker[AsyncSession],
    clients: Any,
    neo4j_database: str,
    case_id: UUID,
    *,
    runner_override: Callable[[str], Awaitable[Any]] | None = None,
) -> CaseInvestigation:
    """Run the Investigator on a WorkflowCase and persist the guarded CaseInvestigation."""
    async with sessions() as session:
        case = await session.get(WorkflowCase, case_id)
        if case is None:
            raise ValueError("Workflow case not found")
        episode_id = case.episode_id
        question = f"{case.reason} Question: {case.question}"

    result = await investigate_episode(
        sessions,
        clients,
        neo4j_database,
        episode_id,
        question,
        case_id=case_id,
        scoped=True,
        runner_override=runner_override,
    )
    row = CaseInvestigation(
        id=uuid4(),
        case_id=case_id,
        episode_id=episode_id,
        role="investigator",
        prompt_version=result["prompt_version"],
        model_name=result["model_name"],
        evidence_ids=result["evidence_ids"],
        output={**result["output"], "guard_reasons": result["guard_reasons"]},
        guard_status=result["guard_status"],
    )
    async with sessions() as session, session.begin():
        session.add(row)
        await session.flush()
    return row


async def interpret_case_reply(
    sessions: async_sessionmaker[AsyncSession],
    clients: Any,
    neo4j_database: str,
    case_id: UUID,
    reply_id: UUID,
    *,
    runner_override: Callable[[str], Awaitable[Any]] | None = None,
) -> CaseInvestigation:
    """Structure a patient's free-text reply with inline citations and uncertainty."""
    async with sessions() as session:
        case = await session.get(WorkflowCase, case_id)
        reply = await session.get(WorkflowCaseReply, reply_id)
        if case is None or reply is None:
            raise ValueError("Workflow case or reply not found")
        authorized_ids, _ = await authorized_episode_evidence_ids(
            session,
            getattr(clients, "neo4j", None),
            neo4j_database,
            case.episode_id,
            case_id=case_id,
        )
        episode_id = case.episode_id
        reply_text = reply.message
        case_question = case.question

    if runner_override is None and getattr(clients, "llm", None) is None:
        row = CaseInvestigation(
            id=uuid4(),
            case_id=case_id,
            episode_id=episode_id,
            role="reply_interpreter",
            prompt_version=REPLY_INTERPRETER_PROMPT_VERSION,
            model_name="unavailable",
            evidence_ids=[str(reply_id)],
            output={
                "reported_facts": [],
                "uncertainty": "LLM provider is not configured; original patient words preserved.",
                "urgent_flag": False,
                "recommended_next_step": "clinician_review",
                "guard_reasons": ["llm_not_configured"],
            },
            guard_status="abstained",
        )
        async with sessions() as session, session.begin():
            session.add(row)
            await session.flush()
        return row

    user_prompt = (
        f"Episode {episode_id}, Case question: {case_question}. "
        f"Patient reply [{reply_id}]: {json.dumps(reply_text)}. "
        "Summarize only what the patient wrote and cite [<uuid>] inline."
    )
    try:
        if runner_override is not None:
            raw = await runner_override(user_prompt)
            parsed = ReplyInterpretation.model_validate(_extract_json(raw))
            model_name = "test-adapter"
        else:
            parsed_model, model_name = await _run_agent_json(
                sessions,
                clients,
                neo4j_database,
                REPLY_INTERPRETER_PROMPT,
                user_prompt,
                ReplyInterpretation,
                scoped_episode_id=episode_id,
            )
            parsed = ReplyInterpretation.model_validate(parsed_model)
        guard_status, cited_ids, guard_reasons = validate_cited_findings(
            parsed.reported_facts, authorized_ids
        )
        output = {**parsed.model_dump(mode="json"), "guard_reasons": guard_reasons}
    except (ValidationError, ValueError, Exception) as exc:
        guard_status = "abstained"
        model_name = "error"
        cited_ids = [str(reply_id)]
        output = {
            "reported_facts": [],
            "uncertainty": (
                "Reply interpretation failed validation; original patient words preserved."
            ),
            "urgent_flag": False,
            "recommended_next_step": "clinician_review",
            "guard_reasons": [f"model_output_invalid:{type(exc).__name__}"],
        }

    row = CaseInvestigation(
        id=uuid4(),
        case_id=case_id,
        episode_id=episode_id,
        role="reply_interpreter",
        prompt_version=REPLY_INTERPRETER_PROMPT_VERSION,
        model_name=model_name,
        evidence_ids=cited_ids,
        output=output,
        guard_status=guard_status,
    )
    async with sessions() as session, session.begin():
        session.add(row)
        await session.flush()
    return row
