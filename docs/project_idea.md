# Patient digital twin and agentic treatment follow-up

## The project idea

The existing telehealth app supports consultations, prescriptions, health records, and appointments. This project extends that experience into the days and weeks between consultations. After a clinician approves a care plan, the service tracks what happens, looks for meaningful changes, gathers missing context, and follows through on the clinician’s next decision.

The core question is simple. **Since the patient actually started the treatment, what changed, how reliable is the evidence, and what needs to happen next?**

The first modelled pathway is **type 1 diabetes using continuous glucose monitoring (CGM) and recorded insulin delivery**. This pathway gives the project repeated measurements, timestamped treatment events, and measurable future outcomes on the same timeline. A watch or ring can add sleep, activity, or heart-rate context when available. The CGM supplies the glucose measurements used by the first two models.

## What the patient and clinician experience

| Moment | Patient experience | Clinician experience |
|---|---|---|
| **After the consultation** | The patient shares a prescription if it was issued outside the app. Once the plan is approved, they receive reminders for the agreed medication and follow-up tasks. | The clinician sees what the prescription says, which fields need confirmation, and which instructions are active. A prescription entered directly by the clinician joins the same care plan. |
| **Between visits** | The patient shares readings with consent and can report when they started treatment, how they feel, or what prevented them from following the plan. Check-ins use the information already available so the patient can answer a specific question. | The clinician can follow an episode from the active plan through readings, missed readings, patient reports, and changes over time. |
| **When something changes** | The patient might receive a focused question such as “When did you actually start the new plan?” or “When did you first notice that symptom?” | The clinician receives one coherent review case with the original measurements, measurement coverage, patient reply, and relevant prescription version. The case distinguishes observed readings from predictions. |
| **When follow-up is needed** | The patient receives feasible appointment options and confirms an option that works. If a required lab result is delayed, they can see what has changed and what is still pending. | The clinician can tell whether follow-up was offered, booked, attended, and reviewed. The clinician’s decision and the outcome become part of the patient’s history. |

## The four features

### 1. Prescription understanding and care-plan creation

A patient can supply a prescription photo or PDF. A hosted **multimodal GenAI API** reads the document and drafts the medication name, strength, schedule, duration, and any explicitly written monitoring or follow-up instructions. Each item links to the part of the document it came from. Unclear fields remain open for a clinician to check. Structured orders entered directly by the clinician can join the workflow without document extraction.

Once approved, the plan becomes the reference for medication reminders, monitoring, and follow-up. Subsequent revisions retain the earlier plan in the patient history and apply the new approved instructions to future reminders. Patient acknowledgments such as “taken”, “missed”, and “unsure” remain patient reports. A reminder without a reply stays unconfirmed.

### 2. Agentic patient follow-up

The service checks in after an agreed interval or when new evidence raises a question. It uses the patient’s active plan, previous replies, and available data to decide what context would help. It can collect a start date, distinguish a pharmacy stock issue from a missed reminder, or attach the patient’s original symptom description to a review case.

| Agent | What it contributes | Example |
|---|---|---|
| **Evidence Investigator** | Reviews the care plan, measurements, coverage, and prior replies. Identifies the missing or conflicting fact most likely to change what happens next. | The prescription was issued on Monday, but the patient’s actual start date is still unknown. |
| **Patient Follow-up Agent** | Asks a focused, approved question. Captures the answer with its original wording and classifies it as a patient report. | “When did you start the new plan?” The answer reveals a pharmacy delay and a new symptom. |
| **Care Coordination Agent** | Converts a clinician-approved action into a feasible next step. Uses the patient’s availability, appointment options, and explicit prerequisites. | A video review requires a lab report. The agent offers slots after the report is expected and records the patient’s decision. |

The three agents work on the same case. A case can wait for a reply or clinician decision, then continue with the new evidence. **The agents gather information and coordinate actions. The clinician owns treatment decisions and the conditions for clinical review.**

### 3. Monitoring changes between visits

The backend uses the patient’s recent observations and the timeline of the active treatment episode to identify changes worth reviewing. It presents short-term glucose forecasts, a weekly outlook, and a descriptive comparison of observed measurements before and after the reported start when there is enough data. Symptoms and barriers stay visible alongside those measurements.

If a CGM sync is stale, a device has changed, or readings are sparse, the service explains the gap and can leave the assessment open. Duplicate readings count once. If two treatments changed in the same period, the service shows the observed trend and identifies the overlap. Determining whether a medication caused the change requires evidence beyond the observed timeline.

### 4. Care-plan recovery and appointment follow-through

If a lab result is delayed, a visit is missed, or a slot is canceled, the service checks the current plan to see which next steps are affected. A lab delay changes booking options only if the clinician specified that the result is required first. The coordination agent checks available slots and patient preferences, then presents a feasible option or explains the blocker to the care team.

The current appointment stays in place while the patient considers a replacement. The service confirms the change after acceptance and tracks **booked, attended, and reviewed** as distinct outcomes. This lets the care team see which part of the plan is still outstanding.

## What the digital twin represents

The **digital twin is a continually updated view of one patient’s treatment episode**. It brings together the plan, the evidence observed so far, the forecasts, the outstanding questions, and the eventual result of follow-up. Each piece of information keeps its source and time so the clinician can reconstruct what happened.

| The twin tracks | What it adds |
|---|---|
| **What the clinician ordered** | The approved plan, previous versions, monitoring goal, review window, and any prerequisites for follow-up. |
| **What the patient reported** | Actual start date, reported doses or missed doses, symptoms, access barriers, and context such as travel or device changes. |
| **What devices measured or recorded** | CGM glucose, documented insulin delivery where available, and optional wearable context. Each record keeps its measurement time, arrival time, and source. |
| **What the models estimate** | Near-term glucose forecasts and the weekly time-in-range outlook. Each estimate carries its forecast period and available evidence. |
| **What the care team decided** | The review disposition, approved next step, booking state, and confirmed outcome. |

During treatment, the service can show what happened around a recorded delivery or patient-reported dose where a meaningful observation window has been agreed. Over a longer period, it can compare measurements before and during treatment. If the clinician documents that treatment ended and requests continued observation, the twin can also show a distinct **after-treatment period**. A prescription date, a reported start date, and a device-recorded delivery are separate facts.

## Data used by the project

| Data | Examples | Why it matters |
|---|---|---|
| **Clinical plan and consultation context** | Approved prescriptions, monitoring goals, follow-up windows, required tests, and plan changes. | Gives the backend the reference for interpreting events and coordinating follow-up. |
| **Time-series measurements** | Five-minute CGM values, recorded insulin delivery, and meal events where available. | Supplies the chronological signal for near-term forecasting and the observed outcomes used to evaluate it. |
| **Numerical summaries** | Age and diabetes duration when available, recent mean glucose, variability, data coverage, insulin totals, and time in range. | Describes the patient and their recent history at a weekly checkpoint. |
| **Categorical data** | Insulin delivery modality, pump or algorithm type, and CGM device where documented. | Gives the weekly model context about the treatment and measurement setting. |
| **Patient replies and operational events** | Symptoms, medication start, pharmacy delays, consent, delayed lab results, slot offers, attendance, and clinician acknowledgment. | Explains what happened outside the measurements and confirms whether a follow-up action was completed. |

Missing readings and unreported events remain unknown. A late sync can refine the latest assessment while preserving what the care team knew earlier. The same provenance makes it possible to distinguish a measured glucose value, a patient’s interpretation, and a model forecast.

## The two trainable models

| Model | Question it answers | Inputs | Training target and output |
|---|---|---|---|
| **Temporal Convolutional Network (TCN)** | What glucose values are likely **30 and 60 minutes ahead**? | A recent sequence of CGM readings, recorded insulin, and meal information where available. The order and spacing of these events matter. | The training targets are the actual future CGM readings at the two horizons. The model returns two glucose estimates, with a clear indication when recent data is too incomplete for a useful forecast. |
| **CatBoost regression** | What share of **next week’s** valid CGM readings is likely to be in range? | Recent glucose summaries and patient characteristics, combined with categorical information such as delivery type and device. | The training target is the measured fraction of next week spent in the research range. The model returns an expected percentage, alongside recent observed time in range and data coverage. |

The TCN answers a near-term question and the CatBoost model answers a week-scale question. **Time in range** means the share of measured time within the specified glucose range. The clinical team decides how to interpret that measure for an individual patient. [American Diabetes Association](https://diabetes.org/about-diabetes/devices-technology/cgm-time-in-range)

The hosted GenAI API reads prescriptions, and the three agents use it to interpret replies and decide what information to gather. The quantitative forecasts come from the **TCN and CatBoost**.

### Research data and evaluation

- **MetaboNet public research subset** is the primary data source for both models. Its authors report **1,895 subjects and 867.4 patient-years** with overlapping CGM and insulin data in the public subset. The larger total includes controlled-access cohorts. Access and source study terms apply, and the usable sample will depend on the readings and features available for each prediction task. [Dataset](https://metabo-net.org/data) · [Dataset paper](https://arxiv.org/html/2601.11505v2)
- **Loop Observational Study** is the starting cohort. MetaboNet reports **845 processed subjects and 519 overlapping CGM and insulin patient-years**. **IOBP2** or **DCLP3** can provide a separate study test to see how the same models perform in a different care or device setting. [Loop](https://public.jaeb.org/dataset/560) · [IOBP2](https://public.jaeb.org/dataset/579) · [DCLP3](https://public.jaeb.org/dataset/573) · [Published dataset counts](https://arxiv.org/html/2601.11505v2)
- Assess the **TCN** against carrying forward the latest reading and following the recent trend. Assess **CatBoost** against assuming that next week will resemble the last valid week. Test on patients who were held out during learning and report errors, data coverage, and cases where a model cannot give a useful estimate.
- Use **fictional episodes** for the full app demonstration and **held-out research measurements** to test forecasting with real patterns. Use clinician-reviewed cases to assess whether the collected evidence and follow-up actions are useful in the target clinic. Forecasting accuracy, correct agent actions, and clinical usefulness are three separate results.

## How the backend moves a case forward

1. **Capture an approved plan.** A new consultation or prescription revision tells the service what the clinician wants monitored, what reminders are appropriate, and which next steps depend on others.
2. **Collect evidence as it arrives.** Device readings, medication reports, symptoms, and booking updates join the active treatment episode. The service checks whether readings are fresh, sufficiently complete, and already recorded.
3. **Update the twin and forecasts.** The twin combines the current plan with new facts. It updates the observation timeline and runs the appropriate forecast when enough data is available. It keeps older assessments visible when a correction changes the interpretation.
4. **Choose the next useful step.** Depending on the evidence, the case can continue monitoring, ask a targeted question, or route a sourced summary for clinician review. When waiting for the patient or clinician, it retains the open question and resumes when the answer arrives.
5. **Act on the confirmed decision.** When the clinician requests follow-up, the service works with the existing appointment system and gets the patient’s confirmation for the proposed booking. The resulting attendance and review are recorded separately.
6. **Close the loop.** The twin records what was resolved, what is still pending, and whether the clinician approved a new plan. That updated history is available at the next consultation.

## One complete example

**Meera has a video consultation.** Her clinician approves a revised insulin plan and sets a follow-up that depends on receiving a lab report. The twin starts tracking the episode. Over the next few days, CGM readings arrive and the TCN produces short-term forecasts when it has enough recent data. At the weekly checkpoint, CatBoost produces a separate time-in-range outlook if coverage is adequate.

The investigator notices that the chart contains the date the plan was approved, and Meera’s actual start date is still missing. The follow-up agent asks when she started. Meera says the pharmacy did not have what she needed on the first day, that she started on Thursday, and that she noticed dizziness later. The twin records her reply and moves the observed before-and-after comparison to Thursday. It keeps the symptom visible alongside any improvement in the measured trend.

The clinician reviews the original readings, the forecast summaries, the patient’s words, and the corrected timeline. They request a video review after the lab report. The lab is delayed, so the care coordination agent offers a feasible later slot. Meera accepts. The service records the new booking, whether she attended, and when the clinician reviewed the result.

The project can demonstrate success when a clinician can open that episode and answer **what was planned, what happened, why the system followed up, and whether the next step was completed**.

