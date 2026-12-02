# Patient digital twin and agentic treatment follow-up

**Project specification**

This document describes the intended product. Implementation status, remaining work,
and acceptance gates are maintained only in [tracker.md](tracker.md). References to
the existing telehealth app describe integration context; its source is not in this repository.

The existing telehealth app already connects patients and clinicians through consultations, prescriptions, health records, and appointments. This project extends care into the days and weeks between those appointments. It links the clinician’s approved plan to what the patient reports, what devices record, what two predictive models estimate, and what the care team does next.

The central question is **“Since the patient actually started the treatment, what changed, how reliable is the evidence, and which next step is still outstanding?”** The service keeps the patient’s account, measurements, and the care team’s decisions together across visits. The patient gets reminders, relevant questions, and help with approved follow-up. The clinician gets one case with the evidence and any unresolved issues.

The first modelled pathway is **type 1 diabetes with continuous glucose monitoring (CGM) and recorded insulin delivery**. The two models use CGM as their glucose source. A connected watch, ring, or band may provide additional context such as sleep, activity, and resting heart rate. The care-plan and follow-up features also work for patients without a connected device. A blood-pressure episode can be used to demonstrate the general workflow, while the first quantitative model evaluation uses CGM data.

## 1. What the project delivers

| Area | Agreed feature |
|---|---|
| **Prescription and plan** | Multimodal GenAI reads uploaded prescriptions into a draft. Doctor-entered orders follow the same plan lifecycle. A clinician verifies instructions and approves the plan that drives reminders and follow-ups. |
| **Digital twin and GraphDB** | Neo4j stores the connected patient record across consultations, medications, treatment episodes, evidence, and outcomes. The service maintains a current episode view as information changes. |
| **Between-visit monitoring** | Collect consented device observations and patient reports, compare eligible pre- and during-treatment measurements, and run a short-term TCN forecast and a weekly CatBoost forecast. |
| **Agentic follow-up** | Three agents investigate evidence, ask the patient a targeted question, and coordinate a clinician-approved next step. Cases stay connected across messages, appointments, and reviews. |
| **Care-plan recovery** | Recover from delayed prerequisites, missed visits, and canceled slots. Offer feasible alternatives, obtain confirmation, and track whether the patient attended and the result was reviewed. |

The existing app continues to own the consultation, identities, and appointment calendar. The project owns the **between-visit episode**, its linked evidence, and the coordination record. Clinicians approve treatment instructions, monitoring policy, clinical reviews, and next steps. Patients decide what to share and confirm proposed booking changes. The models estimate glucose outcomes, and agents collect context and carry out permitted workflow actions.

## 2. The complete flow in twelve steps

| Step | Feature | What it produces |
|---|---|---|
| **1** | Consultation intake | A consultation linked to the right patient, care team, previous plan, and outstanding work. |
| **2** | Prescription intake | A doctor-entered order or a source-linked extraction draft with ambiguities visible. |
| **3** | Plan approval and versioning | An approved plan, a treatment episode, monitoring objectives, and permitted schedules. |
| **4** | Consent and device data | Timestamped, source-labelled CGM and insulin observations plus optional supporting data. |
| **5** | Reminders and patient reports | An accurate history of reported starts, dose acknowledgments, symptoms, and barriers. |
| **6** | Digital twin update | A connected timeline and an up-to-date view of observed change and evidence quality. |
| **7** | Two model forecasts | A 30- and 60-minute glucose estimate and a separate next-week time-in-range estimate. |
| **8** | Evidence investigation and agentic check-in | A focused question, an updated evidence case, or continued monitoring. |
| **9** | Clinician review | A sourced review record with a clinician decision and an owner for any next task. |
| **10** | Care-plan recovery | Feasible appointment or follow-up options when an approved prerequisite or booking changes. |
| **11** | Confirmation and follow-through | Separate records of booking, attendance, report receipt, and clinical review. |
| **12** | Episode outcome and continuity | A closed or ongoing episode with its outcome, next plan, and remaining work visible at the next consultation. |

Steps **4–9 can repeat** over the course of one episode. A patient can report a symptom before a model produces a forecast. A clinician can request review while some evidence is still missing. The sequence describes how the work is connected even when events arrive in a different order.

### Step 1 — Consultation intake

The service associates the patient, treating clinician or team, and consultation with the longitudinal record. It brings forward the currently approved plan, relevant treatment episodes, and unresolved items such as a report awaiting review or a previous appointment that was missed.

At this point, the clinician can specify the treatment or change to follow, the outcome they want observed, when they expect to review it, and any tasks the patient should complete. An explicit requirement such as “review after the lab report is ready” becomes a dependency. A general suggestion and a required prerequisite have different consequences for scheduling.

### Step 2 — Prescription intake

Patients can provide a prescription photo or PDF. A hosted **multimodal GenAI API** reads the document and drafts the medication name, strength, unit, timing, duration, and explicitly written monitoring or follow-up instructions. The service keeps the source document and links important extracted fields to the wording or page they came from.

The draft marks which fields are unreadable, ambiguous, missing, or conflicting. For example, if a medicine is legible but its strength could be read two ways, the clinician sees both the uncertainty and the original evidence. The clinician can correct fields or ask the patient for a clearer document. Multiple pages remain part of the same prescription source. A doctor-entered order moves straight into the care-plan process with its recorded approval status and author.

### Step 3 — Clinician approval and plan history

The clinician verifies or corrects the plan and decides which parts can become active. The approved version records the intended treatment, approved reminders, what to monitor, and any explicitly required tests or reviews. An updated plan takes effect from its approved effective time. Previous plans and the evidence behind them remain available for historical review.

The service opens a **treatment episode**, which is the span of time and related evidence for a particular treatment start, change, or follow-up decision. One patient can have several episodes. If episodes overlap, the service keeps the relationships visible so the care team can interpret readings in context. Follow-up uses the active approved plan while historical cases retain the plan version that was relevant to their events.

### Step 4 — Consent, device connection, and incoming measurements

The patient chooses which supported sources to share. For the first research pathway, continuous glucose readings and documented insulin delivery provide the main time-series data. Documented meal events can add context. Watch or ring measurements are optional context when the integration actually supplies them.

For each observation, preserve **when it happened, when the service could see it, where it came from, and what it measured**. A reading from Monday that arrives on Wednesday belongs to Monday’s physiological timeline. A review completed on Tuesday still shows that the reading was unavailable at that time. When the device stops syncing, the episode displays how current the evidence is and which period is affected.

Start with authorized research replay and fictional patient episodes for the demonstration. Live device monitoring depends on confirmation of a supported source, its available signals and delivery delay, and patient consent.

### Step 5 — Reminders, start dates, dose events, and patient reports

Send reminders only when the approved plan contains the schedule and timing information needed. A revised schedule changes future reminders from the applicable effective time. Ambiguous instructions can remain open for clarification. A patient can acknowledge a reminder as *reported taken*, *reported missed*, or *unsure*, or leave it unanswered.

The service records the following as separate events:

| Event | What it establishes |
|---|---|
| **Order or approval date** | When a particular plan was prescribed or verified. |
| **Expected schedule** | When an instruction says treatment should occur. |
| **Actual start reported by patient** | The patient’s account of when they began. If approximate, preserve the uncertainty. |
| **Reported dose** | The patient’s report of a specific event. Keep the report source and timing. |
| **Recorded delivery** | The delivery event as reported by the connected device. Preserve that source and its original timestamp. |
| **Symptom or barrier report** | What the patient describes, when they say it happened, and what information may still be needed. |

The patient can report an issue independently of a reminder or check-in. The report keeps their original wording and can capture relevant facts such as symptom onset, recurrence, or a pharmacy delay. Delivery evidence, the patient’s account, and a planned reminder retain their own meaning even if they refer to the same period.

### Step 6 — Digital twin update and observed change

The twin combines the active plan with treatment timing, observations, patient reports, forecasts, and current case outcomes. It presents **what is current** and **what was known when an earlier decision was made**. New evidence revises the current interpretation and can leave the earlier assessment available for comparison.

- **Before treatment:** Describe the patient’s recent observed pattern and coverage ahead of the reported start or recorded change. Make sparse history and overlapping prior changes visible.
- **During treatment:** Show measured outcomes over time and relate them to reported or recorded events where the clinician has set a meaningful observation window. A trend can improve while a patient-reported symptom remains unresolved.
- **After documented stop:** Start a distinct observation period only when the clinician documents the stop and continued monitoring is part of the plan. Show which symptoms or measured patterns continued afterward where evidence is available.
- **When evidence is ambiguous:** Preserve the observation and its source. Mark conflicting start dates, incomplete coverage, device changes, and concurrent plan changes so reviewers know what is uncertain.

Comparing observations around a treatment event helps the clinician see timing and context. Establishing whether a medicine caused the change requires stronger evidence. The project therefore reports the observed trend, the data quality, and clinician judgment as distinct parts of the record.

### Step 7 — Generate and interpret the two forecasts

The TCN estimates glucose **30 and 60 minutes ahead** from a recent ordered sequence of measurements and relevant recorded events. CatBoost estimates **next week’s time in range** using a weekly summary of earlier data and patient or device context. The two forecasts have separate time horizons and can become available at different times.

Each forecast identifies the period it covers, how much usable data supports it, and when the estimate was generated. A corrected start date can change the treatment comparison, while a new sensor reading can change the short-term forecast. If data is stale or too sparse, the service gives a reason and marks the forecast unavailable. The patient can still report a symptom, and the care team can still review available evidence.

### Step 8 — Evidence investigation and adaptive check-ins

The Evidence Investigator starts from the event that needs context. It uses the correct patient record, current and relevant historical plan versions, source measurements, data coverage, and prior replies. It tries to identify the **one missing detail that would make the next step clearer**. It can suggest continued monitoring, a targeted check-in, or a review with the evidence already available.

The Patient Follow-up Agent uses the investigator’s finding to ask an approved, relevant question. It can clarify an answer, record an access barrier, and associate the reply with the appropriate episode. For example, “I started Thursday because I couldn’t get it on Monday” provides a timing correction and a pharmacy access issue. The case keeps both facts and the original response. A refusal, an unanswered message, or an opt-out has its own status.

The case can wait for a reply and continue on the same thread when information arrives. Related readings and replies can be grouped into one open review case. Clinician-set review rules can route a case directly when its available evidence warrants that action.

### Step 9 — Review case and clinician decision

The care team receives a review case that answers these questions:

1. **Why is this case open?** The triggering measurement pattern, direct patient report, unresolved task, or scheduled review.
2. **What was the plan?** Relevant approved revision, clinician-specified goal, and medication timing with its source.
3. **What was observed?** Measurements and their coverage, the patient’s exact words where useful, delays, conflicting data, and which information arrived late.
4. **What did the models estimate?** Outputs, horizons, and any reason an estimate is unavailable or out of date.
5. **What remains open?** The unanswered question, pending test, next decision, and care-team owner.

The clinician can record that review is complete, request more information, continue monitoring, or request a follow-up. If the clinician approves a new prescription or monitoring plan, it becomes a new version and remains connected to the earlier review.

### Step 10 — Care-plan recovery when something changes

The Care Coordination Agent handles logistics after the clinician decides what should happen. It looks at actual appointment options, the patient’s availability, the required clinician or specialty, the requested time window, and any agreed prerequisite. A delayed lab report affects the options when the clinician required it before the review.

Common triggers include a lab result that will arrive later than expected, a missed appointment, a newly unavailable slot, and a patient asking for a different time. The service identifies the specific blocker and presents an eligible option. If alternatives fall outside the permitted window or the dependency is unresolved, the care team gets a clear task describing what prevents booking.

### Step 11 — Confirmation and completion tracking

The patient sees an available option with enough information to decide. The original appointment stays booked while the replacement is being considered. When the patient accepts, the service checks that the option and plan are still valid. If the slot was taken or the plan changed, the service explains the conflict and offers valid options when available.

Record these milestones individually: **option offered, patient accepted, booking confirmed, appointment attended or missed, report received, clinician reviewed**. If the goal of a follow-up is a documented clinical review, a successful booking advances the case toward that outcome. A confirmation with uncertain external status remains pending until verified.

### Step 12 — Episode outcome and the next consultation

When the required action is confirmed, record what happened, the clinician’s assessment and decision, and any remaining tasks or new plan. Some cases close with documented review. Others remain open for continued monitoring or a new appointment. A patient can stop sharing a device source while an authorized, alternative follow-up path continues.

At the next consultation, the clinician can see the sequence from original plan through treatment start, measured trends, replies, decisions, and outcomes. Historical assessments show which facts were available at the time. The care team can trace why a previous action was taken even after the latest plan changes.


## 3. The Neo4j patient record and the digital twin

**Neo4j stores the connected, longitudinal patient record.** The record links the same patient across consultations and treatment episodes. The digital twin uses those links to assemble the current view, show how it changed, and retrieve the evidence behind a case. This captures the original idea of linking the patient to their medications, and extends it to the clinical context and what happened afterward.

| Record relationship | What it lets the care team or agent answer |
|---|---|
| **Patient → clinician and consultation** | Who owns the episode and which visit created the plan? |
| **Consultation → source prescription → approved plan version** | Where did the instruction come from and who confirmed it? |
| **Approved plan version → medication → treatment episode** | What was prescribed, which version applied, and which period is being monitored? |
| **Treatment episode → reported start or recorded delivery** | What timing came from the patient, and which event came from a device? |
| **Treatment episode → observations, reports, forecasts, and review cases** | Which readings and replies support a finding, and which facts were available when it was made? |
| **Review case → clinician decision → follow-up task or appointment** | Who asked for the next step and why? |
| **Appointment → required lab result → documented review** | Which prerequisite affected scheduling, and was the result ultimately reviewed? |
| **Treatment episode → outcome and successor plan** | What did the clinician conclude, what remains open, and what plan applies at the next visit? |

**The storage responsibilities are explicit.** Neo4j holds the patient relationships, relevant summary facts, and references to source evidence. Postgres holds detailed CGM and insulin streams and the operational state of active plans, reminders, case progress, and booking actions. Original documents remain in private file storage. The existing telehealth app owns patient identity, visits, and appointment availability. A link in Neo4j connects back to the exact evidence when the clinician needs to verify it.

For example, an agent should be able to answer **“Which prescription was active when Meera reported dizziness, what readings were available then, and what did her clinician do?”** The graph connects the report to the applicable plan version, observation period, original patient statement, and follow-up outcome. If a start date or reading is corrected later, the record can distinguish the updated episode from the earlier review.

### Two RAG features for clinician review

Retrieval-augmented generation (RAG) lets the service answer questions and assemble review briefs from the authorized patient record. Neo4j identifies the relevant patient, treatment episode, and prescription version. The service then retrieves the associated notes, prescription excerpts, patient replies, and decisions. Exact readings and forecasts come from their source records.

#### 1. Patient timeline Q&A

A clinician or the Evidence Investigator can ask questions such as **“What changed since the last consultation?”**, **“Which plan was active when Meera reported dizziness?”**, or **“What did we know when we decided to reschedule?”** Each factual claim links to its source, such as the approved prescription, the patient’s original reply, a reading, or the clinician’s review.

The answer respects the time in the question. A question about the current plan uses the latest approved version that is in effect. A historical question uses the version that applied at the relevant time. A question about what the clinician knew at an earlier review only uses information available by that review. A late-synced reading can appear in today’s timeline with its actual arrival time. If the record cannot establish an answer, the service identifies the missing or conflicting evidence.

#### 2. Evidence packs for clinician review

When a case opens, the service assembles a short, source-linked brief for Step 9. It brings together **why the case opened, the applicable care plan, the relevant observations and their coverage, the patient’s own words, any relevant forecast, and the questions or actions still outstanding**. It can also prepare a pre-visit brief for the next consultation using the latest case status and follow-up outcome.

For example, Meera’s review brief can show that her plan was approved on Monday, she reported starting Thursday, and she later reported dizziness. It links to the original reply and the readings that were available at the review. Forecasts are labelled as estimates, and a missing reading or unresolved start date is visible. The clinician uses the brief to review the evidence and record the next decision.


## 4. Data the service uses

| Data group | Examples | How it is used |
|---|---|---|
| **Patient and consultation context** | Existing patient and clinician identifiers, encounter, relevant plan history, and ownership. | Associate each observation and decision with the correct patient and care team. |
| **Prescription and plan data** | Document, structured order, medication, strength, units, schedule, duration, approved revision, monitoring goal, and follow-up dependencies. | Establish the active clinical context and drive approved reminders and tasks. |
| **CGM and insulin time series** | Glucose values, measurement times, recorded insulin events, and carbohydrate or meal events when present. | Supply the ordered inputs for the TCN and actual observations for forecast evaluation. |
| **Numerical summaries** | Recent average glucose, variability, recent time in range, measurement coverage, insulin totals, age, and diabetes duration where available. | Describe the patient and the previous week for the CatBoost model. |
| **Categorical context** | Recorded insulin delivery modality, device, pump or delivery algorithm where documented. | Represent relevant differences in how the patient’s observations were collected. |
| **Optional wearable context** | Sleep duration, activity, resting heart rate, device or source changes. | Explain changes between visits when these measurements exist. The initial glucose models are evaluated on the signals supported by their datasets. |
| **Patient communication** | Start date, dose acknowledgment, symptom details, access barriers, preferences, and consent choices. | Clarify what happened and whether the plan was feasible for this patient. |
| **Follow-up operations** | Lab order, expected report date, receipt, available slots, booking confirmation, attendance, and clinician acknowledgment. | Track operational dependencies and completion. |
| **Inferences and decisions** | Observed trend summaries, model forecasts, missing evidence, clinician decisions, and episode outcomes. | Preserve why the system followed up and which conclusions remain provisional. |

### What makes a measurement or report usable

- **Source:** Keep connected device readings, uploaded evidence, clinician input, and manual patient entries distinguishable. A plausible manual entry can be useful for review, with its provenance visible.
- **Timing:** Keep the measurement time separately from the time it first became available. A delayed upload can change today’s view of an earlier period.
- **Completeness:** Keep gaps, uncertain start dates, and unavailable meal or insulin information explicit. An absent log remains unknown. Device changes and low coverage can reduce the usefulness of a comparison.
- **Scope and consent:** Use the sources the patient has consented to share and the records the care team is authorized to access. Device revocation ends future collection from that connection. Handling of earlier information follows the agreed retention and care policy.
- **Corrections:** Preserve the source and timing of the corrected fact. A newer plan or corrected start date can supersede a previous assumption while preserving the history needed to explain earlier actions.

## 5. The two trainable models

### Model 1 — Temporal Convolutional Network for short-term glucose

**Question:** What CGM glucose values are likely **30 and 60 minutes ahead**, given the recent sequence available now?

**Inputs:** Recent ordered CGM readings, recorded insulin delivery, and meal or carbohydrate events where documented. The temporal model uses the ordering of events. A sequence where glucose is rising can carry different information from one where glucose has been stable, even if the latest measurement is the same.

**Learning target:** The actual later CGM readings at the two forecast horizons. In research evaluation, the model receives only information available at the forecast time. Later sensor values supply the answers used to measure error.

**Output and use:** Two glucose estimates in mg/dL with the forecast time and data-quality status. The twin shows them alongside the recent trajectory. An eligible forecast may prompt the investigator to check coverage and relevant context under the clinician’s approved review policy. A later CGM observation is recorded independently of the forecast. When recent data cannot support a useful forecast, the record identifies the gap.

**Evaluation:** Compare with the latest measured value and simple extrapolation of the recent trend. Measure absolute error at each horizon and check performance during falling readings, across patients, and across supported study settings. Include the share of eligible cases and the cases in which the model abstains. [MetaboNet-Bench evaluation reference](https://github.com/kmaps/metabonetbench-submission-kit)

### Model 2 — CatBoost for next-week time in range

**Question:** What percentage of next week’s valid CGM measurements is expected to fall within the defined glucose range?

**Inputs:** Numerical summaries from the recent week, such as mean glucose, variability, time in range, data coverage, and recorded insulin totals. It also uses documented patient and categorical context, such as insulin delivery modality, device, and age or diabetes duration where available.

**Learning target:** The measured share of the following week’s valid CGM observations that falls within the research range. Use a declared definition of the range and sufficient sensor coverage for a meaningful label. In this project the research measure uses the standard 70–180 mg/dL range. A clinical care plan can require individualized interpretation. [American Diabetes Association time-in-range reference](https://diabetes.org/about-diabetes/devices-technology/cgm-time-in-range)

**Output and use:** An expected percentage for the next week, with the preceding observed week’s time in range and coverage. A lower outlook can give the investigator a reason to look for an emerging data gap or relevant patient context. The forecast is interpreted as one piece of evidence in the review, ahead of the actual upcoming week.

**Evaluation:** Compare with using the last valid week’s observed time in range as the next week’s forecast. Measure error in percentage points and how much performance changes across people, devices, and data-coverage levels.

### How the AI pieces fit together

| Capability | Responsibility |
|---|---|
| **Hosted GenAI** | Draft prescription details from images or PDFs, interpret patient replies into sourced facts, and support the three agents’ reasoning and communication. |
| **TCN and CatBoost** | Produce the two quantitative forecasts from appropriate measured inputs. These are the two models the project trains and evaluates. |
| **Backend evidence rules** | Keep model outputs separate from observations, track data and forecast freshness, and apply clinician-approved action boundaries. |
| **Clinician and patient** | The clinician approves the care plan and clinical next steps. The patient can correct history, share context, choose what to share, and accept an available follow-up. |

## 6. Named datasets and what they establish

| Dataset | Scope and access | Project use |
|---|---|---|
| **MetaboNet public research subset** | The dataset paper reports **1,895 subjects and 867.4 patient-years** with overlapping CGM and insulin data in the public subset. The larger total includes controlled-access data. Access and source study terms apply. | Primary research source for both models. It provides aligned measurement and insulin histories, with supporting fields varying by study. [MetaboNet data](https://metabo-net.org/data) · [Dataset paper](https://arxiv.org/html/2601.11505v2) |
| **Loop Observational Study** | MetaboNet reports **845 processed subjects and 519 overlapping CGM and insulin patient-years** for this cohort. | Starting cohort for training and patient-held-out testing. [Loop study data](https://public.jaeb.org/dataset/560) · [Published counts](https://arxiv.org/html/2601.11505v2) |
| **IOBP2 and DCLP3** | The harmonized dataset paper reports **332 and 112 processed subjects**, respectively. | Use one as an independent study test when the model’s required fields are sufficiently available. Compare results across study settings and check for overlapping participants. [IOBP2](https://public.jaeb.org/dataset/579) · [DCLP3](https://public.jaeb.org/dataset/573) · [Published counts](https://arxiv.org/html/2601.11505v2) |
| **Fictional prescriptions and reviewed examples** | Synthetic example documents and approved redacted examples where available. | Assess whether GenAI extracts the right medication name, strength, units, schedule, and source evidence, and whether it marks unclear fields. |
| **Synthetic patient episodes** | Simulated consultations, plans, device streams, symptoms, replies, clinician decisions, and appointments. | Demonstrate the full case flow and test unusual cases, including events arriving in the wrong order. The earlier [BP replay kit](https://chatgpt.com/library?file_id=libfile_5a71ee3e05fc8191bd9163b8079c8593&account_id=personal) supplies workflow scenarios. Use separate CGM examples for the first modelled pathway. |
| **Clinician-reviewed pilot episodes** | Cases from the intended app population, when an approved pilot and appropriate data access are available. | Evaluate whether the reports are understandable, the questions are useful, and the review burden and follow-up outcomes justify live use. |

The published counts describe the available cohort. The number of eligible prediction examples depends on signal coverage, the required fields, and whether later measurements exist to score the prediction. Hold patients out before evaluation, then replay their eligible measurements in time order. Use the same target and time windows when comparing each model with its simple baseline.

## 7. How the agents work together on one case

| Agent | Typical starting context | Decisions it can make | Output to the next step |
|---|---|---|---|
| **Evidence Investigator** | A forecast change, scheduled review, patient report, missing measurement, or updated prescription. | Which facts to check, whether an apparent conflict can be explained by data timing, and which missing detail matters most. | A compact evidence summary, sources, unresolved questions, and a reason for the proposed next workflow step. |
| **Patient Follow-up Agent** | A reason to check in, the active approved plan, and recent replies or consent preferences. | Which relevant approved question to ask, whether a reply already answers it, and which reported facts or barriers to record. | The original response, the structured facts extracted from it, and the updated case status. |
| **Care Coordination Agent** | A clinician-approved next step, scheduling constraints, required tasks, and the patient’s preferences. | Which feasible appointment option to present and how to explain a blocker or conflict. | The offered option, any prerequisite, confirmation status, and the later booking or attendance outcome. |

A case can be **monitoring, waiting for the patient, waiting for clinician review, waiting for confirmation, tracking an agreed action, or resolved**. A scheduled reminder can run while the review case is still open. One case may return to investigation when a late reply changes the timeline. Its record keeps what triggered each question, who was responsible for the next decision, and what happened before it moved on.

The agents can retrieve relevant patient evidence and propose a question, case, or eligible booking option. Clinicians retain authority over clinical interpretation, medication changes, and permitted review rules. Booking requires patient confirmation. Model output alone does not authorize a change to the care plan or a device action.

## 8. Worked patient journey

**Before the consultation.** Meera already has readings from a connected CGM. She has agreed to share those readings, and the available earlier measurements give the twin a baseline. Some optional activity or meal data may be absent. The timeline marks which data sources are available.

**Day 0, approval.** During a video consultation, the clinician reviews a revised insulin plan and approves monitoring and a follow-up. In this scenario, they explicitly request that a lab report be ready before the review. The encounter, active plan version, and pending test become part of Meera’s Neo4j record. The reminder schedule follows the approved plan.

**After the consultation, observations start to accumulate.** The service receives CGM values and recorded insulin where available. The TCN publishes 30- and 60-minute forecasts at eligible checkpoints. One reading arrives late. It belongs to its original measurement period, and the record shows that it was unavailable to an earlier review. The case can continue if the available data is sufficient.

**The reported start date changes the interpretation.** Initially, the twin knows the approval date and lacks confirmation of when Meera started the revised plan. The investigator checks prior replies and identifies this as the most useful missing fact. The follow-up agent asks about her actual start date. Meera says the pharmacy did not have what she needed initially, that she started on Thursday, and that she later noticed dizziness.

**The episode revises its observed comparison.** The twin records Thursday as a patient-reported start and recomputes the appropriate descriptive before/during comparison where readings are available. It records the access barrier and dizziness separately. At the next eligible weekly checkpoint, CatBoost estimates next week’s time in range from the available recent measurements. The forecasts and the treatment comparison each retain their own basis and period.

**The clinician decides what to do.** The care team sees the original readings, the corrected treatment timing, model estimates with their coverage, and Meera’s words. The clinician can see an improved measured trend and an unresolved symptom in the same case. They request a video follow-up once the required lab result is ready.

**The lab is delayed.** The expected report date now falls after the planned review. The Care Coordination Agent checks that the lab was a required prerequisite and finds a feasible later slot. Meera accepts it. The old slot stays in place until the change is confirmed. The service records the new booking, attendance, report receipt, and review as separate facts.

**At the next consultation.** The clinician can trace the full episode from the original plan through the delayed start and patient report to the completed review. If a new plan is approved, it starts a new phase of care and remains linked to what led to the decision.


## 9. Exception cases the project should demonstrate

| Situation | Expected behavior |
|---|---|
| An uploaded prescription has an unclear strength, unit, or schedule | Keep the ambiguity open and attach the original evidence for clinician review. Generate reminders from confirmed instructions only. |
| A clinician edits the active plan | Future reminders follow the new approved version. Earlier observations and decisions retain their original plan context. |
| Prescription was issued earlier than treatment actually started | Ask for the reported start if needed. Update which observations fall before and during treatment and retain the earlier assessment. |
| Patient reports a symptom despite an improving measurement trend | Preserve both findings and route the symptom according to the approved review policy. |
| The patient has sparse readings, stops wearing the device, or changes devices | Make the missing period and source change visible. Withhold or expire affected forecasts when evidence is insufficient. |
| A reading is synced twice or arrives late | Count a duplicate once. Attach a late reading to its measured period and preserve earlier assessments made before it arrived. |
| Two treatments changed in the same period | Show the overlap and the observations. Let the clinician interpret the competing explanations. |
| An earlier model forecast becomes stale | Keep it in history with its original horizon and status. Use currently applicable evidence for new decisions. |
| The patient fails to answer a check-in or turns it off | Keep the open question visible, respect the patient’s preferences, and use any clinician-approved alternative review path. |
| The patient disconnects a wearable | End collection from that source, reflect the loss of coverage, and continue any care-plan tasks that can still be supported. |
| A required report is delayed or never arrives | Update the follow-up options only when the clinician required the report. Show the care team the specific blocker if the dependency cannot be resolved. |
| An offered slot disappears or expires | Preserve the existing booking and look for another eligible option. Record whether the offer expired, was declined, or could not be confirmed. |
| The patient accepts a different time but the appointment never takes place | Record the confirmed booking and the missed visit as separate outcomes. Follow the clinician-approved recovery conditions for the next step. |
| Device data is unavailable from the start | Continue the approved plan, reminders, patient reports, and scheduling. Show which parts of monitoring and forecasting lack data. |

## 10. What success means

| Area | What the project should demonstrate |
|---|---|
| **Prescription understanding** | Important fields can be checked against the original document. Corrections and approved revisions are traceable. Reminders reflect the current approved instructions. |
| **Connected patient history** | A clinician can move from a symptom or review back to the appointment, active prescription version, evidence, reported timing, and outcome. The record preserves which facts were available when decisions were made. |
| **Quantitative models** | The TCN and CatBoost are evaluated separately on held-out research data and compared with simple baselines. Report accuracy alongside coverage, gaps, and study differences. |
| **Agent usefulness** | Compare the three-agent workflow with a fixed questionnaire and, if useful, a single agent on the same cases. Measure whether the system asks the necessary question, obtains the missing evidence, avoids repeated messages, and reaches the expected state. |
| **Follow-through** | Show that an approved next step can reach real or simulated completion. Track time to review, avoidable manual coordination, and the share of cases that reach the intended outcome. |
| **Clinical pilot usefulness** | With clinician-reviewed cases, assess whether the evidence packet helps explain an episode and whether the review workload is manageable. Research forecasts and synthetic scenarios support demonstration. A pilot provides evidence of usefulness for the selected clinic. |

The initial demonstration should use **one clear care pathway, the two selected models, and one end-to-end follow-up scenario with realistic exceptions**. The choice of connected device, approved data sources, escalation rules, and care-team reviewer must be confirmed before a live patient pilot. Those decisions determine what can be demonstrated with a connection and what is exercised through replay.

