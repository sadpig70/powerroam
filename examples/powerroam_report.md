# PowerRoam Dispatch Report

- **Verdict: VIABLE**
- Jobs: 5 | dispatched: 4 | conditional: 1 | blocked: 0 | leo excluded: 1
- Economic envelope (dispatched): baseline 47.5 − cost 19.75 = **net saving 27.75** (avg margin 0.525)

## Dispatch Plan

| Job | Assigned node | Outcome | Cost | Baseline | Net saving | Margin | Reasons |
|---|---|---|---|---|---|---|---|
| train-batch | solar-desert | realizable | 3.6 | 10 | 6.4 | 0.64 | - |
| render-job | hydro-north | realizable | 3.75 | 7.5 | 3.75 | 0.5 | - |
| lowlat-infer | wind-coast | realizable | 3.4 | 5 | 1.6 | 0.32 | - |
| big-batch | solar-desert | realizable | 9 | 25 | 16 | 0.64 | - |
| thin-job | solar-desert | conditional | 1.8 | 1.9 | 0.1 | 0.0526 | margin_too_thin |

## Evidence Trail

- `train-batch` — 200u budget 500ms baseline 0.05/u -> realizable @ solar-desert; cost 3.6 vs baseline 10; saving 6.4 (margin 0.64)
- `render-job` — 150u budget 100ms baseline 0.05/u -> realizable @ hydro-north; cost 3.75 vs baseline 7.5; saving 3.75 (margin 0.5)
- `lowlat-infer` — 100u budget 20ms baseline 0.05/u -> realizable @ wind-coast; cost 3.4 vs baseline 5; saving 1.6 (margin 0.32)
- `big-batch` — 500u budget 800ms baseline 0.05/u -> realizable @ solar-desert; cost 9 vs baseline 25; saving 16 (margin 0.64)  +leo_excluded
- `thin-job` — 100u budget 500ms baseline 0.019/u -> conditional @ solar-desert; cost 1.8 vs baseline 1.9; saving 0.1 (margin 0.0526) [margin_too_thin]

---

> Ground-PoC dispatch plan only. PowerRoam simulates compute-chases-power dispatch under declared per-node prices and a latency-budget policy and judges the economic envelope; it is not a production scheduler, an SLA commitment, or an orbital-deployment plan, and it does not run jobs.
