# Personal trend and forecast selection

Matched glucose comparison on 105 people and 24,033 nights. Patient-average MAE was 2.143 mmol/L for TimesFM and 1.872 for the joint TCN. Paired participant bootstrap 95% interval for TimesFM minus TCN was [0.241, 0.304]. Both consumed seven complete prior profiles. TimesFM serialized six hours per night with implicit daytime gaps.

## Personal monitoring replay

Freeze the median and scaled median absolute deviation of each person's first seven readings. At later cutoffs, forecast whether the next observation stays on the same side of the reference band after two successive departures. Count overlapping windows. These are measurement-defined persistence labels, not independent clinical events. The last-reading rule always predicts continuation after two departures, giving recall 1 by construction. Direction below means agreement on above/equal/below the frozen median. Coverage is patient-averaged empirical coverage of symmetric nominal 90% prediction intervals sized on separate validation participants. Width is in original signal units. Fixed radii do not respond to individual gaps. The SpO2 slope variant uses a one-day projection at the next observed session.

The local level filter updates the personal level across elapsed days. The trend filter also updates slope. For glucose, independent hour-specific states capture personal overnight seasonality. All filters update chronologically with actual past data. The glucose filter replay excludes one additional warmup observation versus the matched neural benchmark. Tests verified future perturbations leave earlier replay outputs unchanged, the reference stays fixed, gaps interrupt persistence and neural forecast targets match exactly.

## Comparison

~~~
            signal  model      MAE  coverage90     width  direction    tp    fp   fn  precision  recall
Heart_Rate_Summary   last    1.194       0.912     4.000      0.794  1207   164    0      0.880   1.000
Heart_Rate_Summary  level    1.742       0.898     7.030      0.748  1087   115  120      0.904   0.901
Heart_Rate_Summary median    1.879       0.932     8.000      0.689  1069   126  138      0.895   0.886
Heart_Rate_Summary  trend    1.828       0.890     7.431      0.745  1125   134   82      0.894   0.932
     Sleep_Summary   last   92.888       0.902   410.000      0.590   137   124    0      0.525   1.000
     Sleep_Summary  level   67.690       0.900   291.555      0.661   109    80   28      0.577   0.796
     Sleep_Summary median   71.033       0.903   306.000      0.645   107    88   30      0.549   0.781
     Sleep_Summary  trend   72.467       0.898   315.342      0.632   121    92   16      0.568   0.883
              SpO2   last    1.905       0.901     8.435      0.443   182   116    0      0.611   1.000
              SpO2  level    1.468       0.856     6.520      0.470   162    89   20      0.645   0.890
              SpO2 median    1.544       0.888     6.435      0.446   148    73   34      0.670   0.813
              SpO2  trend    1.701       0.828     7.006      0.455   174   103    8      0.628   0.956
             Steps   last 4700.160       0.901 20549.800      0.630   499   237    0      0.678   1.000
             Steps  level 3891.688       0.891 16241.338      0.646   430   126   69      0.773   0.862
             Steps median 4044.710       0.891 16966.800      0.629   438   146   61      0.750   0.878
             Steps  trend 4146.043       0.892 17000.698      0.627   452   169   47      0.728   0.906
    hourly_glucose   last    2.470       0.895    11.000      0.639 15046 11663    0      0.563   1.000
    hourly_glucose  level    1.912       0.896     8.127      0.682 12163  6729 2883      0.644   0.808
    hourly_glucose median    1.977       0.897     8.669      0.669 12616  7605 2430      0.624   0.838
    hourly_glucose  trend    2.027       0.895     8.724      0.670 13113  8327 1933      0.612   0.872
           rf_mean   last    1.189       0.917     5.653      0.647   136    54    0      0.716   1.000
           rf_mean  level    1.100       0.941     5.317      0.632   118    35   18      0.771   0.868
           rf_mean median    1.120       0.895     5.295      0.593   115    36   21      0.762   0.846
           rf_mean  trend    1.124       0.937     5.617      0.634   125    43   11      0.744   0.919
~~~

## Candidates for training

Use a local level state for resting HR monitoring and the last measured HR as the next-day forecast reference. Use local level for sleep and steps. Take the nightly local linear trend forward for respiratory monitoring when recall matters, retaining the level-only comparison. Keep elapsed-time local level experimental for SpO2 and recalibrate its intervals. For glucose keep hour-specific states for monitoring and the joint TCN as forecast candidate. COPD has too few eligible events for classifier selection. These are exploratory choices on previously inspected held-out participants. Reserve fresh participants for confirmation. No care escalation thresholds or clinical utility were validated.
