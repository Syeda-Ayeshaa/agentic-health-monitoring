import json
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from neo4j import AsyncDriver
from sqlalchemy import func, select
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
    plan_rows = await session.execute(
        select(CarePlan, CarePlanVersion)
        .outerjoin(CarePlanVersion, CarePlanVersion.care_plan_id == CarePlan.id)
        .where(CarePlan.episode_id == episode_id)
        .order_by(CarePlan.created_at, CarePlanVersion.version_number)
    )
    plans: dict[str, dict] = {}
    for plan, version in plan_rows:
        entry = plans.setdefault(
            str(plan.id),
            {"id": str(plan.id), "created_at": plan.created_at.isoformat(), "versions": []},
        )
        if version:
            entry["versions"].append(
                {
                    "id": str(version.id),
                    "version_number": version.version_number,
                    "status": version.status,
                    "title": version.title,
                    "source": version.source,
                    "effective_at": version.effective_at.isoformat()
                    if version.effective_at
                    else None,
                    "effective_until": (
                        version.effective_until.isoformat() if version.effective_until else None
                    ),
                }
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
    observation_summaries = list(
        await session.execute(
            select(
                Observation.observation_type,
                Observation.unit,
                func.count(Observation.id),
                func.min(Observation.observed_at),
                func.max(Observation.observed_at),
                func.min(Observation.value),
                func.max(Observation.value),
                func.avg(Observation.value),
            )
            .where(Observation.episode_id == episode_id)
            .group_by(Observation.observation_type, Observation.unit)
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
        await session.scalars(
            select(WorkflowCase)
            .where(WorkflowCase.episode_id == episode_id)
            .order_by(WorkflowCase.created_at)
        )
    )
    reminders = list(
        await session.scalars(
            select(Reminder)
            .where(Reminder.episode_id == episode_id)
            .order_by(Reminder.scheduled_at)
        )
    )
    async with driver.session(database=database) as graph:
        await graph.run(
            "MERGE (p:Patient {id: $id}) SET p.external_ref = $external_ref, "
            "p.display_name = $display_name, p.projection = 'agentic_health'",
            id=str(patient.id),
            external_ref=patient.external_ref,
            display_name=patient.display_name,
        )
        await graph.run(
            "MERGE (e:Episode {id: $id}) SET e.status=$status, e.opened_at=$opened_at, "
            "e.closed_at=$closed_at, e.projected_at=$projected_at, "
            "e.observation_summary_json=$observation_summary_json, "
            "e.projection='agentic_health' "
            "WITH e MATCH (p:Patient {id:$patient_id}) MERGE (p)-[:HAS_EPISODE]->(e)",
            id=str(episode.id),
            status=episode.status,
            opened_at=episode.opened_at.isoformat(),
            closed_at=episode.closed_at.isoformat() if episode.closed_at else None,
            projected_at=datetime.now(UTC).isoformat(),
            observation_summary_json=json.dumps(
                [
                    {
                        "observation_type": row[0],
                        "unit": row[1],
                        "count": row[2],
                        "first_observed_at": row[3].isoformat(),
                        "last_observed_at": row[4].isoformat(),
                        "minimum": row[5],
                        "maximum": row[6],
                        "mean": row[7],
                    }
                    for row in observation_summaries
                ]
            ),
            patient_id=str(patient.id),
        )
        for label, relationship in (
            ("PrescriptionDocument", "HAS_SOURCE_DOCUMENT"),
            ("ObservationRef", "HAS_OBSERVATION_REF"),
            ("PatientReport", "HAS_PATIENT_REPORT"),
            ("ReminderRef", "HAS_REMINDER"),
        ):
            await graph.run(
                f"MATCH (e:Episode {{id:$episode_id}}) "
                f"OPTIONAL MATCH (e)-[:{relationship}]->(n:{label}) DETACH DELETE n",
                episode_id=str(episode.id),
            )
        await graph.run(
            "MATCH (e:Episode {id:$episode_id}) "
            "OPTIONAL MATCH (e)-[:HAS_REVIEW_CASE]->(c:WorkflowCase) "
            "OPTIONAL MATCH (c)-[:HAS_REPLY]->(r:CaseReplyRef) "
            "OPTIONAL MATCH (c)-[:HAS_DECISION]->(d:CaseDecision) "
            "WITH collect(c)+collect(r)+collect(d) AS nodes "
            "UNWIND nodes AS n DETACH DELETE n",
            episode_id=str(episode.id),
        )
        await graph.run(
            "MATCH (e:Episode {id:$episode_id}) "
            "OPTIONAL MATCH (e)<-[:FOR_EPISODE]-(c:CarePlan) "
            "WITH c OPTIONAL MATCH (c)-[:HAS_VERSION]->(v:PlanVersion) DETACH DELETE v, c",
            episode_id=str(episode.id),
        )
        for plan in plans.values():
            await graph.run(
                "MATCH (e:Episode {id:$episode_id}) MERGE (c:CarePlan {id:$id}) "
                "SET c.created_at=$created_at, c.projection='agentic_health' "
                "MERGE (c)-[:FOR_EPISODE]->(e)",
                episode_id=str(episode.id),
                **{k: plan[k] for k in ("id", "created_at")},
            )
            for version in plan["versions"]:
                await graph.run(
                    "MATCH (c:CarePlan {id:$care_plan_id}) MERGE (v:PlanVersion {id:$id}) "
                    "SET v.version_number=$version_number, v.status=$status, v.title=$title, "
                    "v.source=$source, v.effective_at=$effective_at, "
                    "v.effective_until=$effective_until, v.projection='agentic_health' "
                    "MERGE (c)-[:HAS_VERSION]->(v)",
                    care_plan_id=plan["id"],
                    **version,
                )
        for document in documents:
            await graph.run(
                "MATCH (e:Episode {id:$episode_id}) MERGE (d:PrescriptionDocument {id:$id}) "
                "SET d.filename=$filename, d.media_type=$media_type, d.sha256=$sha256, "
                "d.created_at=$created_at, d.projection='agentic_health' "
                "MERGE (e)-[:HAS_SOURCE_DOCUMENT]->(d)",
                episode_id=str(episode.id),
                id=str(document.id),
                filename=document.original_filename,
                media_type=document.media_type,
                sha256=document.sha256,
                created_at=document.created_at.isoformat(),
            )
            if document.care_plan_id:
                await graph.run(
                    "MATCH (d:PrescriptionDocument {id:$document_id}) "
                    "MATCH (c:CarePlan {id:$care_plan_id}) "
                    "MERGE (d)-[:GENERATED_PLAN]->(c)",
                    document_id=str(document.id),
                    care_plan_id=str(document.care_plan_id),
                )
        for observation in observations:
            await graph.run(
                "MATCH (e:Episode {id:$episode_id}) MERGE (o:ObservationRef {id:$id}) "
                "SET o.observation_type=$kind, o.source=$source, o.observed_at=$observed_at, "
                "o.received_at=$received_at, o.unit=$unit, o.projection='agentic_health' "
                "MERGE (e)-[:HAS_OBSERVATION_REF]->(o)",
                episode_id=str(episode.id),
                id=str(observation.id),
                kind=observation.observation_type,
                source=observation.source,
                observed_at=observation.observed_at.isoformat(),
                received_at=observation.received_at.isoformat(),
                unit=observation.unit,
            )
        for report in reports:
            await graph.run(
                "MATCH (e:Episode {id:$episode_id}) MERGE (r:PatientReport {id:$id}) "
                "SET r.report_type=$report_type, r.time_precision=$precision, "
                "r.happened_at=$happened_at, r.happened_on=$happened_on, "
                "r.reported_at=$reported_at, r.projection='agentic_health' "
                "MERGE (e)-[:HAS_PATIENT_REPORT]->(r)",
                episode_id=str(episode.id),
                id=str(report.id),
                report_type=report.report_type,
                precision=report.time_precision,
                happened_at=report.happened_at.isoformat() if report.happened_at else None,
                happened_on=report.happened_on.isoformat() if report.happened_on else None,
                reported_at=report.reported_at.isoformat(),
            )
        for case in cases:
            await graph.run(
                "MATCH (e:Episode {id:$episode_id}) MERGE (c:WorkflowCase {id:$id}) "
                "SET c.case_type=$case_type, c.status=$status, c.created_at=$created_at, "
                "c.updated_at=$updated_at, c.projection='agentic_health' "
                "MERGE (e)-[:HAS_REVIEW_CASE]->(c)",
                episode_id=str(episode.id),
                id=str(case.id),
                case_type=case.case_type,
                status=case.status,
                created_at=case.created_at.isoformat(),
                updated_at=case.updated_at.isoformat(),
            )
            replies = list(
                await session.scalars(
                    select(WorkflowCaseReply)
                    .where(WorkflowCaseReply.case_id == case.id)
                    .order_by(WorkflowCaseReply.created_at)
                )
            )
            for reply in replies:
                await graph.run(
                    "MATCH (c:WorkflowCase {id:$case_id}) "
                    "MERGE (r:CaseReplyRef {id:$id}) "
                    "SET r.client_message_id=$client_message_id, r.created_at=$created_at, "
                    "r.projection='agentic_health' MERGE (c)-[:HAS_REPLY]->(r)",
                    case_id=str(case.id),
                    id=str(reply.id),
                    client_message_id=reply.client_message_id,
                    created_at=reply.created_at.isoformat(),
                )
            decisions = list(
                await session.scalars(
                    select(WorkflowCaseDecision)
                    .where(WorkflowCaseDecision.case_id == case.id)
                    .order_by(WorkflowCaseDecision.created_at)
                )
            )
            for decision in decisions:
                await graph.run(
                    "MATCH (c:WorkflowCase {id:$case_id}) "
                    "MERGE (d:CaseDecision {id:$id}) "
                    "SET d.decision=$decision, d.created_at=$created_at, "
                    "d.projection='agentic_health' MERGE (c)-[:HAS_DECISION]->(d)",
                    case_id=str(case.id),
                    id=str(decision.id),
                    decision=decision.decision,
                    created_at=decision.created_at.isoformat(),
                )
        for reminder in reminders:
            await graph.run(
                "MATCH (e:Episode {id:$episode_id}) "
                "MERGE (r:ReminderRef {id:$id}) "
                "SET r.status=$status, r.scheduled_at=$scheduled_at, r.sent_at=$sent_at, "
                "r.projection='agentic_health' MERGE (e)-[:HAS_REMINDER]->(r) "
                "WITH r MATCH (v:PlanVersion {id:$plan_version_id}) "
                "MERGE (r)-[:FROM_PLAN_VERSION]->(v)",
                episode_id=str(episode.id),
                id=str(reminder.id),
                status=reminder.status,
                scheduled_at=reminder.scheduled_at.isoformat(),
                sent_at=reminder.sent_at.isoformat() if reminder.sent_at else None,
                plan_version_id=str(reminder.plan_version_id),
            )
    return {"episode_id": str(episode.id), "patient_id": str(patient.id)}


async def process_graph_outbox(
    sessions: async_sessionmaker[AsyncSession],
    driver: AsyncDriver,
    database: str,
    limit: int = 100,
    embeddings: EmbeddingClient | None = None,
) -> dict:
    await initialize_graph(driver, database)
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
                    UUID(event.payload["episode_id"]) if event.payload.get("episode_id") else None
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
                        event = await session.get(GraphOutboxEvent, event_id, with_for_update=True)
                        if event:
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
                        event = await session.get(GraphOutboxEvent, event_id, with_for_update=True)
                        if event:
                            event.status = "dead_letter" if event_attempts >= 5 else "failed"
                            event.claimed_at = None
                            event.last_error = type(exc).__name__[:500]
                failed += 1
    return {"processed": processed, "failed": failed}


async def rebuild_graph(
    sessions: async_sessionmaker[AsyncSession],
    driver: AsyncDriver,
    database: str,
    embeddings: EmbeddingClient | None = None,
):
    await initialize_graph(driver, database)
    async with sessions() as session:
        patient_rows = list(await session.scalars(select(Patient).order_by(Patient.id)))
        episode_ids = list(await session.scalars(select(Episode.id).order_by(Episode.created_at)))
    async with driver.session(database=database) as graph:
        await graph.run(
            "MATCH (n) WHERE n.projection = $projection AND NOT n:SearchSummary DETACH DELETE n",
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
                .where(GraphOutboxEvent.status != "processed")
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
    summaries = list(
        await session.execute(
            select(
                Observation.observation_type,
                Observation.unit,
                func.count(Observation.id),
                func.min(Observation.observed_at),
                func.max(Observation.observed_at),
                func.min(Observation.value),
                func.max(Observation.value),
                func.avg(Observation.value),
            )
            .where(Observation.episode_id == episode_id)
            .group_by(Observation.observation_type, Observation.unit)
        )
    )
    for row in summaries:
        counts[row[0]] += row[2]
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
