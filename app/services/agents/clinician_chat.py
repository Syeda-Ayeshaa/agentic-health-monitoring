"""Authenticated clinician chat and shared data retrieval tools."""

import asyncio
import json
import logging
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from google.genai.errors import APIError
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import tool
from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError
from langgraph.errors import GraphRecursionError
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlglot.errors import SqlglotError

from app.core.errors import AppError, ErrorCode
from app.models.assistant import ChatBlock, ClinicianQuestion, ClinicianReply
from app.models.entities import ClinicianChat, ForecastJob
from app.services.agents.factory import create_project_agent
from app.services.agents.investigator import _extract_json
from app.services.agents.prompts import CLINICIAN_DATA, CLINICIAN_MAIN, CLINICIAN_REVIEW
from app.services.agents.record_queries import (
    RecordScope,
    describe_clinical_schema,
    execute_clinical_select,
    set_clinical_scope,
)
from app.services.agents.tools import (
    tool_get_episode_graph_context,
    tool_get_episode_twin_and_forecasts,
)
from app.services.clinician_access import require_episode, visible_patients
from app.services.forecast_outcomes import forecast_outcome

PROMPT_VERSION = "clinician-chat-v1"
logger = logging.getLogger(__name__)
MODEL_FAILURES = (TimeoutError, GraphRecursionError, APIError, ChatGoogleGenerativeAIError)
GRAPH_VIEWS = {
    "Patient": "patients",
    "ObservationRef": "observations",
    "PatientReport": "patient_reports",
    "PlanVersion": "care_plan_versions",
    "PrescriptionDocument": "prescription_documents",
    "WorkflowCase": "workflow_cases",
    "ReminderRef": "reminders",
    "CaseReplyRef": "workflow_case_replies",
    "CaseDecision": "workflow_case_decisions",
}


class Finding(BaseModel):
    statement: str = Field(min_length=1, max_length=1800)
    evidence_ids: list[UUID] = Field(min_length=1, max_length=8)


class Draft(BaseModel):
    findings: list[Finding] = Field(default_factory=list, max_length=12)
    clarification: str | None = Field(default=None, max_length=500)
    missing: str | None = Field(default=None, max_length=500)


def json_text(data):
    return json.dumps(data, default=str, ensure_ascii=False)


async def ask_model(clients, prompt, tools, messages, *, steps=12, seconds=70, structured=False):
    agent = create_project_agent(
        clients, system_prompt=prompt, tools=tools, response_schema=Draft if structured else None
    )
    async with asyncio.timeout(seconds):
        output = await agent.ainvoke({"messages": messages}, {"recursion_limit": steps})
    if isinstance(output.get("structured_response"), Draft):
        return output["structured_response"].model_dump_json()
    last = output["messages"][-1]
    return last.text if isinstance(last, AIMessage) and not last.tool_calls else ""


def valid_findings(draft, evidence):
    sources = {key: key for key in evidence}
    for key, block in evidence.items():
        source_ids = [block.episode_id] if block.episode_id else []
        if block.kind == "records":
            columns = block.data.get("columns", [])
            indices = [i for i, name in enumerate(columns) if name == "id" or name.endswith("_id")]
            source_ids.extend(row[i] for row in block.data.get("rows", []) for i in indices)
        else:
            for section in ("evidence", "history", "connections", "forecast_assessments"):
                source_ids.extend(
                    row.get("id") for row in block.data.get(section, []) if isinstance(row, dict)
                )
        for source_id in source_ids:
            try:
                sources.setdefault(UUID(str(source_id)), key)
            except ValueError:
                continue
    return [
        item.model_copy(
            update={"evidence_ids": list(dict.fromkeys(sources[ref] for ref in item.evidence_ids))}
        )
        for item in draft.findings
        if set(item.evidence_ids) <= sources.keys()
    ]


def scoped_tools(clients, database, scope, evidence, budget, used):
    sessions = clients.sessions

    def remember(kind, data, episode_id=None):
        block = ChatBlock(id=uuid4(), kind=kind, episode_id=episode_id, data=data)
        evidence[block.id] = block
        used.add(block.id)
        return block.model_dump(mode="json")

    @tool
    async def ask_records(question: str) -> str:
        """Delegate data retrieval, including SQL joins, counts, text matches and dates."""
        if len(question) > 4000 or budget["requests"] <= 0:
            return '{"status":"budget_or_input_limit"}'
        budget["requests"] -= 1
        schema = await describe_clinical_schema(sessions, scope)
        results = []

        @tool
        async def describe_schema(table: str) -> str:
            """Show column types and meanings for a table listed in the live schema."""
            return json_text(schema.get(table, {"status": "unknown_view"}))

        @tool
        async def run_sql(query: str) -> str:
            """Run one PostgreSQL SELECT over the documented views; return rows and evidence ID."""
            if budget["sql"] <= 0:
                return '{"status":"query_budget_exhausted"}'
            budget["sql"] -= 1
            try:
                data = await execute_clinical_select(sessions, scope, schema, query)
            except (ValueError, SqlglotError):
                return (
                    '{"status":"invalid_query","hint":"Use documented views and read expressions"}'
                )
            except SQLAlchemyError as exc:
                return json_text(
                    {"status": "query_failed", "sqlstate": getattr(exc.orig, "sqlstate", None)}
                )
            block = remember("records", data, scope.episode_id)
            results.append(block)
            return json_text(block)

        @tool
        async def query_graph(episode_id: UUID) -> str:
            """Inspect validated direct Neo4j relationships for an episode found in SQL."""
            before = set(evidence)
            result = await read_episode_graph.ainvoke({"episode_id": episode_id})
            payload = json.loads(result)
            if "id" in payload and UUID(payload["id"]) in evidence.keys() - before:
                results.append(payload)
            return result

        clock = datetime.now(ZoneInfo(scope.timezone)).isoformat()
        try:
            note = await ask_model(
                clients,
                CLINICIAN_DATA,
                [describe_schema, run_sql, query_graph],
                [
                    HumanMessage(
                        content=json_text(
                            {
                                "question": question,
                                "clinician_local_now": clock,
                                "views": schema,
                            }
                        )
                    )
                ],
                steps=8,
                seconds=65,
            )
        except MODEL_FAILURES as exc:
            logger.warning(
                "Clinical data model did not finish", extra={"outcome": type(exc).__name__}
            )
            note = "The data lookup did not finish."
        return json_text(
            {
                "status": "available" if results else "no_verified_results",
                "results": results[-3:],
                "note": note[:1500],
            }
        )

    @tool
    async def read_episode_twin(episode_id: UUID) -> str:
        """Read observed evidence, current model forecasts, trends and graph status."""
        try:
            async with sessions() as session:
                await require_episode(session, scope, episode_id)
        except AppError:
            return '{"status":"episode_unavailable"}'
        result = json.loads(
            await tool_get_episode_twin_and_forecasts(sessions, clients, database, str(episode_id))
        )
        result["evidence"] = result.get("evidence", [])[:25]
        return json_text(remember("twin", result, episode_id))

    @tool
    async def read_forecast_history(episode_id: UUID, signal: str, limit: int = 5) -> str:
        """Read stored forecast versions, cutoffs, targets, and observed outcomes for a signal."""
        try:
            async with sessions() as session:
                await require_episode(session, scope, episode_id)
                jobs = list(
                    await session.scalars(
                        select(ForecastJob)
                        .where(
                            ForecastJob.episode_id == episode_id,
                            ForecastJob.signal == signal,
                            ForecastJob.result.is_not(None),
                        )
                        .order_by(ForecastJob.created_at.desc())
                        .limit(max(1, min(limit, 10)))
                    )
                )
                history = [
                    {"id": job.id, **job.result, "outcome": await forecast_outcome(session, job)}
                    for job in jobs
                ]
        except AppError:
            return '{"status":"episode_unavailable"}'
        return json_text(
            remember("forecast_history", {"signal": signal, "history": history}, episode_id)
        )

    @tool
    async def read_episode_graph(episode_id: UUID) -> str:
        """Read direct structural links attached to an authorized episode in Neo4j."""
        try:
            async with sessions() as session:
                await require_episode(session, scope, episode_id)
            result = json.loads(
                await tool_get_episode_graph_context(clients, database, str(episode_id))
            )
        except AppError:
            return '{"status":"episode_unavailable"}'
        except (DriverError, Neo4jError):
            return '{"status":"graph_unavailable"}'
        # The graph is a projection. Recheck each returned node in its authoritative SQL view.
        narrowed = replace(scope, episode_id=episode_id)
        verified = []
        async with sessions.begin() as session:
            await set_clinical_scope(session, narrowed)
            for edge in result.get("connections", []):
                view = next(
                    (GRAPH_VIEWS[label] for label in edge["labels"] if label in GRAPH_VIEWS), None
                )
                if view is None:
                    continue
                try:
                    identifier = UUID(edge["id"])
                except (ValueError, TypeError):
                    continue
                match = await session.scalar(
                    text(f"SELECT id FROM clinical_read.{view} WHERE id=:id"), {"id": identifier}
                )
                if match is not None:
                    verified.append(
                        {"id": identifier, "relationship": edge["relationship"], "source": view}
                    )
        result["connections"] = verified
        return json_text(remember("graph", result, episode_id))

    return [ask_records, read_episode_twin, read_forecast_history, read_episode_graph]


def chat_history(chat, scope):
    history = []
    for turn in chat.messages[-6:]:
        if scope.episode_id and turn.get("episode_id") != str(scope.episode_id):
            continue
        history.extend(
            [
                HumanMessage(content=turn["question"]),
                AIMessage(
                    content=json_text(
                        {
                            "answer": turn["reply"]["answer"],
                            "records": [
                                {
                                    "kind": b["kind"],
                                    "episode_id": b["episode_id"],
                                    "data": b["data"] if b["kind"] == "records" else {},
                                }
                                for b in turn["reply"]["blocks"]
                            ],
                        }
                    )[:12000]
                ),
            ]
        )
    return history


async def get_chat(session, scope, session_id, patients=None):
    chat = await session.get(ClinicianChat, session_id)
    if patients is None:
        patients = await visible_patients(session, scope)
    if chat is None or chat.clinician_id != scope.clinician_id or set(chat.patient_ids) - patients:
        raise AppError(ErrorCode.NOT_FOUND, "Chat not available.", 404)
    return chat


async def run_clinician_chat(
    clients, database: str, actor: RecordScope, request: ClinicianQuestion
):
    async with clients.sessions() as session:
        visible = await visible_patients(session, actor)
    scope = replace(actor, episode_id=request.episode_id, patient_ids=frozenset(visible))
    session_id = request.session_id or uuid4()
    evidence = {}
    budget = {"requests": 4, "sql": 10, "reviews": 2}
    tools = scoped_tools(clients, database, scope, evidence, budget, set())
    reviewed = []

    @tool
    async def investigate(episode_id: UUID, question: str) -> str:
        """Delegate a focused episode question requiring chronology or multiple sources."""
        if len(question) > 4000 or budget["reviews"] <= 0:
            return '{"status":"investigation_budget_or_input_limit"}'
        budget["reviews"] -= 1
        try:
            async with clients.sessions() as session:
                await require_episode(session, scope, episode_id)
        except AppError:
            return '{"status":"episode_unavailable"}'
        narrow = replace(scope, episode_id=episode_id)
        used = set()
        try:
            result = await ask_model(
                clients,
                CLINICIAN_REVIEW + json_text(Draft.model_json_schema()),
                scoped_tools(clients, database, narrow, evidence, budget, used),
                [HumanMessage(content=json_text({"episode_id": episode_id, "question": question}))],
                steps=12,
                seconds=90,
                structured=True,
            )
            draft = Draft.model_validate(_extract_json(result))
        except (ValueError, *MODEL_FAILURES) as exc:
            logger.warning(
                "Clinical investigation did not finish", extra={"outcome": type(exc).__name__}
            )
            return '{"status":"investigation_unavailable"}'
        draft.findings = valid_findings(draft, {key: evidence[key] for key in used})
        logger.info(
            "Clinical investigation finalized",
            extra={"outcome": "cited" if draft.findings else "no_verified_findings"},
        )
        reviewed.extend(draft.findings)
        return draft.model_dump_json()

    async with clients.sessions.begin() as session:
        if request.episode_id:
            await require_episode(session, scope, request.episode_id)
        key = int.from_bytes(session_id.bytes[:8], "big", signed=True)
        lock = text("SELECT pg_try_advisory_xact_lock(:key)").bindparams(key=key)
        if not await session.scalar(lock):
            raise AppError(ErrorCode.RESOURCE_CONFLICT, "This chat is busy.", 409)
        if request.session_id:
            chat = await get_chat(session, actor, session_id, visible)
        else:
            chat = ClinicianChat(
                id=session_id,
                clinician_id=actor.clinician_id,
                title=request.question[:120],
                messages=[],
                patient_ids=[],
            )
            session.add(chat)

        messages = chat_history(chat, scope)
        messages.append(
            HumanMessage(
                content=json_text(
                    {
                        "question": request.question,
                        "selected_episode": request.episode_id,
                        "clinician_local_now": datetime.now(ZoneInfo(actor.timezone)).isoformat(),
                    }
                )
            )
        )
        draft = Draft()
        try:
            response = await ask_model(
                clients,
                CLINICIAN_MAIN + json_text(Draft.model_json_schema()),
                [*tools, investigate],
                messages,
                steps=16,
                seconds=155,
                structured=True,
            )
            draft = Draft.model_validate(_extract_json(response))
        except (ValueError, *MODEL_FAILURES) as exc:
            logger.warning("Clinical chat did not finish", extra={"outcome": type(exc).__name__})
            draft.missing = "The assistant could not finish the requested analysis."
        findings = valid_findings(draft, evidence) or reviewed[:12]
        cited = list(dict.fromkeys(ref for item in findings for ref in item.evidence_ids))
        status = (
            "answered"
            if findings
            else "needs_clarification"
            if draft.clarification
            else ("partial" if evidence else "unavailable")
        )
        answer = "\n".join(
            f"{item.statement} {' '.join(f'[{ref}]' for ref in item.evidence_ids)}"
            for item in findings
        )
        notes = " ".join(part for part in (draft.clarification, draft.missing) if part)
        answer = "\n".join(filter(None, (answer, notes))) or (
            "I could not verify an answer from the available records."
        )
        if findings and notes:
            status = "partial"
        if status == "partial" and not cited and evidence:
            cited = list(evidence)[-3:]
            answer = "I retrieved these records. I could not complete a verified summary."
        reply = ClinicianReply(
            session_id=session_id,
            status=status,
            answer=answer,
            citations=cited,
            blocks=[evidence[ref] for ref in (cited or list(evidence)[-3:])],
            prompt_version=PROMPT_VERSION,
        )
        # Revoked grants invalidate the turn and its transcript.
        if visible - await visible_patients(session, actor):
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT, "Patient access changed during the turn.", 409
            )
        chat.messages = [
            *chat.messages,
            {
                "question": request.question,
                "episode_id": str(scope.episode_id) if scope.episode_id else None,
                "reply": reply.model_dump(mode="json"),
            },
        ]
        chat.patient_ids = sorted(visible | set(chat.patient_ids))
        chat.updated_at = datetime.now(UTC)
        return reply
