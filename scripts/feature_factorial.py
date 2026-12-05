"""Frozen V2 centered weights × rounding; same five folds and seeds."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from heuristic_v2_cache import collect, round_counts


def run():
    root = Path('experiments/feature_heuristics/factorial')
    root.mkdir(parents=True)
    rows = []
    frozen = json.loads(Path('experiments/heuristic_v2/a/weights.json').read_text())
    weights = {(r['protocol'], r['month']): r['weights']['centered'] for r in frozen}
    for (protocol, month), (_, panel) in collect(False).items():
        for seed, b, d, _, y, n, o in panel:
            x = b + (weights[protocol, month] - .5) * d
            counts = dict(base=round_counts(b, n), weights=round_counts(x, n),
                          independent=np.clip(np.rint(b), 0, n), both=np.clip(np.rint(x), 0, n))
            errors = {k: abs(v-y)[o].mean() for k, v in counts.items()}
            errors['interaction'] = errors['both'] - errors['weights'] - errors['independent'] + errors['base']
            rows.append(dict(protocol=protocol, month=month, seed=seed, **errors))
    r = pd.DataFrame(rows)
    keys = ['protocol', 'month', 'seed']
    for line, method, col in [('a', 'centered', 'weights'), ('c','independent','independent')]:
        old = pd.read_csv(f'experiments/heuristic_v2/{line}/paired.csv').query('method==@method').set_index(keys)
        np.testing.assert_allclose(r[col], old.loc[r.set_index(keys).index, 'mae14'], atol=1e-12, rtol=0)
    for k in ('weights', 'independent', 'both'):
        r[k] -= r.base
    r.to_csv(root/'paired.csv', index=False)
    cols = ['base', 'weights', 'independent', 'both', 'interaction']
    f = r.groupby(keys[:2])[cols].mean()
    f['both_mc95_halfwidth'] = 1.96*r.groupby(keys[:2]).both.std()/np.sqrt(128)
    f.to_csv(root/'folds.csv')
    print(f.round(5))
    s = pd.concat([r.assign(block=r.protocol), r.query("protocol=='rolling' and month!='2025-07'").assign(block='normal')])
    s = s.groupby('block')[cols].mean()
    s.to_csv(root/'summary.csv')
    print(s.round(6))


if __name__ == '__main__':
    run()
