"""Split read-only tools for the Episode Evidence Investigator and Main Orchestrator."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.entities import ForecastJob
from app.models.rag import ObservationSearchFilter
from app.services.graph_projection import get_twin
from app.services.rag import (
    answer_episode_question,
    get_episode_evidence_pack,
    get_episode_pre_visit_brief,
    search_patients_episodes,
)


def _parse_dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


async def tool_search_cohort_rag(
    sessions: async_sessionmaker[AsyncSession],
    clients: Any,
    neo4j_database: str,
    query: str,
    observation_type: str | None = None,
    limit: int = 5,
) -> str:
    """Search across patients and episodes using Neo4j vector/full-text + SQL filters."""
    if clients.neo4j is None or clients.embeddings is None:
        return json.dumps({"status": "unavailable", "reason": "neo4j_or_embeddings_disabled"})
    obs_filter = (
        ObservationSearchFilter(observation_type=observation_type) if observation_type else None
    )
    async with sessions() as session:
        result = await search_patients_episodes(
            session,
            clients.neo4j,
            neo4j_database,
            clients.embeddings,
            query=query,
            limit=max(1, min(limit, 20)),
            observation_filter=obs_filter,
        )
    return result.model_dump_json()


async def tool_get_episode_evidence(
    sessions: async_sessionmaker[AsyncSession],
    clients: Any,
    neo4j_database: str,
    episode_id: str,
    as_of: str | None = None,
    known_by: str | None = None,
) -> str:
    """Read time-filtered SQL evidence (plans, observations, reports) for one episode."""
    async with sessions() as session:
        pack = await get_episode_evidence_pack(
            session,
            clients.neo4j,
            neo4j_database,
            UUID(episode_id),
            as_of=_parse_dt(as_of),
            known_by=_parse_dt(known_by),
        )
    return pack.model_dump_json()


async def tool_ask_episode_evidence(
    sessions: async_sessionmaker[AsyncSession],
    clients: Any,
    neo4j_database: str,
    episode_id: str,
    question: str,
) -> str:
    """Run cited lexical/synonym Q&A over one episode's eligible SQL records."""
    async with sessions() as session:
        answer = await answer_episode_question(
            session,
            clients.neo4j,
            neo4j_database,
            UUID(episode_id),
            question,
        )
    return answer.model_dump_json()


async def tool_get_episode_graph_context(
    clients: Any,
    neo4j_database: str,
    episode_id: str,
) -> str:
    """Read episode structural relationships from Neo4j (plans, cases, replies, decisions)."""
    if clients.neo4j is None:
        return json.dumps({"status": "disabled", "episode_id": episode_id, "nodes": []})
    cypher = """
    MATCH (e:Episode {id: $episode_id})
    OPTIONAL MATCH (e)-[r]-(n)
    RETURN labels(n) AS labels, type(r) AS rel, n.id AS id, n.status AS status, n.title AS title
    LIMIT 100
    """
    async with clients.neo4j.session(database=neo4j_database) as neo_session:
        result = await neo_session.run(cypher, episode_id=episode_id)
        records = [
            {
                "labels": record["labels"],
                "relationship": record["rel"],
                "id": record["id"],
                "status": record["status"],
                "title": record["title"],
            }
            async for record in result
            if record["id"] is not None
        ]
    return json.dumps({"status": "ok", "episode_id": episode_id, "connections": records})


async def tool_get_episode_twin_and_forecasts(
    sessions: async_sessionmaker[AsyncSession],
    clients: Any,
    neo4j_database: str,
    episode_id: str,
) -> str:
    """Read the episode digital twin, personal monitoring bands, and ML forecast jobs."""
    ep_uuid = UUID(episode_id)
    async with sessions() as session:
        twin = await get_twin(session, clients.neo4j, neo4j_database, ep_uuid)
        jobs = list(
            await session.scalars(
                select(ForecastJob)
                .where(ForecastJob.episode_id == ep_uuid, ForecastJob.result.is_not(None))
                .distinct(ForecastJob.signal)
                .order_by(ForecastJob.signal, ForecastJob.created_at.desc(), ForecastJob.id.desc())
            )
        )
    twin["forecast_assessments"] = [
        {"id": str(job.id), "signal": job.signal, **job.result} for job in jobs
    ]
    return json.dumps(twin, default=str)


async def tool_get_episode_brief(
    sessions: async_sessionmaker[AsyncSession],
    clients: Any,
    neo4j_database: str,
    episode_id: str,
) -> str:
    """Read the structured pre-visit brief for one episode."""
    async with sessions() as session:
        brief = await get_episode_pre_visit_brief(
            session,
            clients.neo4j,
            neo4j_database,
            UUID(episode_id),
        )
    return brief.model_dump_json()


def build_investigator_tools(
    sessions: async_sessionmaker[AsyncSession],
    clients: Any,
    neo4j_database: str,
    *,
    scoped_episode_id: UUID | None = None,
) -> list[Any]:
    """Return the six split read-only LangChain tools for the Investigator."""
    from langchain_core.tools import tool

    @tool
    async def search_cohort_rag(
        query: str, observation_type: str | None = None, limit: int = 5
    ) -> str:
        """Search across patients and episodes using vector/full-text RAG and SQL filters."""
        return await tool_search_cohort_rag(
            sessions, clients, neo4j_database, query, observation_type, limit
        )

    @tool
    async def get_episode_evidence(
        episode_id: str, as_of: str | None = None, known_by: str | None = None
    ) -> str:
        """Fetch time-filtered SQL evidence (plans, observations, reports) for an episode."""
        if scoped_episode_id is not None and episode_id != str(scoped_episode_id):
            return '{"status":"unavailable","reason":"episode_out_of_scope"}'
        return await tool_get_episode_evidence(
            sessions, clients, neo4j_database, episode_id, as_of, known_by
        )

    @tool
    async def ask_episode_evidence(episode_id: str, question: str) -> str:
        """Ask a targeted question over one episode's eligible SQL evidence with citations."""
        if scoped_episode_id is not None and episode_id != str(scoped_episode_id):
            return '{"status":"unavailable","reason":"episode_out_of_scope"}'
        return await tool_ask_episode_evidence(
            sessions, clients, neo4j_database, episode_id, question
        )

    @tool
    async def get_episode_graph_context(episode_id: str) -> str:
        """Inspect Neo4j graph relationships (plans, cases, replies, decisions) for an episode."""
        if scoped_episode_id is not None and episode_id != str(scoped_episode_id):
            return '{"status":"unavailable","reason":"episode_out_of_scope"}'
        return await tool_get_episode_graph_context(clients, neo4j_database, episode_id)

    @tool
    async def get_episode_twin_and_forecasts(episode_id: str) -> str:
        """Read the episode digital twin, personal monitoring bands, and ML forecast results."""
        if scoped_episode_id is not None and episode_id != str(scoped_episode_id):
            return '{"status":"unavailable","reason":"episode_out_of_scope"}'
        return await tool_get_episode_twin_and_forecasts(
            sessions, clients, neo4j_database, episode_id
        )

    @tool
    async def get_episode_brief(episode_id: str) -> str:
        """Read the structured pre-visit brief for an episode."""
        if scoped_episode_id is not None and episode_id != str(scoped_episode_id):
            return '{"status":"unavailable","reason":"episode_out_of_scope"}'
        return await tool_get_episode_brief(sessions, clients, neo4j_database, episode_id)

    return ([search_cohort_rag] if scoped_episode_id is None else []) + [
        get_episode_evidence,
        ask_episode_evidence,
        get_episode_graph_context,
        get_episode_twin_and_forecasts,
        get_episode_brief,
    ]


def build_investigate_episode_tool(
    sessions: async_sessionmaker[AsyncSession],
    clients: Any,
    neo4j_database: str,
    investigate_fn: Any,
    episode_id: UUID,
) -> Any:
    """Wrap the Episode Investigator as a single callable tool for the Main Orchestrator."""
    from langchain_core.tools import tool

    @tool
    async def investigate_episode(question: str) -> str:
        """Delegate a multi-source question. Include the clinical question, relevant constraints,
        date range and the specific evidence or uncertainty to investigate."""
        if not question.strip() or len(question) > 4000:
            return '{"status":"unavailable","reason":"invalid_investigation_question"}'
        result = await investigate_fn(
            sessions, clients, neo4j_database, episode_id, question, scoped=True
        )
        if result["guard_status"] != "accepted":
            return json.dumps(
                {"guard_status": result["guard_status"], "guard_reasons": result["guard_reasons"]}
            )
        return json.dumps(result, default=str)

    return investigate_episode
