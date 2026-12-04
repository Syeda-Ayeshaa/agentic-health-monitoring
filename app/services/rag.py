"""Source-linked patient/episode summaries and Neo4j hybrid retrieval."""

import hashlib
import json
import re
from datetime import UTC, datetime
from difflib import SequenceMatcher
from uuid import UUID

from neo4j import AsyncDriver
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.clients.embeddings import EmbeddingClient
from app.core.errors import AppError, ErrorCode
from app.models.entities import (
    CarePlan,
    CarePlanVersion,
    Episode,
    Observation,
    ObservationCorrection,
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
    ObservationSearchFilter,
    SearchCandidate,
)

VECTOR_INDEX = "search_summary_embedding"
FULLTEXT_INDEX = "search_summary_fulltext"
SUMMARY_VERSION = "source-summary-v2"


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
    for word in re.findall(r"[\w-]{3,}", patient.display_name):
        if word.casefold() not in {"patient", "fictional", "demo", "test"}:
            text = re.sub(r"\b" + re.escape(word) + r"\b", "patient", text, flags=re.IGNORECASE)
    return text


def _summary_from_sources(sources: list[EvidenceSource]) -> str | None:
    facts = []
    for source in sources:
        item = source.content
        if source.source_type == "plan_version":
            medicines = [
                m["medication_name"]
                for m in item["content"].get("medications", [])
                if m.get("medication_name") and m["medication_name"] != "Unresolved medication"
            ]
            fact = (
                f"Approved care plan: {item['title']}. Medicines listed: "
                f"{', '.join(medicines) or 'not specified'}."
            )
        elif source.source_type == "patient_report":
            fact = f"Patient-reported {item['report_type']}: {item['original_text']}"
        else:
            fact = (
                f"Observed {item['observation_type']}: {item['value']:g} "
                f"{item['unit']} at {source.occurred_at.isoformat()}."
            )
        facts.append(f"{fact} [source {source.source_id}]")
    return " ".join(facts) if facts else None


async def _episode_summary(session: AsyncSession, episode: Episode, patient: Patient):
    pack = await get_episode_evidence_pack(session, None, "", episode.id)
    text = _redact_identity(pack.summary or "No eligible source records are recorded yet.", patient)
    return (
        text[:6000],
        [str(source.source_id) for source in pack.sources],
        pack.truncated or len(text) > 6000,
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
    # Serialize patient-wide revisions, including manual refreshes and worker refreshes.
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"summary:{patient.id}"},
    )
    episode_text, episode_sources, truncated = await _episode_summary(session, episode, patient)
    related_episodes = list(
        await session.scalars(
            select(Episode).where(Episode.patient_id == patient.id).order_by(Episode.id).limit(101)
        )
    )
    truncated |= len(related_episodes) > 100
    patient_parts, patient_sources = [], []
    for related in related_episodes[:100]:
        if related.id == episode.id:
            summary, sources, partial = episode_text, episode_sources, truncated
        else:
            summary, sources, partial = await _episode_summary(session, related, patient)
        patient_parts.append(summary)
        patient_sources.extend(sources)
        truncated |= partial
    truncated |= len(" ".join(patient_parts)) > 12000
    docs = []
    for kind, entity_id, value, sources in (
        ("episode", episode.id, episode_text, episode_sources),
        (
            "patient",
            patient.id,
            " ".join(patient_parts)[:12000],
            list(dict.fromkeys(patient_sources)),
        ),
    ):
        key = f"{kind}:{entity_id}"
        digest = hashlib.sha256(
            json.dumps(
                [value, sources, embeddings.model_name, embeddings.dimensions, SUMMARY_VERSION],
                sort_keys=True,
            ).encode()
        ).hexdigest()
        docs.append(
            {
                "id": f"{key}:{digest}",
                "document_key": key,
                "kind": kind,
                "patient_id": str(patient.id),
                "episode_id": str(episode.id) if kind == "episode" else None,
                "text": value,
                "source_ids": sources,
                "model": embeddings.model_name,
                "summary_version": SUMMARY_VERSION,
                "generated_at": datetime.now(UTC).isoformat(),
                "active": True,
                "projection": "agentic_health",
                "truncated": truncated,
            }
        )
    async with driver.session(database=database) as graph:
        result = await graph.run(
            "MATCH (s:SearchSummary) WHERE s.id IN $ids "
            "RETURN s.id AS id, s.embedding AS embedding",
            ids=[doc["id"] for doc in docs],
        )
        cached = {row["id"]: row["embedding"] async for row in result}
    for doc in docs:
        vector = cached.get(doc["id"])
        doc["embedding"] = (
            vector if vector is not None else await embeddings.embed_document(doc["text"])
        )
    async with driver.session(database=database) as graph, await graph.begin_transaction() as tx:
        await tx.run(
            "MERGE (p:Patient {id:$patient_id}) SET p.display_name=$name, p.external_ref=$ref, "
            "p.projection='agentic_health', p._summary_lock=coalesce(p._summary_lock,0)+1 "
            "MERGE (e:Episode {id:$episode_id}) SET e.status=$status, "
            "e.projection='agentic_health' "
            "MERGE (p)-[:HAS_EPISODE]->(e)",
            patient_id=str(patient.id),
            episode_id=str(episode.id),
            name=patient.display_name,
            ref=patient.external_ref,
            status=episode.status,
        )
        await tx.run(
            "UNWIND $keys AS key MATCH (s:SearchSummary {document_key:key}) SET s.active=false",
            keys=[doc["document_key"] for doc in docs],
        )
        await tx.run(
            "UNWIND $docs AS doc MERGE (s:SearchSummary {id:doc.id}) SET s += doc "
            "WITH s MATCH (p:Patient {id:s.patient_id}) "
            "FOREACH (_ IN CASE WHEN s.kind='patient' THEN [1] ELSE [] END | "
            "MERGE (p)-[:HAS_SEARCH_SUMMARY]->(s))",
            docs=docs,
        )
        await tx.run(
            "MATCH (e:Episode {id:$episode_id}), (s:SearchSummary {id:$summary_id}) "
            "MERGE (e)-[:HAS_SEARCH_SUMMARY]->(s)",
            episode_id=str(episode.id),
            summary_id=docs[0]["id"],
        )
        await tx.commit()
    return {
        "patient_id": str(patient.id),
        "episode_id": str(episode.id),
        "summary_ids": [doc["id"] for doc in docs],
        "source_count": len(set(episode_sources)),
        "truncated": truncated,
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
    observation_filter: ObservationSearchFilter | None = None,
    occurred_from: datetime | None = None,
    as_of: datetime | None = None,
    known_by: datetime | None = None,
) -> ClinicianSearchResponse:
    terms = _search_terms(query)
    lexical_matches = []
    # shortcut: bounded name prefilter may miss fuzzy matches; expand after retrieval evaluation.
    identity_filters = []
    for term in terms:
        for fragment in {term[:2], term[-2:]}:
            identity_filters.append(
                func.lower(Patient.display_name).contains(fragment, autoescape=True)
            )
        identity_filters.append(func.lower(Patient.external_ref).contains(term, autoescape=True))
    candidate_rows = (
        list(
            await session.scalars(
                select(Patient).where(or_(*identity_filters)).order_by(Patient.id).limit(101)
            )
        )
        if identity_filters
        else []
    )
    identity_truncated = len(candidate_rows) > 100
    all_patients = candidate_rows[:100]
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
            identity_terms.update(
                word
                for word in query_words
                if word in exact_names
                or any(SequenceMatcher(None, name, word).ratio() >= 0.82 for name in fuzzy_names)
            )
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
        word
        for word in _search_terms(semantic_query)
        if word not in identity_terms and (not lexical_matches or word not in generic_name_words)
    )
    semantic_query = " ".join(semantic_query.split())
    vector = await embeddings.embed_query(semantic_query) if semantic_query else None
    candidates: dict[tuple[str, str], dict] = {}
    async with driver.session(database=database) as graph:
        vector_rows = []
        fulltext_rows = []
        if vector is not None:
            vector_result = await graph.run(
                "MATCH (node:SearchSummary) "
                "SEARCH node IN (VECTOR INDEX search_summary_embedding "
                "FOR $embedding WHERE node.projection='agentic_health' AND node.active=true "
                "LIMIT $search_limit) SCORE AS score "
                "RETURN node.kind AS kind,node.patient_id AS patient_id,"
                "node.episode_id AS episode_id, "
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
                "RETURN node.patient_id AS patient_id,"
                "node.episode_id AS episode_id, "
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

    lexical_episodes = (
        list(
            await session.scalars(
                select(Episode)
                .where(Episode.patient_id.in_([patient.id for patient in lexical_matches]))
                .order_by(Episode.opened_at.desc(), Episode.id)
                .limit(201)
            )
        )
        if lexical_matches
        else []
    )
    for episode in lexical_episodes[:200]:
        key = (str(episode.patient_id), str(episode.id))
        entry = candidates.setdefault(
            key,
            {
                "text": "",
                "sources": [],
                "generated_at": None,
                "score": 0.0,
                "reasons": [],
            },
        )
        entry["score"] += 0.05
        entry["reasons"].append("patient name or identifier match")

    structured = (
        observation_filter is not None
        or occurred_from is not None
        or as_of is not None
        or known_by is not None
    )
    structured_truncated = False
    if structured:
        statement = select(Episode).order_by(Episode.id).limit(501)
        if lexical_matches:
            statement = statement.where(Episode.patient_id.in_([p.id for p in lexical_matches]))
        structured_rows = list(await session.scalars(statement))
        structured_truncated = len(structured_rows) > 500
        for episode in structured_rows[:500]:
            key = (str(episode.patient_id), str(episode.id))
            candidates.setdefault(
                key, dict(text="", sources=[], generated_at=None, score=0.0, reasons=[])
            )
            candidates[key]["score"] += 0.04
            candidates[key]["reasons"].append("structured evidence filter")

    valid_candidates = {}
    for key, value in candidates.items():
        try:
            UUID(key[0])
            UUID(key[1])
            [UUID(source) for source in value["sources"]]
        except (ValueError, TypeError, AttributeError):
            continue
        valid_candidates[key] = value
    candidates = valid_candidates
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
    for (patient_id, episode_id), item in sorted_items:
        patient = patients.get(patient_id)
        episode = episodes.get(episode_id)
        if lexical_matches and patient_id not in {str(p.id) for p in lexical_matches}:
            continue
        if patient is None or episode is None or str(episode.patient_id) != patient_id:
            continue
        pack = await get_episode_evidence_pack(session, None, database, episode.id, as_of, known_by)
        window_sources = [
            source
            for source in pack.sources
            if occurred_from is None
            or (source.occurred_at is not None and source.occurred_at >= occurred_from)
        ]
        if structured and not window_sources:
            continue
        # Rank scores are not confidence; narrative hits require source overlap.
        narrative_terms = set(_search_terms(semantic_query)) - {
            "patient",
            "show",
            "find",
            "with",
            "the",
            "and",
            "in",
        }
        narrative_terms |= {"ringing" for term in narrative_terms if term == "tinnitus"}
        identity_hit = "patient name or identifier match" in item["reasons"]
        words = set(_search_terms(json.dumps([source.content for source in window_sources])))
        if not identity_hit and not structured and not narrative_terms.intersection(words):
            continue
        if observation_filter is not None:
            matching = [
                source
                for source in pack.sources
                if source.source_type == "observation"
                and source.content.get("observation_type") == observation_filter.observation_type
                and source.content.get("unit") == observation_filter.unit
                and (
                    observation_filter.minimum is None
                    or source.content["value"] >= observation_filter.minimum
                )
                and (
                    observation_filter.maximum is None
                    or source.content["value"] <= observation_filter.maximum
                )
            ]
            if not matching:
                continue
        eligible_ids = {str(source.source_id) for source in pack.sources}
        if not structured and item["sources"] and not set(item["sources"]).issubset(eligible_ids):
            continue
        observation_values = {}
        for source in window_sources:
            if source.source_type == "observation" and source.occurred_at is not None:
                key = (
                    source.occurred_at,
                    source.content["observation_type"],
                    source.content["unit"],
                )
                observation_values.setdefault(key, set()).add(source.content["value"])
        results.append(
            SearchCandidate(
                patient_id=patient.id,
                display_name=patient.display_name,
                episode_id=episode.id,
                episode_status=episode.status,
                summary=_summary_from_sources(window_sources)
                or "No eligible source records are recorded yet.",
                evidence_truncated=pack.truncated,
                score=round(float(item["score"]), 5),
                match_reasons=list(dict.fromkeys(item["reasons"])),
                source_ids=[source.source_id for source in window_sources],
                summary_generated_at=datetime.now(UTC),
                index_generated_at=datetime.fromisoformat(item["generated_at"])
                if item["generated_at"]
                else None,
                index_status=(
                    "missing"
                    if not item["generated_at"]
                    else "stale"
                    if any(
                        source.available_at > datetime.fromisoformat(item["generated_at"])
                        for source in pack.sources
                    )
                    else "current"
                ),
                evidence_count=len(window_sources),
                unknown_time_source_count=sum(
                    source.occurred_at is None for source in window_sources
                ),
                conflicting_observation_groups=sum(
                    len(values) > 1 for values in observation_values.values()
                ),
                window_start=min(
                    (source.occurred_at for source in window_sources if source.occurred_at),
                    default=None,
                ),
                window_end=max(
                    (source.occurred_at for source in window_sources if source.occurred_at),
                    default=None,
                ),
                warnings=pack.warnings
                + [
                    "Coverage counts describe available records, not completeness.",
                    "Conflicting reports are retained without inferred clinical resolution.",
                ],
            )
        )
        if len(results) >= max(limit, 2):
            break
    ambiguous = len({candidate.patient_id for candidate in results}) > 1
    return ClinicianSearchResponse(
        decision="ambiguous" if ambiguous else "matches" if results else "no_match",
        decision_reason="Multiple patients match; select an episode explicitly."
        if ambiguous
        else "Eligible source evidence matched."
        if results
        else "No eligible source evidence matched within the bounded retrieval pool.",
        retrieval_truncated=structured_truncated
        or any(result.evidence_truncated for result in results),
        query=query,
        candidates=results[:limit],
        identity_candidates_truncated=identity_truncated or len(lexical_episodes) > 200,
        semantic_index_status="ready" if vector_rows or fulltext_rows else "empty",
    )


async def get_episode_evidence_pack(
    session: AsyncSession,
    driver: AsyncDriver | None,
    database: str,
    episode_id: UUID,
    as_of: datetime | None = None,
    known_by: datetime | None = None,
) -> EpisodeEvidencePack:
    now = datetime.now(UTC)
    as_of, known_by = as_of or now, known_by or now
    if any(value.tzinfo is None or value.utcoffset() is None for value in (as_of, known_by)):
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "as_of and known_by timestamps must include a timezone offset.",
            422,
        )
    episode = await session.get(Episode, episode_id)
    if episode is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    limit = 500
    sources: list[EvidenceSource] = []
    reports = list(
        await session.scalars(
            select(PatientReport)
            .where(
                PatientReport.episode_id == episode_id,
                PatientReport.reported_at <= known_by,
                or_(
                    PatientReport.happened_at.is_(None) & PatientReport.happened_on.is_(None),
                    PatientReport.happened_at <= as_of,
                    PatientReport.happened_on <= as_of.date(),
                ),
            )
            .order_by(PatientReport.reported_at.desc(), PatientReport.id)
            .limit(limit + 1)
        )
    )
    truncated = len(reports) > limit
    start_ids = [str(row.id) for row in reports if row.report_type == "treatment_start"]
    prior_id = PatientReport.details["supersedes_report_id"].astext
    superseded = (
        set(
            await session.scalars(
                select(prior_id).where(
                    PatientReport.episode_id == episode_id,
                    PatientReport.reported_at <= known_by,
                    PatientReport.report_type == "treatment_start",
                    prior_id.in_(start_ids),
                )
            )
        )
        if start_ids
        else set()
    )
    for report in reports[:limit]:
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
                    "superseded": str(report.id) in superseded,
                    "time_precision": report.time_precision,
                    "happened_on": report.happened_on.isoformat() if report.happened_on else None,
                    "happened_offset_minutes": report.happened_offset_minutes,
                },
            )
        )
    # Filter occurrence time after reconstruction: a correction may move it across as_of.
    observations = list(
        await session.scalars(
            select(Observation)
            .where(Observation.episode_id == episode_id, Observation.received_at <= known_by)
            .order_by(Observation.received_at.desc(), Observation.id)
            .limit(limit + 1)
        )
    )
    truncated |= len(observations) > limit
    rows = observations[:limit]
    ranked_corrections = (
        select(
            ObservationCorrection,
            func.row_number()
            .over(
                partition_by=ObservationCorrection.observation_id,
                order_by=(ObservationCorrection.corrected_at, ObservationCorrection.id),
            )
            .label("revision_rank"),
        )
        .where(
            ObservationCorrection.observation_id.in_([row.id for row in rows]),
            ObservationCorrection.corrected_at > known_by,
        )
        .subquery()
    )
    revision = aliased(ObservationCorrection, ranked_corrections)
    corrections = (
        list(await session.scalars(select(revision).where(ranked_corrections.c.revision_rank == 1)))
        if rows
        else []
    )
    available_revisions = (
        dict(
            (row[0], row[1])
            for row in await session.execute(
                select(
                    ObservationCorrection.observation_id,
                    func.max(ObservationCorrection.corrected_at),
                )
                .where(
                    ObservationCorrection.observation_id.in_([row.id for row in rows]),
                    ObservationCorrection.corrected_at <= known_by,
                )
                .group_by(ObservationCorrection.observation_id)
            )
        )
        if rows
        else {}
    )
    prior = {}
    for correction in corrections:
        prior.setdefault(correction.observation_id, correction.previous)
    for observation in rows:
        original = prior.get(observation.id)
        occurred_at = (
            datetime.fromisoformat(original["observed_at"]) if original else observation.observed_at
        )
        if occurred_at > as_of:
            continue
        content = {"observation_type": observation.observation_type, "source": observation.source}
        for field in ("value", "unit", "quality_flags", "time_precision"):
            content[field] = original[field] if original else getattr(observation, field)
        sources.append(
            EvidenceSource(
                source_type="observation",
                source_id=observation.id,
                occurred_at=occurred_at,
                available_at=available_revisions.get(observation.id, observation.received_at),
                content=content,
            )
        )
    plans = list(
        await session.scalars(
            select(CarePlanVersion)
            .join(CarePlan, CarePlan.id == CarePlanVersion.care_plan_id)
            .where(
                CarePlan.episode_id == episode_id,
                CarePlanVersion.status.in_(("approved", "superseded")),
                CarePlanVersion.effective_at <= as_of,
                CarePlanVersion.approved_at <= known_by,
            )
            .order_by(CarePlanVersion.effective_at.desc(), CarePlanVersion.id)
            .limit(limit + 1)
        )
    )
    truncated |= len(plans) > limit
    active_plans = set()
    for plan in plans[:limit]:
        active = plan.care_plan_id not in active_plans
        active_plans.add(plan.care_plan_id)
        sources.append(
            EvidenceSource(
                source_type="plan_version",
                source_id=plan.id,
                occurred_at=plan.effective_at,
                available_at=plan.approved_at,
                content={
                    "care_plan_id": str(plan.care_plan_id),
                    "version": plan.version_number,
                    "title": plan.title,
                    "status": "approved" if active else "superseded",
                    "content": plan.content,
                },
            )
        )
    sources.sort(
        key=lambda item: (
            item.occurred_at or item.available_at,
            item.available_at,
            str(item.source_id),
        )
    )
    warnings = (
        ["Evidence is truncated; older eligible records may be omitted."] if truncated else []
    )
    return EpisodeEvidencePack(
        episode_id=episode_id,
        patient_id=episode.patient_id,
        as_of=as_of,
        known_by=known_by,
        summary=_summary_from_sources(sources),
        sources=sources,
        truncated=truncated,
        source_limit_per_type=limit,
        warnings=warnings,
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
    else:
        answer = (
            "No eligible source record matched the question; "
            "there is insufficient evidence to answer."
        )
    return EpisodeQuestionResponse(
        question=question,
        answer=answer,
        citations=citations,
        truncated=pack.truncated,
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
    active_plans = [
        {
            "id": str(source.source_id),
            "version": source.content["version"],
            "title": source.content["title"],
        }
        for source in pack.sources
        if source.source_type == "plan_version" and source.content["status"] == "approved"
    ]
    warnings = list(pack.warnings)
    cases = []
    cases_truncated = False
    if as_of is not None or known_by is not None:
        warnings.append("Historical workflow case state is unavailable; current cases are omitted.")
    else:
        rows = list(
            await session.scalars(
                select(WorkflowCase)
                .where(
                    WorkflowCase.episode_id == episode_id,
                    WorkflowCase.status.not_in(("resolved", "failed")),
                )
                .order_by(WorkflowCase.created_at, WorkflowCase.id)
                .limit(501)
            )
        )
        cases_truncated = len(rows) > 500
        if cases_truncated:
            warnings.append("Open cases are truncated to 500 entries.")
        cases = [
            {
                "id": str(case.id),
                "case_type": case.case_type,
                "status": case.status,
                "reason": case.reason,
            }
            for case in rows[:500]
        ]
    return EpisodePreVisitBrief(
        episode_id=episode_id,
        patient_id=pack.patient_id,
        as_of=pack.as_of,
        known_by=pack.known_by,
        summary=pack.summary,
        active_plan_versions=active_plans,
        open_cases=cases,
        evidence_source_count=len(pack.sources),
        source_ids=[source.source_id for source in pack.sources],
        truncated=pack.truncated or cases_truncated,
        warnings=warnings,
    )
