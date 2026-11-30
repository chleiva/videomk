**A. Tiles in view, uploads running, nobody scrolling (30 s, 5 MB/s): the moment the owner was watching his add**

| | before | after |
|---|---|---|
| frames drawn | 1599 | 220 |
| frame p50 / p90 / p99 / max (ms) | 27.3 / 36.6 / 355.5 / 566.9 | 18.3 / 35.0 / 51.0 / 66.9 |
| frames over 32 ms | 20.4 % | 35.0 % |
| frames over 700 ms | 0 | 0 |
| longest main-thread stall | 538 ms | 0 ms |
| stalls over 100 / 200 ms | 16 / 13 | 0 / 0 |
| main thread busy | 69 % | 8 % |
| StrictMode violations on main | 774 | 0 |
| app-language binder calls on main | 23931 | 0 |
| poster decodes on main | 3772 | 0 |
| Media screen recompositions | 1534 | 10 |
| queue state changes | 3408 | 828 |
| Java heap min / max (MB) | 18 / 47 | 10 / 20 |
| native heap at end (MB) | 244 | 60 |
| GCs (blocking) | 32 (0) | 10 (0) |
| CPU avg (% of one core) | 69 | 18 |
| tab switch median (ms) | n/a | n/a |

**B. Scrolling the Media grid and switching tabs for 90 s, 5 MB/s**

| | before | after |
|---|---|---|
| frames drawn | 5228 | 5300 |
| frame p50 / p90 / p99 / max (ms) | 17.3 / 18.6 / 33.4 / 100.7 | 17.4 / 18.6 / 23.4 / 68.9 |
| frames over 32 ms | 1.0 % | 0.4 % |
| frames over 700 ms | 0 | 0 |
| longest main-thread stall | 141 ms | 0 ms |
| stalls over 100 / 200 ms | 1 / 0 | 0 / 0 |
| main thread busy | 17 % | 8 % |
| StrictMode violations on main | 0 | 0 |
| app-language binder calls on main | 0 | 0 |
| poster decodes on main | 0 | 0 |
| Media screen recompositions | 5110 | 46 |
| queue state changes | 9241 | 2156 |
| Java heap min / max (MB) | 9 / 21 | 9 / 20 |
| native heap at end (MB) | 75 | 53 |
| GCs (blocking) | 78 (2) | 23 (1) |
| CPU avg (% of one core) | 33 | 26 |
| tab switch median (ms) | 379 | 254 |

**C. Same, 25 MB/s (a fast Wi-Fi)**

| | before | after |
|---|---|---|
| frames drawn | 5308 | 5261 |
| frame p50 / p90 / p99 / max (ms) | 17.4 / 18.7 / 33.5 / 217.1 | 17.2 / 18.0 / 21.4 / 66.8 |
| frames over 32 ms | 1.0 % | 0.2 % |
| frames over 700 ms | 0 | 0 |
| longest main-thread stall | 197 ms | 0 ms |
| stalls over 100 / 200 ms | 5 / 0 | 0 / 0 |
| main thread busy | 14 % | 8 % |
| StrictMode violations on main | 0 | 0 |
| app-language binder calls on main | 2421 | 0 |
| poster decodes on main | 0 | 0 |
| Media screen recompositions | 1865 | 30 |
| queue state changes | 13394 | 2983 |
| Java heap min / max (MB) | 9 / 27 | 9 / 29 |
| native heap at end (MB) | 44 | 49 |
| GCs (blocking) | 69 (1) | 27 (1) |
| CPU avg (% of one core) | 32 | 24 |
| tab switch median (ms) | 420 | 259 |

**D. Burst: 200 MB/s, 300 videos finish in 45 s**

| | before | after |
|---|---|---|
| frames drawn | 2556 | 2612 |
| frame p50 / p90 / p99 / max (ms) | 17.2 / 18.2 / 33.5 / 117.0 | 17.1 / 17.7 / 20.2 / 250.5 |
| frames over 32 ms | 1.1 % | 0.3 % |
| frames over 700 ms | 0 | 0 |
| longest main-thread stall | 221 ms | 69 ms |
| stalls over 100 / 200 ms | 2 / 1 | 0 / 0 |
| main thread busy | 16 % | 9 % |
| StrictMode violations on main | 25 | 0 |
| app-language binder calls on main | 0 | 0 |
| poster decodes on main | 0 | 0 |
| Media screen recompositions | 1358 | 26 |
| queue state changes | 12709 | 2230 |
| Java heap min / max (MB) | 9 / 20 | 9 / 41 |
| native heap at end (MB) | 77 | 63 |
| GCs (blocking) | 56 (1) | 22 (0) |
| CPU avg (% of one core) | 36 | 27 |
| tab switch median (ms) | 438 | 256 |

**E. 600 photos, 25 MB/s, scrolling and switching tabs for 90 s**

| | before | after |
|---|---|---|
| frames drawn | 5331 | 5327 |
| frame p50 / p90 / p99 / max (ms) | 17.5 / 19.0 / 26.3 / 86.9 | 17.4 / 18.5 / 21.4 / 88.3 |
| frames over 32 ms | 0.7 % | 0.2 % |
| frames over 700 ms | 0 | 0 |
| longest main-thread stall | 69 ms | 50 ms |
| stalls over 100 / 200 ms | 0 / 0 | 0 / 0 |
| main thread busy | 9 % | 7 % |
| StrictMode violations on main | 0 | 0 |
| app-language binder calls on main | 2376 | 0 |
| poster decodes on main | 0 | 0 |
| Media screen recompositions | 486 | 437 |
| queue state changes | 5 | 5 |
| Java heap min / max (MB) | 9 / 22 | 10 / 23 |
| native heap at end (MB) | 45 | 47 |
| GCs (blocking) | 82 (1) | 86 (2) |
| CPU avg (% of one core) | 41 | 40 |
| tab switch median (ms) | 275 | 303 |


