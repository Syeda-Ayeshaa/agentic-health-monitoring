# Phase 4 ? Prescription intake and review

> Historical verification evidence for the dated scope below. Current status, remaining work,
> and phase numbering are maintained only in [the project tracker](../tracker.md).

Date: 2026-11-29 (Asia/Calcutta)
Status: VERIFIED for localhost and fictional data.

## Implementation

- Replaced the shared NVIDIA model client with LangChain `ChatGoogleGenerativeAI`, configured as `gemini-3.5-flash-lite` using `GEMINI_API_KEY`. LangChain agents and prescription extraction share the lifespan-managed client.
- Added `langchain-google-genai` and removed the NVIDIA runtime integration. The dependency lock snapshot was refreshed.
- Added `scripts.check_llm`, which checks a synthetic Gemini completion and one harmless LangChain tool invocation. Both passed.
- Added PDF/JPEG/PNG/WebP upload validation (size, MIME, file signature, PDF parse and page count). Source files are stored under `var/prescriptions/`; PostgreSQL stores source metadata, hash, model/prompt version and extraction output.
- Text PDFs are parsed page-by-page; scanned PDFs are rasterized for multimodal extraction. Document content is untrusted input; the prompt forbids inference and approval.
- Gemini rejected the large nested constrained-output JSON schema. The adapter now requests JSON and validates the response locally against strict Pydantic models. It normalizes Gemini grounded-value shapes and discards any populated clinical field lacking both a supporting quote and page anchor.
- Upload creates a Phase 3 care-plan version-1 draft only. It cannot approve or activate the plan. Phase 3 read/edit APIs support review and correction.

## Routes

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/v1/episodes/{episode_id}/prescription-documents` | Upload and synchronously extract; create an unapproved draft. |
| GET | `/api/v1/prescription-documents/{document_id}/content` | Retrieve original source. |
| GET/PATCH | `/api/v1/care-plans/{care_plan_id}` | Read/correct draft through Phase 3. |

## End-to-end evidence

A synthetic fictional PDF was submitted through FastAPI with the configured PostgreSQL database and live Gemini 3.5 Flash-Lite. Patient and episode creation returned 201. Upload returned 201, extracting one fictional medication and a `5 mg` strength anchored to a source quote/page. The plan was persisted as `draft` with `approval_required: true`. Original source retrieval returned 200 and began with the PDF signature; a subsequent care-plan read returned 200 and still showed `draft`. No real patient data was sent.

A separate synthetic Gemini completion and LangChain tool-agent request passed with exactly one tool call. A blank-image upload also produced an unresolved draft. A pre-existing listener on port 8016 could not be identified; its test results are excluded.

## Checks

- `pytest -q`: 22 passed.
- `ruff check .`: passed.
- `ruff format --check .`: passed.
- `pip check`: passed after refreshing editable project metadata.
- `alembic current`: `7a4e91d3c6b2 (head)`.
- `alembic check`: no new upgrade operations.

## Boundaries

Extraction currently runs synchronously in the upload request. Persisted async extraction jobs, retry/lease recovery, and a shared worker are deferred to Phase 7; they are not represented as implemented. The live accuracy smoke test uses synthetic data and is not clinical validation. The broader blurred/conflicting/incomplete/multipage/injection fixture matrix is still future work. No authentication or consent API exists by user direction; use localhost and fictional data only.

## Gemini connectivity and PDF payload verification (2026-11-30)

Retested the shared Gemini client with a synthetic text-only request and the LangChain tool-agent check. Both passed for gemini-3.5-flash-lite; the agent executed exactly one harmless local tool. The first sandboxed request was blocked at the TCP connection stage (ClientConnectorError); a retry with outbound network access succeeded. No API key, PDF, or patient data was included in the connectivity prompt.

Added regression tests that capture the provider payload. Text PDFs are parsed locally and only extracted per-page text is sent. Scanned PDF pages are rendered locally and sent as individual PNG image parts; the original PDF bytes and `application/pdf` payload are not sent. The test exposed and fixed a page-detection bug where the generated [Page N] label made a blank scanned page appear to contain text. Verification: prescription tests 9 passed; full regression suite 34 passed; Ruff, format, and pip check passed.
