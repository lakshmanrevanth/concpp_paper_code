# Coverage run comparison (reference: OnDemCPP (ICRA 2024))

| Measure | OnDemCPP (ICRA 2024) | Ours (first version) | Ours (improved) |
| --- | ---: | ---: | ---: |
| Time to full coverage | 641.0 s | 722.7 s (+13%, worse) | 544.8 s (-15%, better) |
| Cells covered | 117 cells | 105 cells (-10%, worse) | 120 cells (+3%, better) |
| Coverage of reachable cells | 99.2 % | 100.0 % (+1%) | 99.2 % (+0%) |
| Distance driven | 166.2 m | 160.3 m (-4%, better) | 146.6 m (-12%, better) |
| Average speed | 0.259 m/s | 0.222 m/s (-14%, worse) | 0.269 m/s (+4%, better) |
| Time standing still | 216.3 s | 202.8 s (-6%, better) | 191.3 s (-12%, better) |
| Plan requests | 126 | 122 (-3%) | 82 (-35%) |
| Early plan requests (while driving) | 0 | 0 | 59 |
| Planning time, total | 263.4 ms | 45.7 ms (-83%, better) | 103.6 ms (-61%, better) |
| Nav2 goal failures | 4 | 0 (-100%, better) | 2 (-50%, better) |
| Cells skipped | 2 | 0 (-100%, better) | 1 (-50%, better) |
