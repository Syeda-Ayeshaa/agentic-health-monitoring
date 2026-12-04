# Matched model comparison

Primary selection criterion: lowest validation participant-average MAE for forecasting. For monitoring, compare validation persistence F1 (equal weight on precision and recall). Confirmatory evaluation requires new participants since these held-out cohorts informed earlier project decisions.

## Validation choices by MAE

~~~
            signal            model  MAE_validation  MAE_test
Heart_Rate_Summary             last           1.052     1.194
     Sleep_Summary              TCN          69.935    67.254
              SpO2           kalman           1.487     1.487
             Steps              TCN        3609.397  3838.235
           glucose              TCN           1.936     1.870
           rf_mean StateTransformer           1.078     1.076
~~~

## Validation choices by F1

~~~
            signal            model  F1_validation  F1_test
Heart_Rate_Summary             last          0.956    0.936
     Sleep_Summary          TimesFM          0.711    0.685
              SpO2          TimesFM          0.761    0.761
             Steps             last          0.767    0.808
           glucose StateTransformer          0.761    0.716
           rf_mean             last          0.834    0.834
~~~

## Protocol

All seven candidates use seven past observations, with six hourly values per observation for glucose. TimesFM 2.5 is frozen. The custom hybrid learns a stable diagonal state-space recurrence and feeds its past states and observations into a two-head Transformer encoder. Its residual head predicts the next observation or six-hour profile. TCN and hybrid are fitted only on training participants; epoch selection uses validation participant MAE. Predictions use measurement order; actual gaps affect eligibility but are absent from model inputs. In particular SpO2 is a session-index forecast. Compare elapsed-time monitoring separately.

TOLIFE uses rotating patient folds. Interval radii use validation residuals per output channel at the 90th percentile; evaluate coverage on test. Direction compares predicted and actual movement from the last observation on changed targets. The persistence proxy is a third observation beyond the same side of a frozen personal band after two successive departures. It counts overlapping windows, not clinical events. A latest-reading forecast mechanically achieves full recall for this proxy.

## Held-out results

~~~
            signal            model      MAE  coverage     RMSE     width  direction  precision  recall    F1
Heart_Rate_Summary StateTransformer    1.226     0.843    1.467     4.206      0.549      0.885   0.997 0.938
Heart_Rate_Summary              TCN    1.224     0.851    1.472     4.361      0.529      0.885   0.998 0.938
Heart_Rate_Summary          TimesFM    1.302     0.885    1.595     5.000      0.505      0.890   0.988 0.937
Heart_Rate_Summary           kalman    1.714     0.895    2.213     6.982      0.527      0.896   0.915 0.905
Heart_Rate_Summary             last    1.194     0.912    1.465     4.000      0.000      0.880   1.000 0.936
Heart_Rate_Summary           median    1.879     0.932    2.483     8.000      0.376      0.895   0.886 0.890
Heart_Rate_Summary            trend    1.723     0.875    2.119     6.416      0.431      0.884   0.974 0.927
     Sleep_Summary StateTransformer   67.751     0.908   89.160   299.046      0.728      0.579   0.774 0.662
     Sleep_Summary              TCN   67.254     0.910   88.525   298.148      0.731      0.586   0.693 0.635
     Sleep_Summary          TimesFM   74.956     0.895   98.764   323.000      0.712      0.545   0.920 0.685
     Sleep_Summary           kalman   69.213     0.898   90.819   299.865      0.733      0.565   0.796 0.661
     Sleep_Summary             last   92.888     0.902  120.972   410.000      0.000      0.525   1.000 0.688
     Sleep_Summary           median   71.033     0.903   93.593   306.000      0.650      0.549   0.781 0.645
     Sleep_Summary            trend   85.358     0.900  111.124   369.726      0.626      0.515   0.876 0.649
              SpO2 StateTransformer    1.580     0.889    2.297     6.418      0.714      0.637   0.934 0.757
              SpO2              TCN    2.726     0.905    4.574    10.099      0.606      0.745   0.577 0.650
              SpO2          TimesFM    1.539     0.876    2.278     6.124      0.703      0.625   0.973 0.761
              SpO2           kalman    1.487     0.871    2.179     5.790      0.758      0.664   0.890 0.761
              SpO2             last    1.905     0.901    2.740     7.697      0.000      0.611   1.000 0.758
              SpO2           median    1.544     0.888    2.249     5.697      0.539      0.670   0.813 0.734
              SpO2            trend    1.747     0.849    2.579     6.963      0.634      0.614   0.945 0.745
             Steps StateTransformer 3852.970     0.887 5004.815 16049.624      0.704      0.757   0.888 0.817
             Steps              TCN 3838.235     0.886 4994.603 15821.015      0.706      0.760   0.878 0.815
             Steps          TimesFM 4020.780     0.894 5225.887 17162.200      0.689      0.706   0.962 0.814
             Steps           kalman 3956.477     0.894 5061.135 16406.260      0.704      0.750   0.876 0.808
             Steps             last 4700.160     0.901 6146.452 20549.797      0.000      0.678   1.000 0.808
             Steps           median 4044.710     0.891 5244.374 16966.799      0.615      0.750   0.878 0.809
             Steps            trend 4857.133     0.889 6208.067 20047.473      0.590      0.694   0.938 0.798
           glucose StateTransformer    1.874     0.901    2.540     8.106      0.720      0.660   0.783 0.716
           glucose              TCN    1.870     0.901    2.548     8.165      0.721      0.663   0.781 0.717
           glucose          TimesFM    2.133     0.897    2.921     9.630      0.670      0.611   0.843 0.708
           glucose           kalman    1.952     0.895    2.580     8.343      0.711      0.634   0.825 0.717
           glucose             last    2.470     0.895    3.323    11.000      0.000      0.563   1.000 0.721
           glucose           median    1.977     0.897    2.664     8.669      0.632      0.624   0.838 0.715
           glucose            trend    2.343     0.897    3.114    10.285      0.620      0.574   0.926 0.709
           rf_mean StateTransformer    1.076     0.939    1.735     6.021      0.662      0.746   0.949 0.835
           rf_mean              TCN    2.107     0.846    2.673     7.263      0.609      0.746   0.390 0.512
           rf_mean          TimesFM    1.113     0.931    1.765     4.730      0.669      0.734   0.956 0.831
           rf_mean           kalman    1.089     0.953    1.788     5.704      0.684      0.765   0.860 0.810
           rf_mean             last    1.189     0.917    1.974     4.963      0.000      0.716   1.000 0.834
           rf_mean           median    1.120     0.895    1.938     4.804      0.588      0.762   0.846 0.801
           rf_mean            trend    1.223     0.929    1.951     5.715      0.609      0.749   0.941 0.834
~~~


## External steps transfer

Human Rhythms supplied training and validation data. BarKA-MS supplied held-out next-day step targets. External days require 960 to 1440 recorded step minutes and positive activity. Differences in cohort and device processing may affect transfer.

~~~
           model    n  people      MAE  coverage
            last 1945      44 2338.109     0.977
          median 1945      44 1977.882     0.977
          kalman 1945      44 1960.896     0.982
           trend 1945      44 2353.767     0.982
         TimesFM 1945      44 2009.382     0.980
             TCN 1945      44 1982.079     0.980
StateTransformer 1945      44 1980.968     0.978
~~~
## Selection before TimesFM adaptation

The six-signal benchmark selected the TCN for sleep, steps and glucose point forecasts, the compact state-space Transformer for respiratory rate, the local-level Kalman filter for SpO2 and persistence as the resting-HR forecast reference. Frozen TimesFM was the validation persistence candidate for sleep and SpO2. BarKA-MS steps favored Kalman on external replay. Personal monitoring and point forecasts have separate objectives.
Before fine-tuning we selected the TCN for sleep, steps and glucose forecasts, the hybrid state-space Transformer for breathing rate, and a Kalman model for SpO2. Latest HR was the point reference alongside personal state monitoring. Frozen TimesFM was the sleep persistence candidate. Kalman performed best for external rehabilitation steps.
