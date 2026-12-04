import json
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from neo4j import AsyncDriver
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clients.embeddings import EmbeddingClient
from app.core.errors import AppError, ErrorCode
from app.models.entities import (
    CarePlan,
    CarePlanVersion,
    Episode,
    GraphOutboxEvent,
    Observation,
    ObservationCorrection,
    Patient,
    PatientReport,
    PrescriptionDocument,
    Reminder,
    WorkflowCase,
    WorkflowCaseDecision,
    WorkflowCaseReply,
)
from app.services.observations import get_observation_statistics

logger = logging.getLogger(__name__)

CONSTRAINTS = (
    "CREATE CONSTRAINT patient_id_unique IF NOT EXISTS FOR (n:Patient) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT episode_id_unique IF NOT EXISTS FOR (n:Episode) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT care_plan_id_unique IF NOT EXISTS FOR (n:CarePlan) REQUIRE n.id IS UNIQUE",
    (
        "CREATE CONSTRAINT plan_version_id_unique IF NOT EXISTS "
        "FOR (n:PlanVersion) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT document_id_unique IF NOT EXISTS "
        "FOR (n:PrescriptionDocument) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT observation_ref_id_unique IF NOT EXISTS "
        "FOR (n:ObservationRef) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT patient_report_id_unique IF NOT EXISTS "
        "FOR (n:PatientReport) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT workflow_case_id_unique IF NOT EXISTS "
        "FOR (n:WorkflowCase) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT case_reply_ref_id_unique IF NOT EXISTS "
        "FOR (n:CaseReplyRef) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT case_decision_id_unique IF NOT EXISTS "
        "FOR (n:CaseDecision) REQUIRE n.id IS UNIQUE"
    ),
    (
        "CREATE CONSTRAINT reminder_ref_id_unique IF NOT EXISTS "
        "FOR (n:ReminderRef) REQUIRE n.id IS UNIQUE"
    ),
)


async def initialize_graph(driver: AsyncDriver, database: str) -> None:
    async with driver.session(database=database) as session:
        for statement in CONSTRAINTS:
            await session.run(statement)


async def project_episode_from_postgres(
    session: AsyncSession, driver: AsyncDriver, database: str, episode_id: UUID
) -> dict:
    episode = await session.get(Episode, episode_id)
    if episode is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    patient = await session.get(Patient, episode.patient_id)
    plan_rows = list(
        await session.scalars(select(CarePlan).where(CarePlan.episode_id == episode_id))
    )
    versions = list(
        await session.scalars(
            select(CarePlanVersion).where(
                CarePlanVersion.care_plan_id.in_([plan.id for plan in plan_rows])
            )
        )
    )
    documents = list(
        await session.scalars(
            select(PrescriptionDocument).where(PrescriptionDocument.episode_id == episode_id)
        )
    )
    observations = list(
        await session.scalars(
            select(Observation)
            .where(Observation.episode_id == episode_id)
            .order_by(Observation.observed_at.desc(), Observation.id)
            .limit(100)
        )
    )
    reports = list(
        await session.scalars(
            select(PatientReport)
            .where(PatientReport.episode_id == episode_id)
            .order_by(PatientReport.reported_at.desc(), PatientReport.id)
            .limit(100)
        )
    )
    cases = list(
        await session.scalars(select(WorkflowCase).where(WorkflowCase.episode_id == episode_id))
    )
    case_ids = [case.id for case in cases]
    replies = (
        list(
            await session.scalars(
                select(WorkflowCaseReply).where(WorkflowCaseReply.case_id.in_(case_ids))
            )
        )
        if cases
        else []
    )
    decisions = (
        list(
            await session.scalars(
                select(WorkflowCaseDecision).where(WorkflowCaseDecision.case_id.in_(case_ids))
            )
        )
        if cases
        else []
    )
    reminders = list(
        await session.scalars(select(Reminder).where(Reminder.episode_id == episode_id))
    )
    summaries = await get_observation_statistics(session, episode_id)

    def iso(value):
        return value.isoformat() if value is not None else None

    batches = [
        (
            "CarePlan",
            "FOR_EPISODE",
            [{"id": str(row.id), "created_at": iso(row.created_at)} for row in plan_rows],
        ),
        (
            "PrescriptionDocument",
            "HAS_SOURCE_DOCUMENT",
            [
                {
                    "id": str(row.id),
                    "filename": row.original_filename,
                    "media_type": row.media_type,
                    "sha256": row.sha256,
                    "created_at": iso(row.created_at),
                }
                for row in documents
            ],
        ),
        (
            "ObservationRef",
            "HAS_OBSERVATION_REF",
            [
                {
                    "id": str(row.id),
                    "observation_type": row.observation_type,
                    "source": row.source,
                    "observed_at": iso(row.observed_at),
                    "received_at": iso(row.received_at),
                    "unit": row.unit,
                }
                for row in observations
            ],
        ),
        (
            "PatientReport",
            "HAS_PATIENT_REPORT",
            [
                {
                    "id": str(row.id),
                    "report_type": row.report_type,
                    "time_precision": row.time_precision,
                    "happened_at": iso(row.happened_at),
                    "happened_on": iso(row.happened_on),
                    "reported_at": iso(row.reported_at),
                }
                for row in reports
            ],
        ),
        (
            "WorkflowCase",
            "HAS_REVIEW_CASE",
            [
                {
                    "id": str(row.id),
                    "case_type": row.case_type,
                    "status": row.status,
                    "created_at": iso(row.created_at),
                    "updated_at": iso(row.updated_at),
                }
                for row in cases
            ],
        ),
        (
            "ReminderRef",
            "HAS_REMINDER",
            [
                {
                    "id": str(row.id),
                    "status": row.status,
                    "scheduled_at": iso(row.scheduled_at),
                    "sent_at": iso(row.sent_at),
                }
                for row in reminders
            ],
        ),
    ]
    async with driver.session(database=database) as graph, await graph.begin_transaction() as tx:
        await tx.run(
            "MERGE (p:Patient {id:$patient_id}) SET p.display_name=$display_name, "
            "p.external_ref=$external_ref, p.projection='agentic_health' "
            "MERGE (e:Episode {id:$episode_id}) SET e.status=$status, e.opened_at=$opened_at, "
            "e.closed_at=$closed_at, "
            "e.projected_at=$projected_at, e.observation_summary_json=$stats, "
            "e.projection='agentic_health' "
            "MERGE (p)-[:HAS_EPISODE]->(e)",
            patient_id=str(patient.id),
            episode_id=str(episode.id),
            display_name=patient.display_name,
            external_ref=patient.external_ref,
            status=episode.status,
            opened_at=iso(episode.opened_at),
            closed_at=iso(episode.closed_at),
            projected_at=iso(datetime.now(UTC)),
            stats=json.dumps(
                [
                    {
                        "observation_type": r[0],
                        "unit": r[1],
                        "count": r[2],
                        "first_observed_at": iso(r[3]),
                        "last_observed_at": iso(r[4]),
                        "minimum": r[5],
                        "maximum": r[6],
                        "mean": r[7],
                    }
                    for r in summaries
                ]
            ),
        )
        for label, relationship, rows in batches:
            pattern = (
                f"(e)<-[:{relationship}]-(n:{label})"
                if label == "CarePlan"
                else f"(e)-[:{relationship}]->(n:{label})"
            )
            await tx.run(
                f"MATCH (e:Episode {{id:$episode_id}}) MATCH {pattern} "
                "OPTIONAL MATCH (n)-[:HAS_VERSION|HAS_REPLY|HAS_DECISION]->(child) "
                "DETACH DELETE child, n",
                episode_id=str(episode.id),
            )
            link = (
                f"(n)-[:{relationship}]->(e)"
                if label == "CarePlan"
                else f"(e)-[:{relationship}]->(n)"
            )
            await tx.run(
                f"MATCH (e:Episode {{id:$episode_id}}) UNWIND $rows AS row "
                f"MERGE (n:{label} {{id:row.id}}) SET n += row, n.projection='agentic_health' "
                f"MERGE {link}",
                episode_id=str(episode.id),
                rows=rows,
            )
        await tx.run(
            "UNWIND $rows AS row MATCH (c:CarePlan {id:row.care_plan_id}) "
            "MERGE (v:PlanVersion {id:row.id}) SET v += row, v.projection='agentic_health' "
            "MERGE (c)-[:HAS_VERSION]->(v)",
            rows=[
                {
                    "id": str(r.id),
                    "care_plan_id": str(r.care_plan_id),
                    "version_number": r.version_number,
                    "status": r.status,
                    "title": r.title,
                    "source": r.source,
                    "effective_at": iso(r.effective_at),
                    "effective_until": iso(r.effective_until),
                }
                for r in versions
            ],
        )
        for label, relationship, rows in (
            (
                "CaseReplyRef",
                "HAS_REPLY",
                [
                    {
                        "id": str(r.id),
                        "case_id": str(r.case_id),
                        "client_message_id": r.client_message_id,
                        "created_at": iso(r.created_at),
                    }
                    for r in replies
                ],
            ),
            (
                "CaseDecision",
                "HAS_DECISION",
                [
                    {
                        "id": str(r.id),
                        "case_id": str(r.case_id),
                        "decision": r.decision,
                        "created_at": iso(r.created_at),
                    }
                    for r in decisions
                ],
            ),
        ):
            await tx.run(
                "UNWIND $rows AS row MATCH (c:WorkflowCase {id:row.case_id}) "
                f"MERGE (n:{label} {{id:row.id}}) SET n += row, n.projection='agentic_health' "
                f"MERGE (c)-[:{relationship}]->(n)",
                rows=rows,
            )
        await tx.run(
            "UNWIND $rows AS row MATCH (d:PrescriptionDocument {id:row.id}), "
            "(c:CarePlan {id:row.plan_id}) MERGE (d)-[:GENERATED_PLAN]->(c)",
            rows=[
                {"id": str(r.id), "plan_id": str(r.care_plan_id)}
                for r in documents
                if r.care_plan_id
            ],
        )
        await tx.run(
            "UNWIND $rows AS row MATCH (r:ReminderRef {id:row.id}), "
            "(v:PlanVersion {id:row.plan_id}) MERGE (r)-[:FROM_PLAN_VERSION]->(v)",
            rows=[{"id": str(r.id), "plan_id": str(r.plan_version_id)} for r in reminders],
        )
        await tx.commit()
    return {"episode_id": str(episode.id), "patient_id": str(patient.id)}


async def process_graph_outbox(
    sessions: async_sessionmaker[AsyncSession],
    driver: AsyncDriver,
    database: str,
    limit: int = 100,
    embeddings: EmbeddingClient | None = None,
) -> dict:
    # A shared maintenance lock prevents rebuilds racing outbox projection.
    async with sessions() as guard, guard.begin():
        acquired = await guard.scalar(text("SELECT pg_try_advisory_xact_lock(74002183)"))
        if not acquired:
            return {"processed": 0, "failed": 0}
        processed = 0
        failed = 0
        attempted_ids: set[UUID] = set()
        for _ in range(limit):
            event_id = None
            async with sessions() as session:
                async with session.begin():
                    event = await session.scalar(
                        select(GraphOutboxEvent)
                        .where(
                            GraphOutboxEvent.id.not_in(attempted_ids)
                            if attempted_ids
                            else GraphOutboxEvent.status != "processed",
                            GraphOutboxEvent.available_at <= datetime.now(UTC),
                            GraphOutboxEvent.status.in_(("pending", "failed"))
                            | (
                                (GraphOutboxEvent.status == "processing")
                                & (
                                    GraphOutboxEvent.claimed_at
                                    < datetime.now(UTC) - timedelta(minutes=5)
                                )
                            ),
                        )
                        .order_by(GraphOutboxEvent.created_at, GraphOutboxEvent.id)
                        .with_for_update(skip_locked=True)
                        .limit(1)
                    )
                    if event is None:
                        break
                    event.status = "processing"
                    event.attempts += 1
                    event.claimed_at = datetime.now(UTC)
                    event_id = event.id
                    attempted_ids.add(event_id)
                    event_attempts = event.attempts
                    aggregate_type = event.aggregate_type
                    aggregate_id = event.aggregate_id
                    episode_id = (
                        UUID(event.payload["episode_id"])
                        if event.payload.get("episode_id")
                        else None
                    )
                try:
                    if aggregate_type == "patient":
                        async with sessions() as projection_session:
                            patient = await projection_session.get(Patient, aggregate_id)
                            if patient is None:
                                raise ValueError("Patient referenced by graph event is missing")
                            async with driver.session(database=database) as graph:
                                await graph.run(
                                    "MERGE (p:Patient {id:$id}) SET p.external_ref=$external_ref, "
                                    "p.display_name=$display_name, p.projection='agentic_health'",
                                    id=str(patient.id),
                                    external_ref=patient.external_ref,
                                    display_name=patient.display_name,
                                )
                            episode_ids = list(
                                await projection_session.scalars(
                                    select(Episode.id).where(Episode.patient_id == aggregate_id)
                                )
                            )
                            for related_episode_id in episode_ids:
                                await project_episode_from_postgres(
                                    projection_session, driver, database, related_episode_id
                                )
                                if embeddings is not None:
                                    from app.services.rag import refresh_patient_episode_summaries

                                    await refresh_patient_episode_summaries(
                                        projection_session,
                                        driver,
                                        database,
                                        embeddings,
                                        related_episode_id,
                                    )
                    else:
                        async with sessions() as projection_session:
                            await project_episode_from_postgres(
                                projection_session, driver, database, episode_id
                            )
                            if embeddings is not None:
                                from app.services.rag import refresh_patient_episode_summaries

                                await refresh_patient_episode_summaries(
                                    projection_session, driver, database, embeddings, episode_id
                                )
                    async with sessions() as session:
                        async with session.begin():
                            event = await session.get(
                                GraphOutboxEvent, event_id, with_for_update=True
                            )
                            if (
                                event
                                and event.status == "processing"
                                and event.attempts == event_attempts
                            ):
                                event.status = "processed"
                                event.processed_at = datetime.now(UTC)
                                event.claimed_at = None
                                event.last_error = None
                    processed += 1
                except Exception as exc:
                    logger.warning(
                        "Neo4j outbox projection failed",
                        extra={"event_id": str(event_id), "attempt": event_attempts},
                    )
                    async with sessions() as session:
                        async with session.begin():
                            event = await session.get(
                                GraphOutboxEvent, event_id, with_for_update=True
                            )
                            if (
                                event
                                and event.status == "processing"
                                and event.attempts == event_attempts
                            ):
                                event.status = "dead_letter" if event_attempts >= 5 else "failed"
                                event.claimed_at = None
                                event.available_at = datetime.now(UTC) + timedelta(
                                    seconds=min(300, 2**event_attempts)
                                )
                                event.last_error = type(exc).__name__[:500]
                    failed += 1
        return {"processed": processed, "failed": failed}


async def rebuild_graph(
    sessions: async_sessionmaker[AsyncSession],
    driver: AsyncDriver,
    database: str,
    embeddings: EmbeddingClient | None = None,
):
    async with sessions() as guard, guard.begin():
        await guard.execute(text("SELECT pg_advisory_xact_lock(74002183)"))
        async with sessions() as session:
            pending_ids = list(
                await session.scalars(
                    select(GraphOutboxEvent.id).where(GraphOutboxEvent.status != "processed")
                )
            )
            patient_rows = list(await session.scalars(select(Patient).order_by(Patient.id)))
            episode_ids = list(
                await session.scalars(select(Episode.id).order_by(Episode.created_at))
            )
        async with driver.session(database=database) as graph:
            await graph.run(
                "MATCH (n) WHERE n.projection = $projection DETACH DELETE n",
                projection="agentic_health",
            )
            for patient in patient_rows:
                await graph.run(
                    "MERGE (p:Patient {id:$id}) SET p.external_ref=$external_ref, "
                    "p.display_name=$display_name, p.projection='agentic_health'",
                    id=str(patient.id),
                    external_ref=patient.external_ref,
                    display_name=patient.display_name,
                )
        for episode_id in episode_ids:
            async with sessions() as session:
                await project_episode_from_postgres(session, driver, database, episode_id)
                if embeddings is not None:
                    from app.services.rag import refresh_patient_episode_summaries

                    await refresh_patient_episode_summaries(
                        session, driver, database, embeddings, episode_id
                    )
        async with sessions() as session:
            async with session.begin():
                await session.execute(
                    GraphOutboxEvent.__table__.update()
                    .where(GraphOutboxEvent.id.in_(pending_ids))
                    .values(status="processed", processed_at=datetime.now(UTC), last_error=None)
                )
        return {"episodes_rebuilt": len(episode_ids)}


async def get_twin(
    session: AsyncSession, driver: AsyncDriver | None, database: str, episode_id: UUID
):
    episode = await session.get(Episode, episode_id)
    if episode is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    patient = await session.get(Patient, episode.patient_id)
    plans = list(
        await session.execute(
            select(CarePlanVersion, CarePlan)
            .join(CarePlan, CarePlan.id == CarePlanVersion.care_plan_id)
            .where(CarePlan.episode_id == episode_id)
            .order_by(CarePlanVersion.version_number)
        )
    )
    observations = list(
        await session.scalars(
            select(Observation)
            .where(Observation.episode_id == episode_id)
            .order_by(Observation.observed_at.desc(), Observation.id)
            .limit(100)
        )
    )
    reports = list(
        await session.scalars(
            select(PatientReport)
            .where(PatientReport.episode_id == episode_id)
            .order_by(PatientReport.reported_at.desc(), PatientReport.id)
            .limit(100)
        )
    )
    report_count = int(
        await session.scalar(
            select(func.count(PatientReport.id)).where(PatientReport.episode_id == episode_id)
        )
        or 0
    )
    correction_count = await session.scalar(
        select(func.count(ObservationCorrection.id))
        .join(Observation, Observation.id == ObservationCorrection.observation_id)
        .where(Observation.episode_id == episode_id)
    )
    pending = int(
        await session.scalar(
            select(func.count(GraphOutboxEvent.id)).where(
                GraphOutboxEvent.aggregate_id.in_((episode_id, patient.id)),
                GraphOutboxEvent.status != "processed",
            )
        )
        or 0
    )
    as_of = datetime.now(UTC)
    current_plans = [
        version
        for version, _ in plans
        if version.status in ("approved", "superseded")
        and version.effective_at
        and version.effective_at <= as_of
        and (version.effective_until is None or version.effective_until > as_of)
    ]
    counts = {kind: 0 for kind in ("glucose", "insulin_delivery", "meal")}
    summaries = await get_observation_statistics(session, episode_id)
    for row in summaries:
        counts[row[0]] = counts.get(row[0], 0) + row[2]
    graph_state = "disabled" if driver is None else "stale" if pending else "current"
    graph_node_count = None
    if driver is not None:
        try:
            async with driver.session(database=database) as graph:
                result = await graph.run(
                    "MATCH (p:Patient {id:$patient_id})-[pe:HAS_EPISODE]->"
                    "(e:Episode {id:$episode_id}) "
                    "OPTIONAL MATCH (e)-[r]-() "
                    "RETURN count(DISTINCT pe) + count(DISTINCT r) AS count",
                    patient_id=str(patient.id),
                    episode_id=str(episode.id),
                )
                row = await result.single()
                graph_node_count = row["count"] if row else 0
            if graph_node_count == 0:
                graph_state = "stale"
        except Exception:
            graph_state = "unavailable"
    return {
        "episode_id": episode.id,
        "patient_id": patient.id,
        "as_of": as_of,
        "graph": {
            "status": graph_state,
            "pending_events": pending,
            "relationship_count": graph_node_count,
        },
        "current_plan_version_ids": [version.id for version in current_plans],
        "plan_versions": [
            {
                "id": version.id,
                "care_plan_id": plan.id,
                "version_number": version.version_number,
                "title": version.title,
                "status": version.status,
                "source": version.source,
                "effective_at": version.effective_at,
                "effective_until": version.effective_until,
            }
            for version, plan in plans
        ],
        "observation_counts": counts,
        "observed_summaries": [
            {
                "observation_type": row[0],
                "unit": row[1],
                "count": row[2],
                "first_observed_at": row[3],
                "last_observed_at": row[4],
                "minimum": row[5],
                "maximum": row[6],
                "mean": float(row[7]),
            }
            for row in summaries
        ],
        "evidence_sample_limit": 100,
        "patient_report_count": report_count,
        "correction_count": int(correction_count or 0),
        "evidence": [
            {
                "kind": "observation",
                "id": row.id,
                "observed_at": row.observed_at,
                "received_at": row.received_at,
                "source": row.source,
                "source_event_id": row.source_event_id,
                "source_device": row.source_device,
                "observation_type": row.observation_type,
                "value": row.value,
                "unit": row.unit,
                "time_offset_minutes": row.observed_offset_minutes,
                "quality_flags": row.quality_flags,
                "time_precision": row.time_precision,
            }
            for row in observations[:100]
        ]
        + [
            {
                "kind": "patient_report",
                "id": row.id,
                "reported_at": row.reported_at,
                "happened_at": row.happened_at,
                "happened_on": row.happened_on,
                "report_type": row.report_type,
                "original_text": row.original_text,
                "time_precision": row.time_precision,
            }
            for row in reports[:100]
        ],
        "warnings": ["Graph projection is not current; PostgreSQL is authoritative."]
        if graph_state != "current"
        else [],
    }
