# Research notes: patient digital twin and agentic follow-up

Researched: 2026-11-28 (Asia/Calcutta). Scope: architecture and evaluation planning, not implementation.
The project requirements come from [project_idea.md](project_idea.md). Recommendations below are design proposals, not implemented capabilities or established clinical validation.

## 1. Dataset feasibility and important limitations

The MetaboNet paper reports 3,135 subjects and 1,228 overlapping CGM/insulin patient-years overall; the earlier paper table/research note records 1,895 subjects and 867.4 years for a public-subset scope. The official MetaboNet about page now describes a public tier of 1,500 patient-years. Treat these as release/scope-specific aggregates, not our eligible training sample; reconcile against a versioned manifest before planning. The current data page describes five-minute rows and fields including CGM, insulin/basal/bolus and carbs, but feature availability varies by study. The site requires an account to access the data, and its data-dictionary page did not expose readable content in the current check. Exact units, timestamp semantics, zero-versus-missing behavior, and consecutive-week coverage remain unverified until an authorized sample is available. The paper benchmarks glucose prediction; it does not validate our proposed weekly CatBoost model or the complete care workflow.

No archive was downloaded, inspected, or licensed. Verify the exact release, full dictionary, access terms, and checksums before using it. The official Jaeb Loop download additionally requires user details and affirmative agreement to the displayed terms.

The official [Loop](https://public.jaeb.org/dataset/560), [IOBP2](https://public.jaeb.org/dataset/579), and [DCLP3](https://public.jaeb.org/dataset/573) download pages require identifying information, acceptance of terms, and attribution. Do not equate public availability with unrestricted redistribution. Any required acceptance must be handled explicitly when acquiring data.

**Implication:** begin with a feasibility audit, use fictional episodes for workflow tests, and reserve research measurements for forecasting evaluation. Verify that any proposed external cohort has no overlapping participants with development data. Feature availability and sufficient consecutive weeks are release gates.

## 2. CGM summaries and labels

The [international CGM consensus](https://pubmed.ncbi.nlm.nih.gov/31177185/) and [NIDDK explanation](https://www.niddk.nih.gov/health-information/professionals/diabetes-discoveries-practice/clinical-targets-for-continuous-glucose-monitoring-data.) describe standardized CGM metrics and the commonly used 70–180 mg/dL range. The consensus describes 14 days and approximately 70% active data for interpreting representative clinical CGM summaries. That does not automatically validate a seven-day prediction target or an individual clinical review threshold.

**Recommendation:** use a versioned research range for evaluation, while individual care-plan goals remain clinician specified. Define next-week TIR as the fraction of valid, equally spaced slots in range, and publish coverage separately. For irregular observations, agree on bounded time weighting; never bridge long gaps as though measured. Determine weekly eligibility in the data audit. Do not count imputed future glucose as ground truth. Do not interpret a before/after difference as a medication effect.

## 3. Durable agents and side effects

[LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) and [checkpointers](https://docs.langchain.com/oss/python/langgraph/checkpointers) support persisted threads and recoverable graph state. [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) allow workflows to wait for external input. They do not supply the application's authentication, clinical authorization, timer service, or booking transaction semantics.

[LangGraph fault tolerance](https://docs.langchain.com/oss/python/langgraph/fault-tolerance) explicitly distinguishes retryable node execution from exactly-once external effects. Persist a stable operation identity before sending or booking. A timeout after a provider call can mean the operation succeeded but its acknowledgment was lost; reconcile with the provider instead of assuming failure.

**Recommendation:** one durable case thread, typed evidence references, a PostgreSQL-backed checkpointer, and a separate persisted job/outbox worker. Use deterministic authorization and transition rules around the three agent roles. Recheck consent, plan version, and action approval immediately before side effects. Test process death and duplicate replies, not only successful graph runs.

## 4. Trust boundaries and clinical record semantics

[LangChain structured output](https://docs.langchain.com/oss/python/langchain/structured-output) supports schema-constrained responses and validation. Schema validity does not establish that a medication field or patient interpretation is correct. Require source anchors and clinician review; document content and patient text cannot grant tool permissions.

[FHIR MedicationRequest](https://hl7.org/fhir/R4/medicationrequest.html) distinguishes medication orders from statements of use; [FHIR Provenance](https://hl7.org/fhir/R4/provenance.html) describes the origin of records. [FHIR Appointment](https://hl7.org/fhir/R4/appointment.html) provides booking semantics. These are useful mapping references; we are not claiming FHIR conformance or building a FHIR server in the first release.

**Recommendation:** preserve ordered, patient-reported, device-recorded, predicted, and clinician-approved facts as separate types. Track who asserted each fact, event time, arrival time, validity period, corrections, and source. Keep clinical review completion separate from appointment attendance.

## 5. Database consistency and access

[PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) can restrict rows, but privileged roles and table owners need special consideration. [OWASP API Security](https://api-security.owasp.org/editions/2023/en/0x11-t10/) highlights object-level authorization risks. Patient IDs supplied in a URL are not authorization.

[Neo4j transaction guidance](https://neo4j.com/docs/python-manual/current/transactions/) explains managed transactions and retries. A transaction inside one database does not make simultaneous writes to PostgreSQL and Neo4j atomic.

**Recommendation:** commit domain changes and outbox events in PostgreSQL together. A worker updates Neo4j idempotently using stable IDs, uniqueness constraints, and aggregate versions. Track projection lag and support rebuild/reconciliation. Keep raw CGM arrays in PostgreSQL, not as a node for each reading. Authorize graph queries through application services; do not expose arbitrary model-generated Cypher.

## 6. Forecasting methodology

The [TCN paper](https://arxiv.org/abs/1803.01271) supports temporal convolution as a sequence-modeling approach; it does not establish clinical performance for our task. Implement causal convolutions and a receptive field covering the chosen history. Train and evaluate the two horizons separately as well as jointly.

[CatBoost tuning](https://catboost.ai/docs/en/concepts/parameter-tuning), [missing values](https://catboost.ai/docs/en/concepts/algorithm-missing-values-processing), and its [categorical-value FAQ](https://catboost.ai/docs/en/concepts/faq) inform preprocessing and validation. Use stable string categories, an explicit missing-category token, and the same transformations in training and serving. Numeric missingness and categorical missingness need different handling.

[TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) provides chronological splitting with a gap; it does not automatically prevent the same patient entering both development and evaluation. [PyTorch reproducibility guidance](https://github.com/pytorch/pytorch/blob/main/docs/source/notes/randomness.md) describes random seeds and deterministic settings, with platform limitations.

**Recommendation:** patient-grouped development/validation/test partitions, chronological windows, and an untouched study holdout where feasible. Remove windows crossing partition boundaries. Use patient-level bootstrap confidence intervals, evaluate 30/60-minute errors separately, compare simple baselines on identical eligible windows, and report exclusions and coverage. Avoid random row splitting and information arriving after the prediction cutoff. Pre-register promotion criteria before looking at final test results. There is no guaranteed TCN or CatBoost improvement.

## 7. Observability

[Prometheus instrumentation](https://prometheus.io/docs/practices/instrumentation/) covers metrics and warns against excessive label cardinality. [Loki](https://grafana.com/docs/loki/latest/get-started/overview/) stores and queries logs; [Grafana Alloy](https://grafana.com/docs/alloy/latest/introduction/) can collect and forward telemetry.

**Recommendation:** Prometheus for metrics, Alloy to ship JSON logs into Loki, Grafana for viewing both. Never use patient, episode, message, or request IDs as metric labels. Protect clinical audit events separately from operational logs. Add queue delay, overdue work, projection lag, provider errors, model abstentions, and prediction latency incrementally. Operational alert delivery and clinical escalation are separate workflows.

## 8. Explicitly unresolved

- Exact dataset releases, licenses, participant overlaps, usable weeks, and categorical feature coverage.
- Existing telehealth identity, appointment, laboratory, consent, and notification API contracts.
- Provider choice is now NVIDIA's hosted Mistral model (user decision after this research); supported prescription file workflows, source-localization capability, and data handling terms still need verification. Text/tool connection evidence is in [the migration report](phase_reports/nvidia-client-migration.md).
- Clinician-approved review thresholds, timing, question templates, and response expectations.
- Target jurisdiction, deployment policies, retention, and whether a supervised clinical pilot is intended.
- Research compute budget and model promotion thresholds. No training or clinical outcome claims exist yet.
