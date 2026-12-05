# Analytics contracts

All routes require bearer-JWT authentication. MOCK estimates are operationally functional synthetic data, not claims of validated live analytics. An unavailable result has `available: false`, `status: "unavailable"`, `value: null`, unit, time, provenance, and assumptions. Do not replace genuinely missing real measurements with zero.

## Dashboard

`GET /api/v1/dashboard/summary` retains the legacy `branch_count`, `simulated_branch_count`, `saturated_count`, `available_count`, `credit_opportunity_total`, `savings`, and `source` keys, and adds occupancy, waiting-ticket, staff, wait-time, sensor-health, alert and recommendation aggregates. `credit_opportunity_total` remains `null`: stored defaults are not validated opportunity. Savings in this dashboard is explicitly `simulated` only when a comparable OR-Tools scenario is available; it is a synthetic cost proxy, not realized savings/profit/revenue. The separate savings endpoint remains unavailable for realized savings.

## Analytical routes

| Method/path | Meaning | Current state |
|---|---|---|
| GET `/api/v1/analytics/occupancy?branch_id=&from=&to=&granularity=raw\|minute\|hour\|day` | Persisted Kalman occupancy, unit `people` | continuous `MOCK`; 24 h retention, history filter and aggregation |
| GET `/api/v1/analytics/queues?branch_id=&from=&to=&limit=` | Persisted Wavetec-like ticket metrics | continuous `MOCK`; separate ticket counts and physical people |
| GET `/api/v1/analytics/opportunity` | Opportunity, unit `score` | unavailable; no validated calculation |
| GET `/api/v1/analytics/savings` | Realized savings, unit `currency` | unavailable; simulation is not savings |
| GET `/api/v1/analytics/privacy` | Telemetry/privacy operations | available when telemetry exists; frames, latency, serialized numeric payload bytes and sensor health; MOCK is identified |
| GET `/api/v1/analytics/model-performance` | Deployed model performance | unavailable; no evaluation artifact configured |

Example unavailable body:

```json
{
  "available": false,
  "status": "unavailable",
  "value": null,
  "unit": "people",
  "time": null,
  "provenance": {"source": "unavailable", "metric": "occupancy"},
  "assumptions": ["Raw sensor values are not a fused occupancy estimate."]
}
```

The simulator derives YOLO and Wavetec observations from one branch latent world and persists both on every five-second tick. Kalman state is `x=[q,a,b]` for physical waiting ticket holders, physical in-service ticket holders, and companions; camera count is `N=q+a+b`, Wavetec provides q/a observations, and offsite virtual tickets are not physical people. Six valid camera observations complete warm-up. Disconnected/invalid camera channels are omitted while valid Wavetec channels continue updating the estimate. A camera total alone cannot identify companions without other sensor information. No values are clipped to branch capacity. Historical MOCK output, live sensor readings and model predictions remain distinct.
