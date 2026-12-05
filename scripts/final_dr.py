"""Historical-only G01/G03 benchmark: three rolling and two embargo cuts."""
import argparse
import json
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from tadq.data import CATS, DATE, RESERVED, Y, read_frame, sha
from tadq.evaluation import metrics, partitions, reconcile, splits
from tadq.research.final_dr import Settings, crossfit, synthetic_controls
from tadq.research.v7 import fit_models, infer


ROOT = Path(__file__).resolve().parents[1]
COLUMNS = ['protocol', 'month', 'method', 'rate', 'actual_rate', 'mae', 'oracle_mae']
EXPECTED = [('rolling', '2025-06'), ('rolling', '2025-07'), ('rolling', '2025-08'),
            ('embargo', '2025-07'), ('embargo', '2025-08')]


def evaluate(y, p, oracle_shape, lots, k):
    obs = metrics(y, p, lots, k, probability=False)
    oracle = reconcile(oracle_shape, y.mean(), 1.0)
    return dict(rate=obs['rate'], actual_rate=obs['actual_rate'], mae=obs['mae'],
                oracle_mae=metrics(y, oracle, lots, k, probability=False)['mae'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT/'experiments/final_competitive_research/dr')
    args = parser.parse_args()
    if args.out.exists():
        parser.error('La salida ya existe; usa una ruta nueva.')
    v7_path, frozen_path = ROOT/'configs/v7.json', ROOT/'configs/frozen.json'
    v7, frozen = [json.loads(path.read_text()) for path in (v7_path, frozen_path)]
    book, data = ROOT/'datos/diccionario.xlsx', ROOT/'datos/entrenamiento.csv'
    names = pd.read_excel(book, sheet_name='Diccionario', skiprows=5)['Variable']
    fields = tuple(n for n in names if n not in RESERVED)
    frame = read_frame(data, fields, CATS, labeled=True)
    if not frame[DATE].dt.strftime('%Y-%m').isin(['2025-05', '2025-06', '2025-07', '2025-08']).all():
        raise ValueError('Ventana histórica distinta del protocolo congelado')
    folds = [(protocol, month, source, target) for protocol in ('rolling', 'embargo')
             for month, source, target in splits(frame[DATE], protocol)]
    if [(p, m) for p, m, _, _ in folds] != EXPECTED:
        raise ValueError('No se encontraron los cinco cortes esperados')

    settings = Settings()
    controls = list(synthetic_controls())
    if not all(row['pass_control'] for row in controls):
        raise RuntimeError('Falló un control sintético')
    k, seed = frozen['competition']['lots'], frozen['seed']
    rows, balance, raw_rates, timings = [], [], [], []
    with threadpool_limits(limits=2):
        for protocol, month, i, j in folds:
            start = perf_counter()
            key = dict(protocol=protocol, month=month)
            source, target = frame.loc[i], frame.loc[j, list(fields)]
            shape, rates, diagnostics = crossfit(source, target, fields, v7, seed, settings)
            scores = {name: (reconcile(shape, np.clip(rate, 0, 1), 1.0), shape)
                      for name, rate in rates.items()}
            raw_rates.extend(key | dict(method=name, raw_rate=rate) for name, rate in rates.items())
            balance.extend(key | stat for stat in diagnostics)

            median = source.groupby(DATE)[Y].mean().median()
            uniform = np.full(len(target), median)
            v7_pred, _ = infer(fit_models(source, fields, v7), target, method='v7_full')
            scores.update(median_uniform=(uniform, uniform), v7_full=(v7_pred, v7_pred))
            y = frame.loc[j, Y].to_numpy()
            lots = list(partitions(len(target), k, frozen['partition_seeds']))
            rows.extend(key | dict(method=name, **evaluate(y, p, oracle_shape, lots, k))
                        for name, (p, oracle_shape) in scores.items())
            elapsed = perf_counter() - start
            print(protocol, month, f'{elapsed:.2f}s', flush=True)
            timings.append(key | dict(seconds=elapsed, source_n=len(source), target_n=len(target)))

    args.out.mkdir(parents=True)
    pd.DataFrame(rows, columns=COLUMNS).to_csv(args.out/'fold_metrics.csv', index=False)
    pd.DataFrame(balance).to_csv(args.out/'balance_diagnostics.csv', index=False)
    pd.DataFrame(raw_rates).to_csv(args.out/'raw_rates.csv', index=False)
    pd.DataFrame(controls).to_csv(args.out/'synthetic_controls.csv', index=False)
    inputs = [book, data, v7_path, frozen_path, Path(__file__).resolve(),
              ROOT/'src/tadq/research/final_dr.py', ROOT/'src/tadq/research/v7.py',
              ROOT/'src/tadq/evaluation.py']
    manifest = dict(settings=asdict(settings), seed=seed, partition_seeds=frozen['partition_seeds'],
                    lots=k, folds=timings, hashes={p.relative_to(ROOT).as_posix(): sha(p) for p in inputs})
    (args.out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
