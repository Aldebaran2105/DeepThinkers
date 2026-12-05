"""Offline research simulation on aggregates. Not an application component."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def losses(capacity, demand, under, over):
    return under*np.maximum(demand-capacity, 0)+over*np.maximum(capacity-demand, 0)


def choose(demand, weights, under, over):
    # Exact for integer capacity: convex expected and worst-case piecewise linear losses.
    capacities = np.arange(int(np.ceil(max(demand)))+1)
    table = losses(capacities[:, None], demand, under, over)
    regrets = table-table.min(axis=0)
    return int(capacities[(table @ weights).argmin()]), int(capacities[regrets.max(axis=1).argmin()])


def allocate(demand, weights, value, cost, limit, budget):
    # Separable declining expected marginal utility, unit capacity; deterministic tie handling.
    x = np.zeros(len(limit), dtype=int)
    for _ in range(budget):
        marginal = (weights @ np.clip(demand-x, 0, 1))*value-cost
        marginal[x >= limit] = -np.inf
        j = marginal.argmax()
        if marginal[j] <= 0: break
        x[j] += 1
    return x


def simulate(out, cfg):
    prev = Path('experiments/final_competitive_research/portfolio')
    data = pd.read_csv(prev/'fold_metrics.csv').set_index(['protocol', 'month', 'method'])
    observed = data.xs('v7', level='method').actual_rate
    month_actual = observed.xs('rolling').to_dict()
    june_diag = json.loads((prev/'rolling-2025-06.json').read_text())['diagnostic']
    # June rolling has one source (May); transported anchor can differ from May prevalence.
    hist_table = pd.read_csv('experiments/grand_final/historical_prevalence.csv').set_index('month')
    hist = hist_table.rate.to_dict()
    assert np.isclose(hist['2025-05'], 0.1815592896867405)
    assert all(np.isclose(hist[k], v) for k, v in month_actual.items()) and june_diag['quality'] == 1
    delta = np.array(cfg['offsets_pp'])/100
    weights = np.array(cfg['weights'])
    rows = []
    for protocol, month in observed.index:
        N = hist_table.at[month, 'n']
        historical = np.median([r for m, r in hist.items() if (pd.Period(month)-pd.Period(m)).n > int(protocol=='embargo')])
        actual = observed[protocol, month]
        v7, ebm = (data.loc[(protocol, month, k), 'rate'] for k in ('v7','ebm_cap'))
        for q in cfg['capture']:
            for u, o in cfg['cost_pairs']:
                forecast = q*N*np.clip(ebm+delta, 0, 1)
                probabilistic, robust = choose(forecast, weights, u, o)
                capacities = {'historical_median': round(q*N*historical), 'v7_point': round(q*N*v7),
                              'ebm_cap_point': round(q*N*ebm), 'scenario_median': round(forecast[1]),
                              'newsvendor': probabilistic, 'minimax_regret': robust}
                for offset in delta:
                    realized = q*N*np.clip(actual+offset, 0, 1)
                    best = min(losses(c, realized, u, o) for c in (np.floor(realized), np.ceil(realized)))
                    for method, C in capacities.items():
                        loss = losses(C, realized, u, o)
                        rows.append(dict(protocol=protocol, month=month, capture=q, under=u, over=o,
                                         truth_offset_pp=offset*100, method=method, capacity=C,
                                         operational_demand=realized, idle=max(C-realized,0), unserved=max(realized-C,0),
                                         cost=loss, ex_post_regret=loss-best))
    pd.DataFrame(rows).to_csv(out/'simulated_business_value.csv', index=False)
    d = np.array(cfg['synthetic_segment_opportunity'])*cfg['segment_capture']
    value, cost, limit = (np.array(cfg[k]) for k in ('segment_value', 'segment_cost','segment_limits'))
    budget = cfg['budget']
    x = allocate(d, weights, value, cost, limit, budget)
    fixed = np.full(len(x), budget//len(x)).clip(max=limit)
    pd.DataFrame([dict(policy=name, segment=i+1, capacity=a[i], expected_served=weights @ np.minimum(a[i], d[:, i]),
                       expected_net=(weights @ np.minimum(a[i], d[:, i]))*value[i]-cost[i]*a[i])
                  for name, a in [('equal_with_limits', fixed), ('optimized', x)] for i in range(len(x))]
                 ).to_csv(out/'synthetic_allocation.csv', index=False)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(parents=True)
    simulate(a.out, json.loads(Path('configs/grand_final/scenarios.json').read_text()))
