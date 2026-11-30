"""Source-linked patient/episode summaries and Neo4j hybrid retrieval."""

import hashlib
import json
import re
from datetime import UTC, datetime
from difflib import SequenceMatcher
from uuid import UUID

from neo4j import AsyncDriver
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.embeddings import EmbeddingClient
from app.core.errors import AppError, ErrorCode
from app.models.entities import (
    CarePlan,
    CarePlanVersion,
    Episode,
    Observation,
    Patient,
    PatientReport,
    WorkflowCase,
)
from app.models.rag import (
    ClinicianSearchResponse,
    EpisodeEvidencePack,
    EpisodePreVisitBrief,
    EpisodeQuestionResponse,
    EvidenceSource,
    SearchCandidate,
)

VECTOR_INDEX = "search_summary_embedding"
FULLTEXT_INDEX = "search_summary_fulltext"
SUMMARY_VERSION = "source-summary-v1"


async def initialize_rag_indexes(driver: AsyncDriver, database: str, dimensions: int) -> None:
    async with driver.session(database=database) as graph:
        await graph.run(
            "CREATE CONSTRAINT search_summary_id_unique IF NOT EXISTS "
            "FOR (n:SearchSummary) REQUIRE n.id IS UNIQUE"
        )
        await graph.run(
            f"CREATE VECTOR INDEX {VECTOR_INDEX} IF NOT EXISTS FOR (n:SearchSummary) "
            f"ON n.embedding WITH [n.active, n.projection] OPTIONS {{indexConfig: {{"
            f"`vector.dimensions`: {int(dimensions)}, `vector.similarity_function`: 'cosine'}}}}"
        )
        await graph.run(
            f"CREATE FULLTEXT INDEX {FULLTEXT_INDEX} IF NOT EXISTS "
            "FOR (n:SearchSummary) ON EACH [n.text]"
        )
        await graph.run("CALL db.awaitIndexes(30)")


def _redact_identity(text: str, patient: Patient) -> str:
    for value in (patient.display_name, patient.external_ref):
        if value:
            text = re.sub(re.escape(value), "patient", text, flags=re.IGNORECASE)
    return text


async def _episode_summary(session: AsyncSession, episode: Episode, patient: Patient):
    source_ids: list[str] = []
    facts: list[str] = []
    plans = list(
        await session.scalars(
            select(CarePlanVersion)
            .join(CarePlan, CarePlan.id == CarePlanVersion.care_plan_id)
            .where(
                CarePlan.episode_id == episode.id,
                CarePlanVersion.status.in_(("approved", "superseded")),
            )
            .order_by(CarePlanVersion.effective_at)
        )
    )
    for plan in plans:
        source_ids.append(str(plan.id))
        medicines = [
            str(item.get("medication_name"))
            for item in (plan.content or {}).get("medications", [])
            if item.get("medication_name")
            and item.get("medication_name") != "Unresolved medication"
        ]
        title = _redact_identity(plan.title, patient)
        facts.append(
            f"Approved care plan: {title}. Medicines listed: "
            f"{', '.join(medicines) or 'not specified'}."
        )

    reports = list(
        await session.scalars(
            select(PatientReport)
            .where(PatientReport.episode_id == episode.id)
            .order_by(PatientReport.reported_at.desc())
            .limit(100)
        )
    )
    for report in reversed(reports):
        source_ids.append(str(report.id))
        statement = _redact_identity(report.original_text, patient).strip()
        if statement:
            facts.append(f"Patient-reported {report.report_type}: {statement[:700]}")

    observation_stats = list(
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
            .where(Observation.episode_id == episode.id)
            .group_by(Observation.observation_type, Observation.unit)
        )
    )
    observations = list(
        await session.scalars(
            select(Observation)
            .where(Observation.episode_id == episode.id)
            .order_by(Observation.observed_at.desc())
            .limit(100)
        )
    )
    for observation in observations:
        source_ids.append(str(observation.id))
    for kind, unit, count, first, last, minimum, maximum, average in observation_stats:
        facts.append(
            f"Observed {kind} data: {count} readings in {unit} from {first.date()} through "
            f"{last.date()}, range {minimum:g} to {maximum:g}, mean {average:g}."
        )
    if not facts:
        facts.append("No approved plan, patient report, or measurement is recorded yet.")
    return (
        _redact_identity(" ".join(facts), patient)[:6000],
        list(dict.fromkeys(source_ids)),
        reports,
        observations,
        plans,
    )


async def refresh_patient_episode_summaries(
    session: AsyncSession,
    driver: AsyncDriver,
    database: str,
    embeddings: EmbeddingClient,
    episode_id: UUID,
) -> dict:
    episode = await session.get(Episode, episode_id)
    if episode is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    patient = await session.get(Patient, episode.patient_id)
    episode_text, episode_sources, _, _, _ = await _episode_summary(session, episode, patient)
    episode_key = f"episode:{episode.id}"
    episode_doc_id = f"{episode_key}:{hashlib.sha256(episode_text.encode()).hexdigest()[:16]}"
    episode_vector = await embeddings.embed_document(episode_text)
    now = datetime.now(UTC).isoformat()

    episode_ids = list(
        await session.scalars(select(Episode).where(Episode.patient_id == patient.id))
    )
    patient_parts = []
    patient_source_ids = []
    for related in episode_ids:
        summary, sources, _, _, _ = await _episode_summary(session, related, patient)
        patient_parts.append(summary)
        patient_source_ids.extend(sources)
    patient_text = _redact_identity(" ".join(patient_parts), patient)[:12000]
    patient_key = f"patient:{patient.id}"
    patient_doc_id = f"{patient_key}:{hashlib.sha256(patient_text.encode()).hexdigest()[:16]}"
    patient_vector = await embeddings.embed_document(patient_text)

    await initialize_rag_indexes(driver, database, embeddings.dimensions)
    async with driver.session(database=database) as graph:
        await graph.run(
            "MERGE (p:Patient {id:$patient_id}) SET p.display_name=$display_name, "
            "p.external_ref=$external_ref, p.projection='agentic_health' "
            "MERGE (e:Episode {id:$episode_id}) SET e.status=$status, "
            "e.projection='agentic_health' MERGE (p)-[:HAS_EPISODE]->(e)",
            patient_id=str(patient.id),
            display_name=patient.display_name,
            external_ref=patient.external_ref,
            episode_id=str(episode.id),
            status=episode.status,
        )
        for key in (episode_key, patient_key):
            await graph.run(
                "MATCH (s:SearchSummary {document_key:$key}) SET s.active=false",
                key=key,
            )
        await graph.run(
            "MATCH (e:Episode {id:$episode_id}) MERGE (s:SearchSummary {id:$id}) "
            "SET s.document_key=$document_key, s.kind='episode', s.patient_id=$patient_id, "
            "s.episode_id=$episode_id, s.text=$text, s.source_ids=$source_ids, "
            "s.embedding=$embedding, s.model=$model, s.summary_version=$summary_version, "
            "s.generated_at=$generated_at, s.active=true, s.projection='agentic_health' "
            "MERGE (e)-[:HAS_SEARCH_SUMMARY]->(s)",
            id=episode_doc_id,
            document_key=episode_key,
            patient_id=str(patient.id),
            episode_id=str(episode.id),
            text=episode_text,
            source_ids=episode_sources,
            embedding=episode_vector,
            model=embeddings.model_name,
            summary_version=SUMMARY_VERSION,
            generated_at=now,
        )
        await graph.run(
            "MATCH (p:Patient {id:$patient_id}) MERGE (s:SearchSummary {id:$id}) "
            "SET s.document_key=$document_key, s.kind='patient', s.patient_id=$patient_id, "
            "s.episode_id=null, s.text=$text, s.source_ids=$source_ids, "
            "s.embedding=$embedding, s.model=$model, s.summary_version=$summary_version, "
            "s.generated_at=$generated_at, s.active=true, s.projection='agentic_health' "
            "MERGE (p)-[:HAS_SEARCH_SUMMARY]->(s)",
            id=patient_doc_id,
            document_key=patient_key,
            patient_id=str(patient.id),
            text=patient_text,
            source_ids=list(dict.fromkeys(patient_source_ids)),
            embedding=patient_vector,
            model=embeddings.model_name,
            summary_version=SUMMARY_VERSION,
            generated_at=now,
        )
    return {
        "patient_id": str(patient.id),
        "episode_id": str(episode.id),
        "summary_ids": [episode_doc_id, patient_doc_id],
        "source_count": len(set(episode_sources)),
    }


def _search_terms(query: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"[\w-]{2,}", query.casefold())))[:20]


async def search_patients_episodes(
    session: AsyncSession,
    driver: AsyncDriver,
    database: str,
    embeddings: EmbeddingClient,
    query: str,
    limit: int,
) -> ClinicianSearchResponse:
    await initialize_rag_indexes(driver, database, embeddings.dimensions)
    terms = _search_terms(query)
    lexical_matches = []
    all_patients = list(await session.scalars(select(Patient)))
    query_words = set(terms)
    identity_terms: set[str] = set()
    generic_name_words = {"patient", "fictional", "phase", "demo", "test", "episode"}
    for patient in all_patients:
        name_words = {
            word for word in _search_terms(patient.display_name) if word not in generic_name_words
        }
        exact_names = name_words.intersection(query_words)
        fuzzy_names = {
            name
            for name in name_words
            if len(name) >= 4
            and any(
                len(word) >= 4 and SequenceMatcher(None, name, word).ratio() >= 0.82
                for word in query_words
            )
        }
        external_match = bool(
            patient.external_ref and patient.external_ref.casefold() in query.casefold()
        )
        if external_match or exact_names or fuzzy_names:
            lexical_matches.append(patient)
            identity_terms.update(exact_names | fuzzy_names)
            if patient.external_ref:
                identity_terms.update(_search_terms(patient.external_ref))

    # Identity tokens are resolved through PostgreSQL and stripped before embedding the query.
    semantic_query = query
    for patient in all_patients:
        for identity in (patient.display_name, patient.external_ref):
            if identity:
                semantic_query = re.sub(
                    re.escape(identity), " ", semantic_query, flags=re.IGNORECASE
                )
    semantic_query = " ".join(
        word for word in _search_terms(semantic_query) if word not in identity_terms
    )
    semantic_query = " ".join(semantic_query.split()) or query
    vector = await embeddings.embed_query(semantic_query)
    candidates: dict[tuple[str, str], dict] = {}
    async with driver.session(database=database) as graph:
        vector_result = await graph.run(
            "MATCH (node:SearchSummary) "
            "SEARCH node IN (VECTOR INDEX search_summary_embedding "
            "FOR $embedding WHERE node.projection='agentic_health' AND node.active=true "
            "LIMIT $search_limit) SCORE AS score "
            "RETURN node.kind AS kind,node.patient_id AS patient_id,node.episode_id AS episode_id, "
            "node.text AS text,node.source_ids AS source_ids,"
            "node.generated_at AS generated_at,score ORDER BY score DESC",
            search_limit=max(limit * 8, 40),
            embedding=vector,
        )
        vector_rows = [row async for row in vector_result]
        for rank, row in enumerate(vector_rows, start=1):
            if row["episode_id"]:
                key = (row["patient_id"], row["episode_id"])
                entry = candidates.setdefault(
                    key,
                    {
                        "text": row["text"],
                        "sources": row["source_ids"],
                        "generated_at": row["generated_at"],
                        "score": 0.0,
                        "reasons": [],
                    },
                )
                entry["score"] += 1 / (60 + rank)
                entry["reasons"].append("semantic narrative match")

        if terms:
            lucene = " OR ".join(f'"{term}"' for term in terms)
            fulltext_result = await graph.run(
                "MATCH (node:SearchSummary) "
                "SEARCH node IN (FULLTEXT INDEX search_summary_fulltext "
                "FOR $search_query LIMIT $search_limit) SCORE AS score "
                "WHERE node.projection='agentic_health' AND node.active=true "
                "AND node.episode_id IS NOT NULL "
                "RETURN node.patient_id AS patient_id,node.episode_id AS episode_id, "
                "node.text AS text,node.source_ids AS source_ids,"
                "node.generated_at AS generated_at,score ORDER BY score DESC",
                search_query=lucene,
                search_limit=limit * 8,
            )
            fulltext_rows = [row async for row in fulltext_result]
            for rank, row in enumerate(fulltext_rows, start=1):
                key = (row["patient_id"], row["episode_id"])
                entry = candidates.setdefault(
                    key,
                    {
                        "text": row["text"],
                        "sources": row["source_ids"],
                        "generated_at": row["generated_at"],
                        "score": 0.0,
                        "reasons": [],
                    },
                )
                entry["score"] += 1 / (60 + rank)
                entry["reasons"].append("full-text narrative match")

    for patient in lexical_matches:
        episode_rows = list(
            await session.scalars(select(Episode).where(Episode.patient_id == patient.id))
        )
        for episode in episode_rows:
            key = (str(patient.id), str(episode.id))
            entry = candidates.setdefault(
                key,
                {
                    "text": "",
                    "sources": [],
                    "generated_at": datetime.now(UTC).isoformat(),
                    "score": 0.0,
                    "reasons": [],
                },
            )
            entry["score"] += 0.05
            entry["reasons"].append("patient name or identifier match")

    patient_ids = [UUID(key[0]) for key in candidates]
    episode_ids = [UUID(key[1]) for key in candidates]
    patients = (
        {
            str(p.id): p
            for p in await session.scalars(select(Patient).where(Patient.id.in_(patient_ids)))
        }
        if patient_ids
        else {}
    )
    episodes = (
        {
            str(e.id): e
            for e in await session.scalars(select(Episode).where(Episode.id.in_(episode_ids)))
        }
        if episode_ids
        else {}
    )
    sorted_items = sorted(candidates.items(), key=lambda item: item[1]["score"], reverse=True)
    results = []
    for (patient_id, episode_id), item in sorted_items[:limit]:
        patient = patients.get(patient_id)
        episode = episodes.get(episode_id)
        if patient is None or episode is None or str(episode.patient_id) != patient_id:
            continue
        results.append(
            SearchCandidate(
                patient_id=patient.id,
                display_name=patient.display_name,
                episode_id=episode.id,
                episode_status=episode.status,
                summary=item["text"],
                score=round(float(item["score"]), 5),
                match_reasons=list(dict.fromkeys(item["reasons"])),
                source_ids=[UUID(value) for value in item["sources"]],
                summary_generated_at=datetime.fromisoformat(item["generated_at"]),
            )
        )
    return ClinicianSearchResponse(
        query=query,
        candidates=results,
        semantic_index_status="ready" if results else "empty",
    )


async def get_episode_evidence_pack(
    session: AsyncSession,
    driver: AsyncDriver,
    database: str,
    episode_id: UUID,
    as_of: datetime | None = None,
    known_by: datetime | None = None,
) -> EpisodeEvidencePack:
    as_of = as_of or datetime.now(UTC)
    known_by = known_by or datetime.now(UTC)
    if any(value.tzinfo is None or value.utcoffset() is None for value in (as_of, known_by)):
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "as_of and known_by timestamps must include a timezone offset.",
            422,
        )
    episode = await session.get(Episode, episode_id)
    if episode is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    sources: list[EvidenceSource] = []
    reports = await session.scalars(
        select(PatientReport)
        .where(
            PatientReport.episode_id == episode_id,
            PatientReport.reported_at <= known_by,
            or_(
                (PatientReport.happened_at.is_(None) & PatientReport.happened_on.is_(None)),
                PatientReport.happened_at <= as_of,
                PatientReport.happened_on <= as_of.date(),
            ),
        )
        .order_by(PatientReport.reported_at)
    )
    for report in reports:
        sources.append(
            EvidenceSource(
                source_type="patient_report",
                source_id=report.id,
                occurred_at=report.happened_at,
                available_at=report.reported_at,
                content={
                    "report_type": report.report_type,
                    "original_text": report.original_text,
                    "details": report.details,
                    "time_precision": report.time_precision,
                },
            )
        )
    observations = await session.scalars(
        select(Observation)
        .where(
            Observation.episode_id == episode_id,
            Observation.observed_at <= as_of,
            Observation.received_at <= known_by,
        )
        .order_by(Observation.observed_at)
    )
    for observation in observations:
        sources.append(
            EvidenceSource(
                source_type="observation",
                source_id=observation.id,
                occurred_at=observation.observed_at,
                available_at=observation.received_at,
                content={
                    "observation_type": observation.observation_type,
                    "value": observation.value,
                    "unit": observation.unit,
                    "source": observation.source,
                    "quality_flags": observation.quality_flags,
                },
            )
        )
    plans = await session.scalars(
        select(CarePlanVersion)
        .join(CarePlan, CarePlan.id == CarePlanVersion.care_plan_id)
        .where(
            CarePlan.episode_id == episode_id,
            CarePlanVersion.status.in_(("approved", "superseded")),
            CarePlanVersion.effective_at <= as_of,
            CarePlanVersion.approved_at <= known_by,
        )
    )
    for plan in plans:
        sources.append(
            EvidenceSource(
                source_type="plan_version",
                source_id=plan.id,
                occurred_at=plan.effective_at,
                available_at=plan.approved_at,
                content={
                    "version": plan.version_number,
                    "title": plan.title,
                    "status": plan.status,
                    "content": plan.content,
                },
            )
        )
    summary = None
    if driver:
        async with driver.session(database=database) as graph:
            result = await graph.run(
                "MATCH (s:SearchSummary {document_key:$key,active:true}) "
                "RETURN s.text AS text ORDER BY s.generated_at DESC LIMIT 1",
                key=f"episode:{episode_id}",
            )
            record = await result.single()
            summary = record["text"] if record else None
    sources.sort(key=lambda item: (item.occurred_at or item.available_at, item.available_at))
    return EpisodeEvidencePack(
        episode_id=episode_id,
        patient_id=episode.patient_id,
        as_of=as_of,
        known_by=known_by,
        summary=summary,
        sources=sources,
    )


async def answer_episode_question(
    session: AsyncSession,
    driver: AsyncDriver,
    database: str,
    episode_id: UUID,
    question: str,
    as_of: datetime | None = None,
    known_by: datetime | None = None,
) -> EpisodeQuestionResponse:
    pack = await get_episode_evidence_pack(
        session, driver, database, episode_id, as_of=as_of, known_by=known_by
    )
    synonyms = {"tinnitus": "ringing", "vertigo": "dizziness", "lightheadedness": "dizziness"}
    terms = _search_terms(question)
    expanded = set(terms) | {synonyms[term] for term in terms if term in synonyms}
    ranked = []
    for source in pack.sources:
        text = json.dumps(source.content, ensure_ascii=True).casefold()
        words = set(_search_terms(text))
        overlap = len(expanded.intersection(words))
        if overlap:
            ranked.append((overlap, source))
    ranked.sort(
        key=lambda pair: (pair[0], pair[1].occurred_at or pair[1].available_at), reverse=True
    )
    citations = [source for _, source in ranked[:5]]
    if citations:
        cited_text = [
            source.content.get("original_text")
            or source.content.get("report_type")
            or str(source.content)
            for source in citations
        ]
        answer = (
            "The episode contains these recorded entries relevant to the question: "
            + "; ".join(
                f"{fact} [source {source.source_id}]"
                for fact, source in zip(cited_text, citations, strict=True)
            )
        )
    elif pack.summary:
        answer = (
            "No source record matched the question wording directly. The current source-linked "
            f"episode summary is: {pack.summary}"
        )
    else:
        answer = "No matching source records or indexed episode summary are available."
    return EpisodeQuestionResponse(
        question=question,
        answer=answer,
        citations=citations,
        as_of=pack.as_of,
        known_by=pack.known_by,
    )


async def get_episode_pre_visit_brief(
    session: AsyncSession,
    driver: AsyncDriver,
    database: str,
    episode_id: UUID,
    as_of: datetime | None = None,
    known_by: datetime | None = None,
) -> EpisodePreVisitBrief:
    pack = await get_episode_evidence_pack(
        session, driver, database, episode_id, as_of=as_of, known_by=known_by
    )
    now = pack.as_of
    plan_rows = await session.scalars(
        select(CarePlanVersion)
        .join(CarePlan, CarePlan.id == CarePlanVersion.care_plan_id)
        .where(
            CarePlan.episode_id == episode_id,
            CarePlanVersion.status == "approved",
            CarePlanVersion.effective_at <= now,
            or_(CarePlanVersion.effective_until.is_(None), CarePlanVersion.effective_until > now),
            CarePlanVersion.approved_at <= pack.known_by,
        )
    )
    active_plans = [
        {"id": str(plan.id), "version": plan.version_number, "title": plan.title}
        for plan in plan_rows
    ]
    open_cases = await session.scalars(
        select(WorkflowCase)
        .where(
            WorkflowCase.episode_id == episode_id,
            WorkflowCase.status.not_in(("resolved", "failed")),
            WorkflowCase.created_at <= pack.known_by,
        )
        .order_by(WorkflowCase.created_at)
    )
    cases = [
        {
            "id": str(case.id),
            "case_type": case.case_type,
            "status": case.status,
            "reason": case.reason,
        }
        for case in open_cases
    ]
    source_ids = [source.source_id for source in pack.sources]
    source_ids.extend(UUID(plan["id"]) for plan in active_plans)
    return EpisodePreVisitBrief(
        episode_id=episode_id,
        patient_id=pack.patient_id,
        as_of=pack.as_of,
        known_by=pack.known_by,
        summary=pack.summary,
        active_plan_versions=active_plans,
        open_cases=cases,
        evidence_source_count=len(pack.sources),
        source_ids=list(dict.fromkeys(source_ids)),
    )
