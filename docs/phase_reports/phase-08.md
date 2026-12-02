# Phase 8 — Hybrid patient/episode discovery, semantic RAG, and evidence summaries

> Historical verification evidence for the dated scope below. Current status, remaining work,
> and phase numbering are maintained only in [the project tracker](../tracker.md).

Date: 2026-11-30 (Asia/Calcutta)  
Status: IN_PROGRESS — core API and real local database flow verified; full retrieval/safety evaluation remains.

## Implemented

- Added a shared CPU FastEmbed client using `sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions, lazy model initialization, and local ignored cache at `var/embeddings/`.
- Added Neo4j vector and full-text indexes using the installed server's Cypher `SEARCH` syntax. Patient and episode summaries are projected as source-linked `SearchSummary` nodes and linked to the existing patient/episode graph records.
- Summaries are deterministic, source-derived text assembled from approved care-plan versions, patient reports, and observation aggregates. Patient display names and external references are redacted from text before embedding; names/IDs resolve through lexical database lookups. Summary source IDs refer to authoritative PostgreSQL rows.
- Connected summary refresh to the existing durable graph outbox worker, and added an explicit refresh endpoint for repair/reconciliation.
- Added hybrid semantic/vector and full-text episode discovery, exact/typo-tolerant lexical patient name and identifier matching, time-aware PostgreSQL evidence packs, deterministic source-cited episode question responses, and pre-visit briefs.

## APIs

- `POST /api/v1/clinician/search`
- `POST /api/v1/episodes/{episode_id}/search-summary/refresh`
- `GET /api/v1/episodes/{episode_id}/evidence-pack?as_of=...&known_by=...`
- `POST /api/v1/episodes/{episode_id}/questions`
- `GET /api/v1/episodes/{episode_id}/pre-visit-brief`

## Live verification

Used local PostgreSQL and Neo4j with fictional test records only. Uvicorn was started with the repository's Windows selector-loop factory. Readiness returned PostgreSQL `ok` and Neo4j `ok`. The actual API/worker flow:

1. Created a fictional patient and episode through the API and recorded a fictional symptom/barrier report.
2. Ran the durable worker; it projected the graph and refreshed the summary/embedding.
3. Searched a paraphrased symptom query. The matching episode was returned with its source report ID.
4. Queried a misspelled patient name; the intended patient was returned with a lexical identity-match reason.
5. Called the explicit summary refresh endpoint; it completed with one linked source.
6. Asked an episode question; the response quoted the report and cited its persisted source UUID. Evidence pack and pre-visit brief returned the same source.
7. Applied an earlier `as_of` and `known_by` cutoff; the report was excluded because it had not yet occurred/been recorded. A timestamp without a timezone offset returned `VALIDATION_ERROR`.

The 34-test suite passed. Ruff, Ruff format check, `pip check`, and `alembic current` passed; database head is `c4a9e71d3f20`. No migration was required. The temporary API server was stopped after testing.

## Remaining acceptance work

- Create a labeled multi-patient/multi-episode retrieval fixture and compute Recall@k/MRR against a lexical baseline.
- Exercise ambiguous and no-match searches; delayed/corrected evidence; duplicate refresh; stale index rebuild/recovery; embedding failure/retry; and outage handling.
- Add explicit prompt-injection and cross-episode isolation tests, including adversarial text in source reports.
- Improve generated summary metadata for time window, coverage, stale status, missing evidence, and conflicts; currently summaries are deterministic source-derived prose and do not make every planned freshness/gap/conflict explicit.
- Validate sources before returning evidence/answer content and test the full planned retrieval evaluation matrix before advancing to Phase 9.

The question endpoint does not use Gemini and does not provide clinical interpretation. It ranks source records by bounded lexical/synonym overlap, returns their stored content, and includes source IDs. The semantic summary is a retrieval aid, not a clinical conclusion. Use localhost and fictional data only; population search is not ready for real patient records without identity/consent/access controls.

## Repeatable checks

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m alembic current
```

For Windows live API tests, use the project launch command documented in `README.md` (selector loop required for psycopg async checkpointing), run `scripts.run_worker --once` after creating the fictional source event, then call the routes above.
