# Final research model selection

Rank-eight LoRA adapted the point projection in TimesFM 2.5 separately for each task and TOLIFE fold. The backbone was frozen. Each fit used one random pass over up to 8,192 training windows (seed 40), batches up to 64, AdamW 0.001 and absolute error. This is a bounded head-tuning experiment. Forecast ranking uses validation participant-average MAE. Monitoring ranking uses validation persistence F1 on overlapping measurement-defined windows. Previous experiments already inspected these internal holdouts.

## Frozen and adapted TimesFM on held-out participants

~~~
                         MAE                   F1             
model                TimesFM TimesFM_LoRA TimesFM TimesFM_LoRA
signal                                                        
Heart_Rate_Summary     1.302        1.276   0.937        0.936
Sleep_Summary         74.956       71.593   0.685        0.672
SpO2                   1.539        1.539   0.761        0.761
Steps               4020.780     3963.124   0.814        0.813
glucose                2.133        2.034   0.708        0.712
rf_mean                1.113        1.113   0.831        0.831
~~~

## Validation selection by MAE

~~~
            signal            model  MAE_validation  MAE_test
Heart_Rate_Summary             last           1.052     1.194
     Sleep_Summary              TCN          69.935    67.254
              SpO2           kalman           1.487     1.487
             Steps              TCN        3609.397  3838.235
           glucose              TCN           1.936     1.870
           rf_mean StateTransformer           1.078     1.076
~~~

## Validation selection by F1

~~~
            signal            model  F1_validation  F1_test
Heart_Rate_Summary             last          0.956    0.936
     Sleep_Summary          TimesFM          0.711    0.685
              SpO2          TimesFM          0.761    0.761
             Steps             last          0.767    0.808
           glucose StateTransformer          0.761    0.716
           rf_mean             last          0.834    0.834
~~~

## External rehabilitation steps

~~~
           model  people    n      MAE  coverage
            last      44 1945 2338.109     0.977
          median      44 1945 1977.882     0.977
          kalman      44 1945 1960.896     0.982
           trend      44 1945 2353.767     0.982
         TimesFM      44 1945 2009.382     0.980
             TCN      44 1945 1982.079     0.980
StateTransformer      44 1945 1980.968     0.978
    TimesFM_LoRA      44 1945 1975.634     0.979
~~~

Adapters and full comparison CSV live under data/forecast_benchmark. For TOLIFE the five adapters are research fold fits. The SpO2 target is session-indexed. Forecast selection is distinct from tracking a personal baseline, and persistence is not a clinical endpoint.

## Export bundle

The [executed notebook](../machine-learning/07_final_model_export.ipynb) verified offline loading of 13 routes. The [bundle](../models/forecast/) contains five trained weights, the manifest, loader and evaluation results. Git ignores the local TimesFM checkpoint directory. FastAPI loading and automatic provisioning remain in [Phase 11](tracker.md#phase-11---model-exports-and-fastapi-inference).
