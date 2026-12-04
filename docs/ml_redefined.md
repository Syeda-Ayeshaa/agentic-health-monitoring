# Wearable Recovery Digital Twin — redefined ML plan

See [model selection](final_model_selection.md) for executed results and [the tracker](tracker.md) for implementation status.


## 1. Project decision

Build a patient-specific digital twin that follows measurements over time, connects them to a care episode, and gives the patient or care team evidence for the next check-in. It keeps measured values, patient-reported facts, and model estimates identifiable. The twin can show that a signal is returning toward its usual range, has stayed outside that range, or has too little recent data to assess.

The project has **three ML workstreams**. Human Rhythms supports daily wearable trend models. The Loop Public Study supports a separate glucose model. TOLIFE supports respiratory-rate modeling, a separate SpO₂ model if longitudinal coverage is sufficient, and a retrospective COPD event experiment. Blood pressure is recorded and displayed using measured cuff values. Training a home BP trend model requires a separate longitudinal cohort.

Each workstream learns from its own observed participants. Within a cohort, join measurements and outcomes only when they belong to the same participant and compatible time window. In the app, the digital twin can display outputs from multiple workstreams for a patient who genuinely has those measurements. Learning relationships across glucose and general wearable signals would require a cohort where both were observed together, with compatible timing.

## 2. Dataset inventory and roles

| Downloaded source | Data to use | Role and decision |
|---|---|---|
| **Human Rhythms** | Fitbit resting HR, steps, and sleep. Use \`Heart_Rate_Summary\`, \`Steps\`, and \`Sleep_Summary\`. The research cohort contains 166 students. | Fit and benchmark the three daily wearable models. Verify that Git LFS returned data files and count eligible people separately for each signal. The repository states academic use. Verify terms before company or production use. |
| **Loop Public Study** | Participant-linked CGM timestamps and glucose measurements. Use recorded insulin and device events when the downloaded release contains them. The published study followed 558 people with type 1 diabetes who initiated Loop. | Fit the glucose model and create an independent glucose replay for the demo. Check the actual number of participants and usable nights in the downloaded subset. Evaluate and describe results in the automated insulin delivery population represented by the study. |
| **TOLIFE Clinical Study A v2, extracted \`index\` folder** | \`kits.csv\` for cohort and monitoring dates, \`BRI.csv\` for nightly \`rf_mean\`, \`PEI.csv\` for SpO₂, \`exacerbations_all.csv\` for dated COPD events, and \`clinical_indices.csv\` for actual visit observations where needed. The published release describes 86 monitored participants. | Fit a breathing-rate model. Audit SpO₂ as a separate repeated-measurement task, then test whether it adds value to the COPD event model. Confirm the local folder is the full release before reporting counts. |
| **BarKA-MS Fitbit and clinical CSVs** | Link on \`fakeID\`. Use activity, HR, sleep and the rehabilitation phase when supported. Fatigue assessments are available at study milestones. | External demonstration of the patient timeline across clinic and home. Keep it outside model fitting. Use activity and sleep where coverage is adequate. Identify any HR derived from raw Fitbit measurements as a source-specific metric. Show fatigue at its actual assessment time. |
| **Cuff \`subjects_info.csv\`** | Paired systolic and diastolic cuff readings around activity sessions. | Exercise BP ingestion and display. A fitted home BP model needs repeated home cuff measurements over days or weeks. |
| **Tidepool, BIDMC, Dexcom and food log samples** | Available as additional fixtures. | Leave out of the first benchmark and core demo. The Loop release is the main glucose source. TOLIFE is the longitudinal respiratory source. Revisit Tidepool only after identifying the release, independent participants, applicable terms and whether it adds an external cohort. |

Homekit2020 is outside this version's dependency list. The plan proceeds with the data already downloaded.

## 3. Explore the data before selecting training windows

### What to measure across all sources

- Record the release, applicable use terms, unit, measurement method, available participant identifier and coverage dates. Count distinct people and sessions alongside row counts.
- For each signal, summarize the number of valid observations per person, eligible baseline days, usable follow-up days, gap lengths and the number of people left after eligibility checks. A high number of records from a few participants can still leave a weak held-out evaluation.
- Review duplicates, implausible values, off-wrist or missing data flags, local dates, time-zone changes and device changes. Count how many observations are excluded and why.
- Inspect representative timelines with good coverage, intermittent measurements and long gaps. Keep decisions about eligibility measurable and report how much of the original cohort remains.

### Source-specific checks

| Source | Questions to answer before training |
|---|---|
| **Human Rhythms** | How many participants have actual CSV contents in all relevant folders? How many have valid baseline and later observations per signal? Do steps and sleep have usable timestamps and enough coverage to assign a daily value? Report separate counts per signal and the overlap across all three. |
| **Loop** | How many participants have consecutive CGM nights with acceptable coverage? Are glucose units, intervals and timestamps clear? Are insulin events genuinely available and time-aligned in this release? Count nights lost to long gaps and identify changes in recording cadence. |
| **TOLIFE** | Confirm participant and study-day alignment between \`BRI.csv\`, \`PEI.csv\`, and the event register. Count valid respiratory nights, repeated SpO₂ sessions, and how often each is available before a documented event. Count distinct eligible events and patients with eligible events. Report event counts before and after any merging rule. |
| **BarKA-MS** | Check the wearable and clinical join, coverage by phase, the definition of the heart-rate measure, and the timing of the fatigue assessments. Choose a replay episode using criteria fixed in advance. |
| **Cuff CSV** | Confirm the paired systolic and diastolic fields and whether they refer to the start or end of a session. Keep those readings attached to their measurement context. |

Published study sizes are useful context. The exact usable counts for the downloaded copies remain to be measured. If SpO₂ coverage is weak, display its readings and report the coverage result. If the COPD evaluation has too few eligible events or event-bearing people, keep the respiratory-rate trend model and report an event-window analysis without claiming a reliable classifier result.

## 4. Processing and alignment

**Daily Fitbit data.** Join within Human Rhythms by participant and local date. Use the daily device-reported resting HR where present. Sum non-overlapping step intervals and recognize zero only when measurement coverage supports a true zero. Attribute the main sleep episode to its wake date and use time asleep. Preserve missing values as missing. Keep the three streams independently usable when one is absent.

**Glucose data.** Keep the original CGM timestamps, units and observed coverage. Define consistent overnight windows using reliable local time or the timing metadata the release supports. If time-zone information is unavailable, document the limitation and assess whether a stable overnight definition is possible before training. Summarize each night into consistent time blocks for the forecast benchmark. Keep clinically relevant gaps visible, and keep reported or recorded insulin events separately identifiable from glucose.

**Respiratory data.** Use the study's monitoring-day definition rather than assuming the UTC timestamp date is the intended local day. Use valid nightly mean breathing rate from BRI and retain SpO₂ at each eligible pulmonary measurement session. Respect availability and quality flags. Keep the measurement source with each observation. Keep the date and severity of documented COPD events separate from sensor readings. The daily CAT, CCQ, and mMRC files are existing model outputs. The visit questionnaire scores and the exacerbation register are the relevant observed clinical records.

**Common alignment rules.** Use participant keys within each cohort. Preserve observation time, source and units, and distinguish missing from measured zero. Keep records that arrive late on the correct measurement day and distinguish what was available at any earlier decision. Avoid filling long gaps or borrowing future observations to complete training inputs at an earlier cutoff.

## 5. Models and prediction targets

| Workstream | First model to fit | What the model estimates and why |
|---|---|---|
| **Resting HR, steps, sleep** | Local linear trend state-space model with a Kalman filter. Fit separate parameters per signal and keep a patient-specific baseline and state. | Forecast the next observed daily value, with a short fixed horizon for comparison. The twin uses the filtered current level, direction relative to baseline and uncertainty. This fits sparse daily observations and gives an interpretable trend. |
| **Glucose** | Seasonal state-space model with a personal time-of-day reference. | Estimate the expected next overnight CGM profile in fixed time blocks. Compare the forecast range with observed CGM and surface repeated departures across nights. Recorded insulin can provide context. The project estimates expected measurements and flags sustained deviations without assigning a cause to a dose. |
| **Respiratory rate** | Nightly local linear trend state-space model fit on valid BRI observations. | Predict the next night's recorded mean respiratory rate and estimate whether the current trend is persistently outside the personal reference range. The app shows the measurements and the uncertainty. |
| **SpO₂** | A separate observation-driven trend model that accounts for elapsed time between readings. Fit only if the coverage audit supports repeated comparable sessions. | Estimate the underlying SpO₂ trend and the expected range at a subsequent eligible measurement session. TOLIFE's pulmonary-workflow measurements support this task in that setting. Overnight consumer-watch SpO₂ needs its own transfer evaluation. |
| **COPD event experiment** | Regularized logistic regression with a small set of prior respiratory features. Compare against a personal breathing-rate deviation rule. | At the end of an eligible day, estimate the probability of a **documented exacerbation in the next three days**. Compare a breathing-rate-only model with a model that can use available SpO₂. Compare both on matched eligible days to assess incremental value, and separately report whether each variant remains useful across all eligible days. |
| **Blood pressure** | Descriptive paired cuff values and summaries for this version. A paired trend model is the later candidate. | With a suitable longitudinal home dataset, evaluate prediction of a next-week average when the following week has enough measurements. The cuff fixture does not provide those future windows. |

The COPD event label is based on the register's recorded date. It is a retrospective study endpoint. Do not equate the registered date with the exact moment symptoms began. Days outside reliable observation, ambiguous dates, and periods already in an active event need explicit eligibility rules. Count clustered alerts once per alert episode and match them to distinct documented events using a fixed rule.

### Pretrained comparisons and model selection

1. **TimesFM 2.5 200M is the main pretrained challenger.** Start zero-shot on the Human Rhythms daily targets, the Loop overnight glucose target and the TOLIFE nightly respiratory-rate target. Compare on exactly the same windows as the statistical models. Try SpO₂ only if comparable repeated sessions support a fair forecast evaluation. [TimesFM 2.5 checkpoint](https://huggingface.co/google/timesfm-2.5-200m-pytorch) · [Official repository and LoRA example](https://github.com/google-research/timesfm)
2. **Fine-tune TimesFM 2.5 only for a justified task.** Use the official LoRA route as an option. Fine-tune separately by cohort and task if zero-shot is competitive and there are adequate training windows. Tune on validation participants. Evaluate the chosen version on the untouched test set after making the selection.
3. **TimesFM 3.0 is an optional research comparison.** Its native multivariate forecasting is relevant to aligned TOLIFE signals or to signals genuinely collected together within another cohort. Google restricts the downloadable 3.0 weights to non-commercial, non-production use. TimesFM 2.5 weights are released under Apache 2.0. Review both dataset and model terms for the intended company use. [TimesFM 3.0 checkpoint and license](https://huggingface.co/google/timesfm-3.0-pytorch)
4. **Keep simple references in every experiment.** Use a rolling median plus trend rule for daily and respiratory trends, a personal time-of-day median for CGM, and a personal deviation rule for respiratory events. Prefer the simplest model that delivers a repeatable benefit for the decision the twin needs. Choose a model per task, since there is no requirement that one approach wins across all vitals.

If TimesFM is used to generate features for the COPD classifier, the features must be produced from the history available on each scoring day. Evaluate whether those features add anything over recent observations and state-space trends.

## 6. Training, validation, and testing

- **Hold out people.** Split Human Rhythms and Loop into separate training, validation, and test participants. For the smaller TOLIFE cohort, use participant-grouped evaluation with enough event-bearing people in each evaluation fold. If a stable held-out estimate is impossible, report uncertainty and limit the claim to exploratory findings.
- **Replay time in order within each person.** Establish the test patient's reference using earlier valid history, then score later windows. This personal initialization uses only the patient's past and is distinct from population-level parameter fitting. Freeze the episode reference when measuring a sustained shift.
- **Use fair baselines and equal scoring windows.** Fit model settings, calibration and alert thresholds on training or validation data. Keep future measurements, the event day and post-event data out of the pre-event inputs. Document which predictions were scored and which were withheld due to insufficient coverage.
- **Report variation across patients.** Summarize results per signal and across people so a heavy device user cannot dominate the result. Add uncertainty intervals at the participant level where the cohort supports them. Include results by source or coverage stratum when there are enough cases.
- **Keep clinical and operational evaluation separate.** Numerical forecast quality, retrospective event association and the usefulness of actual follow-up questions answer different questions. A clinician-reviewed pilot is needed to assess whether prompts help the intended users.

| Evaluation question | Metrics and interpretation |
|---|---|
| **How close were numerical predictions?** | MAE and RMSE in bpm, steps, minutes, glucose units, breaths per minute or SpO₂ percentage points. Report each signal and horizon separately. |
| **Were the reported ranges useful?** | Pinball loss, empirical prediction-interval coverage, and interval width. Wide ranges can cover most measurements while offering little information. |
| **Did the model get the movement right?** | Direction accuracy on pre-defined held-out windows with an observable change. Also report eligible-window coverage and abstention. Fix the direction rule on validation data. |
| **Did an alert precede a recorded COPD event?** | AUPRC against observed event prevalence, alert-level precision, event-level recall, false alerts per patient-week, and median lead time. Report the chosen operating point and compare recall at a similar alert burden. Where meaningful, include probability calibration. |
| **Did the app experience work?** | Correct signals and episode links, explanations traceable to observed values, correct handling of stale and late data, and no duplicate follow-ups after retries. In a pilot, report whether the resulting information was useful to the care team. |

## 7. Using results in the API and the digital twin

The API receives consented measurements with patient identity, measurement type, value, unit, source, observation time and data-quality context. It records the observations and updates the eligible signal model when a usable measurement arrives. The app reads a current patient view with actual readings, the reference period, current trend, model uncertainty and any data gaps. Keep glucose, SpO₂ and BP values attributable to their sources. Show a reading as measured, a model output as estimated and a demo-only care event as simulated.

The patient graph links the measurement evidence and model summaries to the consultation, care plan, confirmed treatment start, symptom reports and follow-up decisions. A late sync can revise the current view while the earlier decision retains its evidence. A source change or inadequate baseline should be visible to the app. The detailed time series remains accessible to the evidence pack without copying every observation into the graph.

The follow-up agent combines the trend with the patient's reported experience and the clinician's approved policy. A persistent change can lead to a targeted question. A reply can update the episode and provide context for a clinician review. The COPD experiment should first run in retrospective replay or silent evaluation. A model estimate provides evidence for review and does not authorize diagnosis, a medication change or an emergency response by itself.

### End-to-end replay cases

1. **General wearable trend** — replay a held-out Human Rhythms participant through the ingestion API and compare displayed signals with source data.
2. **Rehabilitation episode** — replay one eligible BarKA-MS history across clinic and home, with actual recorded assessments displayed at their milestones.
3. **Glucose episode** — replay a held-out Loop participant's CGM history and available insulin events, then show whether repeated overnight deviations are supported by actual readings.
4. **Respiratory episode** — replay a TOLIFE participant with valid breathing-rate readings around a recorded event. Show SpO₂ only at its genuine observation times and display the model's uncertainty during gaps.
5. **BP spot check** — replay paired cuff measurements to verify source, units and timing. Test missing fields, duplicates, delayed delivery, corrections, and a source change across the relevant sample flows.

These are separate test patients and episodes. The workflow may combine observed data with clearly labeled simulated visits or replies when required to exercise follow-up. Evaluate live Apple Watch or WHOOP ingestion separately using consented device data, since study replays validate the normalized measurement flow.

## 8. Order of work and completion criteria

1. **Data exploration.** Produce a source inventory, coverage counts, duplicate and gap report, and participant-level split for each training workstream. Confirm the usable TOLIFE event count and SpO₂ overlap.
2. **Preparation and baselines.** Create comparable daily, overnight and event windows. Fix evaluation horizons and simple comparison rules before the test.
3. **Fit and compare.** Train wearable, glucose and respiratory rate models. Add an SpO₂ trend model where coverage supports it and run the COPD comparison when the event split is adequate. Evaluate TimesFM 2.5 zero-shot and fine-tune only selected tasks.
4. **Test and choose.** Publish the results against simple references, including uncertainty, coverage and false-alert rates. Select a model for each task based on its measured benefit.
5. **Deliver the twin.** Demonstrate independent wearable, rehabilitation, glucose and respiratory replays, plus measured BP ingestion. Show the agent opening or continuing follow-up based on the displayed evidence and preserving the patient's reply.

The defensible internship outcome is a digital twin that **learns personal trends from longitudinal data**, exposes uncertainty and evidence, and supports follow-up. The COPD result is an explicitly scoped clinical benchmark. General outpatient recovery prediction and estimates of medication effectiveness require outcome-linked data and validation in the intended population.

## Source references

- [Human Rhythms repository and academic-use terms](https://github.com/HAI-lab-UVA/Human-Rhythms-Dataset)
- [Loop Public Study data](https://public.jaeb.org/dataset/560) · [Published cohort](https://pubmed.ncbi.nlm.nih.gov/33226840/)
- [TOLIFE v2 record](https://zenodo.org/records/23263785) · [Dataset ZIP](https://zenodo.org/records/23263785/files/index.zip?download=1) · [Data dictionary](https://zenodo.org/records/23263785/files/README.md?download=1) · [Independent event-window audit record](https://datasetcatalog.nlm.nih.gov/dataset?q=0003494433)
- [BarKA-MS files](https://zenodo.org/records/17485784) · [Cuff measurement reference data](https://physionet.org/content/pulse-transit-time-ppg/1.1.0/csv/subjects_info.csv)
- [Local linear trend model reference](https://www.statsmodels.org/stable/examples/notebooks/generated/statespace_local_linear_trend.html)

