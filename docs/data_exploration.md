# Data exploration and training preparation

Prepared files are in data/prepared_v2. Each series row contains a measured value, participant, observation time, group assignment and optional supervised target. Filter on non-null target for scored examples. Retain earlier observations to initialize personal state.

## human

97,925 observed rows across 166 people.

~~~
                               windows  participants
signal             split                            
Heart_Rate_Summary test           2283            13
                   train         22780           119
                   validation     5930            29
Sleep_Summary      test           2036            13
                   train         20909           118
                   validation     5312            28
Steps              test           2767            15
                   train         23730           120
                   validation     6425            31
~~~

Median and maximum elapsed days between usable observations: 1.00, 276.0.
## loop

1,448,214 observed rows across 850 people.

~~~
                    windows  participants
signal  split                            
CGM_00h test          24033           105
        train        138341           580
        validation    40206           164
CGM_01h test          24033           105
        train        138341           580
        validation    40206           164
CGM_02h test          24033           105
        train        138341           580
        validation    40206           164
CGM_03h test          24033           105
        train        138341           580
        validation    40206           164
CGM_04h test          24033           105
        train        138341           580
        validation    40206           164
CGM_05h test          24033           105
        train        138341           580
        validation    40206           164
~~~

Median and maximum elapsed days between usable observations: 1.00, 290.0.
## tolife

3,271 observed rows across 69 people.

~~~
               windows  participants
signal  split                       
SpO2    fold0      446            11
        fold1      604            11
        fold2       48             7
        fold3      166            11
        fold4      286             8
rf_mean fold0       77             7
        fold1      256             5
        fold2       84             4
        fold3      100             4
        fold4      115             3
~~~

Median and maximum elapsed days between usable observations: 1.11, 182.1.
All respiratory days: 691 decisions, 5 positive windows, 2 distinct future events in 2 people.
Matched oxygen days: 321 decisions, 5 positive windows, 2 distinct future events in 2 people.

## Processing and model decisions


Use separate local linear trend models for resting HR (bpm), steps (daily recorded count),
main sleep (minutes asleep on wake date), and nightly respiratory rate (breaths/min). Use
seven prior or current observations and score the next calendar day. Compare against a
personal rolling median. Working eligibility limits are 20-240 bpm for resting heart rate,
1-1,440 minutes for main sleep, and 0-400 steps per minute. For steps require 960 observed
minutes and positive activity; partial wear can still undercount. Raw Fitbit zeros alone
cannot verify wear. Exclude conflicting duplicate times. Preserve gaps without interpolation
or global normalization.

For raw Jaeb Loop, use participant roster offsets as a fixed local-standard-time
approximation. DST and travel can shift apparent nights. Aggregate midnight to 06:00 into
six hourly means (mmol/L), requiring ten distinct five-minute slots per hour and all six
hours. Conflicting values in one slot are conservatively omitted. Compare a seasonal state-
space forecast against historical personal hour medians. For a whole-night forecast use only
history through the preceding night. Basal and bolus carry UTC timestamps and participant
keys; retain as source context. The multi-study parquet provenance remains unverified and
those files are excluded.

For TOLIFE assign BRI to the morning after the local start-of-night date and PEI to the
study day ending at 20:00 UTC; preserve the PEI UTC session time. Use manifest monitoring
bounds and both validity flags. Retain SpO2 sessions at their timestamps and score
subsequent sessions within seven days after seven observations. Compare an elapsed-time
trend against the last reading. For the three-day retrospective COPD endpoint require four
respiratory observations in the previous seven days and observed breathing rate today.
Exclude event date and following 13 days as an assumed recovery interval; censor the final
three monitoring days. Oxygen uses the latest available session on the current or two
previous days. Compare regularized logistic regression with a personal respiratory deviation
rule, comparing oxygen on matched days. Registry dates indicate documentation. Sparse events
per fold limit conclusions.

Human Rhythms and Loop use deterministic participant hash partitions (70/20/10 expected).
TOLIFE uses five participant hash folds. Inspect event support before fitting. Report per-
person MAE, RMSE, interval coverage and width. Compare TimesFM 2.5 zero-shot on identical
windows only. COPD evaluation should report event recall, alert precision, false alerts per
patient-week and lead time. Calibration and threshold selection belong within development
participants.

BarKA phase-day counts support external replay. Mean HR summarizes sampled HR, and fatigue
belongs to week 0/4/8 milestones. Cuff pairs retain activity and start/end context. BIDMC,
Dexcom, food logs and harmonized parquet stay outside fitting. Source observations are
retrospective; actual ingestion times are unavailable. Dataset permissions and deployment
validation remain separate from this preparation.

## Coverage audit


~~~
                    people  eligible  median_observations  median_targets      first       last
signal                                                                                         
Heart_Rate_Summary     161       161                216.0           207.0 2021-09-07 2023-02-01
Sleep_Summary          161       159                203.0           191.0 2021-09-08 2023-02-01
Steps                  166       166                220.0           211.0 2021-09-07 2023-01-17
~~~

People with scoring windows in all three Fitbit signals: 159.

~~~
         people  eligible  median_observations  median_targets               first                last
signal                                                                                                
CGM_00h     850       849                289.5           243.0 2017-03-06 00:00:00 2020-03-29 00:00:00
CGM_01h     850       849                289.5           243.0 2017-03-06 01:00:00 2020-03-29 01:00:00
CGM_02h     850       849                289.5           243.0 2017-03-06 02:00:00 2020-03-29 02:00:00
CGM_03h     850       849                289.5           243.0 2017-03-06 03:00:00 2020-03-29 03:00:00
CGM_04h     850       849                289.5           243.0 2017-03-06 04:00:00 2020-03-29 04:00:00
CGM_05h     850       849                289.5           243.0 2017-03-06 05:00:00 2020-03-29 05:00:00
~~~

All six hourly targets form one profile. Complete nights: 241,369. Eligible next-night profiles: 202,580.

~~~
         people  eligible  median_observations  median_targets                   first                    last
signal                                                                                                        
SpO2         68        48                 17.0             3.0 2024-05-08 19:02:06.546 2026-03-06 15:07:01.643
rf_mean      35        23                 15.0             6.0 2024-05-23 00:00:00.000 2025-08-16 00:00:00.000
~~~


~~~
                    files  pointers  source_rows  duplicate_timestamps  retained_days
signal                                                                               
Heart_Rate_Summary    161         0        32776                     0          32776
Sleep_Summary         161         0        35446                     0          30746
Steps                 166         0     53104440                     0          34403
~~~

TOLIFE manifest has 86 kits, 86 patients. Event register has 80 records across 42 kits; 80 distinct kit/date events. Events on the same date count once. No merging across dates.
All eligible days
~~~
       days  people  positive_days  event_people
split                                           
fold0    93       7              0             0
fold1   257       6              5             2
fold2    93       4              0             0
fold3   116       6              0             0
fold4   132       4              0             0
~~~

With recent SpO2
~~~
       days  people  positive_days  event_people
split                                           
fold0    20       6              0             0
fold1   187       5              5             2
fold2    16       3              0             0
fold3    37       3              0             0
fold4    61       3              0             0
~~~


~~~
  file  files   rows  unavailable  available_failed_quality  duplicate_kit_timestamp
0  BRI     86  13257        11171                      1100                        0
1  PEI     86  13629        10381                       471                        0
~~~

BarKA replay candidate SI9clEcX maximizes the smaller phase's number of days with 960 observed step records; alphabetical tie break. Retained days per phase: {'Home': 37, 'Rehabilitation': 58}.

~~~
                people  participant_days  hr_samples  sleep_stage_samples
Phase                                                                    
Home                44              1003     1313268               241611
Rehabilitation      44              1541     1960144               391123
~~~

## Additional source inventory
- BarKA_MS_basic_clinical_data_anonymized.csv: 44 rows.
- BarKA_MS_Fitbit_data_anonymized.csv: 3,557,628 rows.
- bidmc_01_Numerics.csv: 481 rows.
- Dexcom_001.csv: 2,573 rows.
- Food_Log_001.csv: 61 rows.
- subjects_info.csv: 66 rows.
- test.parquet: 22,069,548 rows, 37 columns. The earlier audit found 169 identities shared between files; publisher attribution is unconfirmed.
- train.parquet: 132,811,004 rows, 37 columns. The earlier audit found 169 identities shared between files; publisher attribution is unconfirmed.

## Source interpretation

Human Rhythms' bundled README specifies academic use. TOLIFE v2 describes 86 monitored participants and CC BY 4.0. Its dictionary documents the 20:00 boundary, midnight start-of-night BRI label and both binary quality flags. See [release](https://zenodo.org/records/23263785). Loop participant dates are shifted and roster offsets are fixed. The wearable, glucose and respiratory cohorts are independent. The parquet files written here represent research splits. Training, calibration, production permissions and clinical validation are separate steps.
This release has too few eligible event-bearing people across folds to estimate out-of-person classifier performance. Defer classifier fitting and report retrospective event windows. Evaluate SpO2 forecasting experimentally on observed sessions, with participant-level uncertainty.
Raw Loop had 306,751 participant-nights with at least one qualifying observation, of which 65,382 failed hourly coverage. 28,935 nights contained an internal gap over 30 minutes. 878,470 occupied five-minute slots had conflicting values.

~~~
                   file      rows  people  ids_outside_roster  missing_time_or_primary_value  with_record_offset           unit_counts
0  LOOPDeviceBasal1.txt  19156089     844                   0                           9565              162810                    {}
1  LOOPDeviceBasal2.txt  19780127     837                   0                           8062              189653                    {}
2  LOOPDeviceBasal3.txt   9365092     732                   0                            923               29641                    {}
3   LOOPDeviceBolus.txt   2722513     845                   0                           1580              154768                    {}
4    LOOPDeviceCGM1.txt  18929697     589                   0                              0             5934248  {'mmol/L': 18929697}
5    LOOPDeviceCGM2.txt  19376707     818                   0                              0             6126952  {'mmol/L': 19376707}
6    LOOPDeviceCGM3.txt  19790343     813                   0                              0             5637456  {'mmol/L': 19790343}
7    LOOPDeviceCGM4.txt  20000000     766                   0                              0             4934627  {'mmol/L': 20000000}
8    LOOPDeviceCGM5.txt  19996500     780                   0                              0             5014169  {'mmol/L': 19996500}
9    LOOPDeviceCGM6.txt  13024901     760                   0                              0             3489681  {'mmol/L': 13024901}
~~~
