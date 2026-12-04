# Held-out forecasting benchmark

The table shows mean absolute error averaged equally across participants. Lower is better. Steps use counts, sleep uses minutes, resting HR uses bpm, breathing rate uses breaths/min, SpO2 uses percentage points and glucose uses mmol/L. Glucose pools six hourly estimates per night.

~~~
model                TimesFM  joint_TCN      last  linear_trend    median  validation_selected
task                                                                                          
Heart_Rate_Summary     1.298        NaN     1.194         1.489     1.870                1.194
Sleep_Summary         74.790        NaN    92.955        79.311    70.822               70.822
SpO2                   1.578        NaN     1.930         2.121     1.622                1.637
Steps               4015.826        NaN  4688.381      4478.084  4041.477             3977.974
overnight_glucose      2.043      1.872     2.478         2.186     1.968                1.883
rf_mean                1.103        NaN     1.172         1.147     1.114                1.086
~~~

## Experiment design

All comparisons use the same eligible targets and seven prior observations. Human Rhythms and Loop use the prepared participant train, validation and test assignments. TOLIFE rotates its five participant folds through test and validation. Neural models fit on training participants. The validation_selected column chooses among the median, latest value, tuned local-level filter and task-specific alternatives using validation patient MAE. The local linear trend and the joint six-output glucose TCN are separate experiments. TCN variants use one layer with eight channels or two layers with sixteen channels. Both use five epochs, AdamW and a learning rate of 0.002. TimesFM uses frozen weights. Its seven inputs represent observation order and omit elapsed gap length. For glucose it uses seven readings from the same hour on prior nights; the joint TCN uses all six hours from each prior night. This compares forecasting systems with different input information.

## All metrics

~~~
                                        windows  people        MAE       RMSE  patient_MAE
task               model                                                                  
Heart_Rate_Summary TimesFM                 2283      13     1.2826     1.5940       1.2983
                   last                    2283      13     1.1511     1.4656       1.1942
                   linear_trend            2283      13     1.4416     1.7988       1.4893
                   median                  2283      13     1.8940     2.4779       1.8699
                   validation_selected     2283      13     1.1511     1.4656       1.1942
Sleep_Summary      TimesFM                 2036      13    72.3417    98.6332      74.7895
                   last                    2036      13    89.1965   120.9807      92.9549
                   linear_trend            2036      13    77.1570   103.6389      79.3114
                   median                  2036      13    68.8512    93.4543      70.8218
                   validation_selected     2036      13    68.8512    93.4543      70.8218
SpO2               TimesFM                 1550      48     1.6544     2.2885       1.5782
                   last                    1550      48     1.9677     2.7540       1.9300
                   linear_trend            1550      48     1.8657     2.5430       2.1214
                   median                  1550      48     1.5871     2.2565       1.6223
                   validation_selected     1550      48     1.6120     2.2397       1.6366
Steps              TimesFM                 2767      15  3914.6392  5222.8398    4015.8260
                   last                    2767      15  4574.4626  6138.1881    4688.3805
                   linear_trend            2767      15  4324.7932  5730.0601    4478.0838
                   median                  2767      15  3953.3809  5245.6802    4041.4774
                   validation_selected     2767      15  3878.8194  5133.7132    3977.9745
overnight_glucose  TimesFM               144198     105     1.9629     2.7487       2.0435
                   joint_TCN             144198     105     1.7957     2.5404       1.8722
                   last                  144198     105     2.3632     3.3257       2.4775
                   linear_trend          144198     105     2.1040     2.9146       2.1863
                   median                144198     105     1.8919     2.6669       1.9678
                   validation_selected   144198     105     1.8059     2.5494       1.8835
rf_mean            TimesFM                  632      23     1.2185     1.7567       1.1028
                   last                     632      23     1.3691     1.9732       1.1717
                   linear_trend             632      23     1.2968     1.8150       1.1470
                   median                   632      23     1.2714     1.9328       1.1138
                   validation_selected      632      23     1.2481     1.7579       1.0862
~~~

Per-window predictions with patient and target timestamps, validation trials, and comparison.csv are in data/forecast_benchmark. Results apply to this short context and these research cohorts. No clinical alert or intervention outcome was evaluated.
