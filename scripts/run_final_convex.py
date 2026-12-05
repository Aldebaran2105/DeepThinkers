"""Execute only A/D on the five historical folds and exact synthetic controls."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from competitive import load
from tadq.data import DATE, Y, sha
from tadq.evaluation import aggregate, partitions, reconcile, splits
from tadq.research.final_convex import (
    MAIN_PENALTY, NEGATIVE_CLIP, PENALTIES, PROFILE_TOLERANCE, sensitivity, variants,
)
from tadq.research.final_convex_controls import synthetic_controls
from tadq.research.final_convex_views import prepare


OUT = Path('experiments/final_competitive_research/convex')
FOLDS = [('rolling', '2025-06'), ('rolling', '2025-07'), ('rolling', '2025-08'),
         ('embargo', '2025-07'), ('embargo', '2025-08')]
COLS = ['protocol', 'month', 'method', 'rate', 'actual_rate', 'mae', 'oracle_mae']


def evaluate(y, rates, raw, weight, seeds, k):
    lots = [lot for _, lot, _ in partitions(len(y), k, seeds)]
    truth = [aggregate(y, lot, k) for lot in lots]

    def mae(probability):
        return float(np.mean([abs(aggregate(probability, lot, k) - observed).mean()
                              for lot, observed in zip(lots, truth)]))

    actual = float(y.mean())
    for method, rate in rates.items():
        p = reconcile(raw, rate, weight)
        oracle = reconcile(p, actual, 1)
        yield dict(method=method, rate=float(p.mean()), actual_rate=actual, mae=mae(p), oracle_mae=mae(oracle))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    out = args.out
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f'Use un directorio nuevo: {out}')
    out.mkdir(exist_ok=True, parents=True)
    paths = list(map(Path, ['configs/v7.json', 'configs/frozen.json', 'configs/autonomous/screen.json',
                           'configs/multisource/screen.json']))
    v7, frozen, autonomous, multisource = [json.loads(p.read_text()) for p in paths]
    data = Path('datos')
    deps = list(map(Path, ['scripts/competitive.py', 'src/tadq/data.py', 'src/tadq/evaluation.py',
                          *[f'src/tadq/research/{n}.py' for n in ('final_convex', 'final_convex_controls',
                             'final_convex_views', 'multisource', 'regime', 'v7')]]))
    inputs = paths + [Path('scripts/run_final_convex.py'), data/'entrenamiento.csv', data/'diccionario.xlsx', *deps]
    manifest = dict(blocks=['A', 'D'], folds=FOLDS, seed=frozen['seed'], seeds=frozen['partition_seeds'],
                    lots=20, penalties=PENALTIES, main_penalty=MAIN_PENALTY, negative_clip=NEGATIVE_CLIP,
                    hull_tolerance=PROFILE_TOLERANCE, hashes={p.as_posix(): sha(p) for p in inputs})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    pd.DataFrame(synthetic_controls()).to_csv(out/'synthetic_controls.csv', index=False)
    frame, fields = load(data)
    folds = [(protocol, month, i, j) for protocol in ('rolling', 'embargo')
             for month, i, j in splits(frame[DATE], protocol)]
    if [(p, m) for p, m, _, _ in folds] != FOLDS:
        raise ValueError(f'Historical fold mismatch: {[(p, m) for p, m, _, _ in folds]}')
    rows, diagnostics, checks = [], [], []
    with threadpool_limits(limits=2):
        for protocol, month, i, j in folds:
            key = dict(protocol=protocol, month=month)
            target = frame.loc[j].drop(columns=Y)
            reps, months, raw, anchor, weight = prepare(frame.loc[i], target, fields, v7, autonomous['views'],
                                                        frozen['seed'], multisource['reference_fraction'])
            rates = {'v7': anchor}
            for rep, moments in reps.items():
                for name, rate, fit in variants(*moments):
                    method = f'{rep}_{name}'
                    rates[method] = rate
                    if fit is not None:
                        diagnostics.append(key | dict(method=method, rate=rate,
                            source_months=','.join(months), q_negative=json.dumps(fit.negative_mass.tolist()),
                            q_positive=json.dumps(fit.positive_mass.tolist()),
                            residual_l2=fit.residual_l2, objective=fit.objective))
                for check in sensitivity(*moments):
                    if 'source_index' in check:
                        check['source_month'] = months[check.pop('source_index')]
                    checks.append(key | dict(representation=rep) | check)
            # Labels first enter here. All arms use the same micro and quality guard.
            rows.extend(key | row for row in evaluate(frame.loc[j, Y].to_numpy(), rates, raw, weight,
                                                       frozen['partition_seeds'], manifest['lots']))
            print(protocol, month, len(rates), 'methods', flush=True)
    pd.DataFrame(rows, columns=COLS).to_csv(out/'fold_metrics.csv', index=False)
    pd.DataFrame(diagnostics).to_csv(out/'qp_diagnostics.csv', index=False)
    pd.DataFrame(checks).to_csv(out/'sensitivity.csv', index=False)


if __name__ == '__main__':
    main()
