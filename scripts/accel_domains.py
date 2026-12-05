"""Run E05–E08 on the five frozen historical folds, with v7 macro fixed."""
import argparse
import json
import os
import platform
from pathlib import Path
from time import perf_counter, process_time

# Set before NumPy/SciPy load their runtimes. All fits run serially.
for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
            'BLIS_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'NUMEXPR_MAX_THREADS'):
    os.environ[key] = '2'

import numpy as np
import pandas as pd
import scipy
import sklearn
from scipy.special import expit
from threadpoolctl import threadpool_info, threadpool_limits

from competitive import load
from tadq.data import DATE, Y, sha
from tadq.evaluation import metrics, partitions, reconcile, splits
from tadq.research.accel_domains import fit_environment, fit_soft_experts
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate, fit_design, matrix, quality, transport


METRIC_FIELDS = ['protocol', 'month', 'method', 'family', 'mae', 'rate', 'actual_rate', 'oracle_mae']


def evaluate_fold(train, val, fields, cfg, v7, seeds, expected):
    start = perf_counter(), process_time()
    design = fit_design(train, fields, v7)
    x = np.column_stack(matrix(design, train))
    xv = np.column_stack(matrix(design, val))
    g, _ = pd.factorize(train[DATE], sort=True)
    n_env = int(g.max() + 1)
    y, yt = train[Y].to_numpy(), val[Y].to_numpy()
    actual = float(yt.mean())
    parts = list(partitions(len(val), cfg['lots'], seeds))
    beta, alpha = fit_shared(x, y, g, c=v7['C'])
    z, zv = x @ beta + alpha[g], xv @ beta
    w = quality(design, val, v7)['weight']
    rates = np.bincount(g, weights=y) / np.bincount(g)
    rate = controlled_rate(rates, transport(zv, alpha), w, v7['composition_cap'], .12)
    zv += np.median(alpha)
    rows, runtime, diagnostics = [], [], {}

    def record(method, family, raw, begin, info, status='ok'):
        if raw is None:
            row = dict(mae=None, rate=None, actual_rate=actual, oracle_mae=None)
        else:
            p = reconcile(raw, rate, w)
            po = reconcile(p, actual, 1)
            m = metrics(yt, p, parts, cfg['lots'], probability=False)
            if abs(m['rate'] - rate) > 1e-10:
                raise ValueError(f'{method}: se modificó la tasa macro')
            row = {k: m[k] for k in ('mae', 'rate', 'actual_rate')}
            row['oracle_mae'] = metrics(yt, po, parts, cfg['lots'], probability=False)['mae']
        rows.append(dict(method=method, family=family, **row))
        runtime.append(dict(method=method, family=family, n_environments=n_env, status=status,
                            runtime_s=perf_counter() - begin[0], cpu_s=process_time() - begin[1]))
        diagnostics[method] = info

    record('v7_full', 'control', expit(zv), start, dict(quality_weight=w, macro_rate=rate))
    for field in ('mae', 'rate', 'oracle_mae'):
        if abs(rows[0][field] - expected[field]) > 1e-8:
            raise ValueError(f'v7 no coincide: {field}')

    begin = perf_counter(), process_time()
    blocks = [np.array([design['nums'].index(c) for c in block])
              for block in cfg['soft_gating']['blocks'].values()]
    raw, info = fit_soft_experts(x, y, xv, z, zv, len(design['nums']), blocks, cfg)
    record('E05_soft_gating', 'soft_gating', raw, begin, info)

    begin = perf_counter(), process_time()
    initial = np.r_[beta, np.median(alpha)]
    if n_env == 1:
        # Exactly the same objective as v7 when there is one historical month.
        erm, info = initial, {'reused': 'v7_full'}
    else:
        erm, runs = fit_environment(x, y, g, v7['C'], 'erm', [0.], initial, cfg)
        info = dict(solver=runs)
    erm_raw = expit(xv @ erm[:-1] + erm[-1])
    record('erm_env', 'control', erm_raw, begin, info)

    for method, family, schedule in (
        ('E06_group_dro', 'group_dro', [cfg['dro_temperature']]),
        ('E07_vrex', 'vrex', [cfg['vrex_penalty']]),
        ('E08_irm', 'irm', cfg['irm_penalty_schedule']),
    ):
        begin = perf_counter(), process_time()
        if n_env == 1:
            record(method, family, erm_raw, begin, {'reused': 'erm_env'}, 'single_env_erm')
            continue
        try:
            theta, runs = fit_environment(x, y, g, v7['C'], family, schedule, erm, cfg)
        except RuntimeError as exc:
            if family != 'irm':
                raise
            record(method, family, None, begin, {'failure': str(exc)}, 'solver_failure')
            continue
        record(method, family, expit(xv @ theta[:-1] + theta[-1]), begin, dict(solver=runs))
    return dict(metrics=rows, runtime=runtime, diagnostics=diagnostics)


def atomic(path, text):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    tmp.replace(path)


def run(out, resume, cfg, v7, frozen, files):
    frame, fields = load(Path('datos'))  # Labeled historical file and schema only.
    protocols = list(dict.fromkeys(p for p, _ in cfg['folds']))
    windows = [(p, m, tr, va) for p in protocols for m, tr, va in splits(frame[DATE], p)]
    if [[p, m] for p, m, _, _ in windows] != cfg['folds']:
        raise ValueError('La historia no coincide con los cinco folds congelados')
    ref = pd.read_csv(files[-1]).query('method == "v7_full"').set_index(['protocol', 'month'])
    versions = dict(python=platform.python_version(), numpy=np.__version__, pandas=pd.__version__,
                    scipy=scipy.__version__, sklearn=sklearn.__version__)
    pools = [dict(library=p['internal_api'], threads=p['num_threads']) for p in threadpool_info()]
    if any(p['threads'] > cfg['threads'] for p in pools):
        raise ValueError('Límite de hilos incumplido')
    meta = dict(hashes={p.as_posix(): sha(p) for p in files}, versions=versions, threadpools=pools,
                config=cfg, partition_seeds=frozen['partition_seeds'])
    out.mkdir(parents=True, exist_ok=resume)
    manifest = out / 'manifest.json'
    if resume:
        if json.loads(manifest.read_text(encoding='utf-8')) != meta:
            raise ValueError('Fingerprint distinto; usa otra salida')
    else:
        atomic(manifest, json.dumps(meta, indent=2, allow_nan=False))

    metrics_rows, times = [], []
    for p, m, tr, va in windows:
        checkpoint = out / f'{p}-{m}.json'
        if checkpoint.exists():
            result = json.loads(checkpoint.read_text(encoding='utf-8'))
        else:
            result = evaluate_fold(frame.loc[tr], frame.loc[va], fields, cfg, v7,
                                   frozen['partition_seeds'], ref.loc[p, m])
            atomic(checkpoint, json.dumps(result, indent=2, allow_nan=False))
            print(p, m, round(sum(r['runtime_s'] for r in result['runtime']), 2), flush=True)
        metrics_rows.extend(dict(protocol=p, month=m, **r) for r in result['metrics'])
        times.extend(dict(protocol=p, month=m, **r) for r in result['runtime'])
        atomic(out / 'fold_metrics.csv', pd.DataFrame(metrics_rows, columns=METRIC_FIELDS).to_csv(index=False))
        atomic(out / 'runtime.csv', pd.DataFrame(times).to_csv(index=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('experiments/acceleration/domains'))
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    files = list(map(Path, ['configs/acceleration/domains.json', 'configs/v7.json', 'configs/frozen.json',
                           'scripts/accel_domains.py', 'scripts/competitive.py', 'src/tadq/data.py',
                           'src/tadq/research/accel_domains.py', 'src/tadq/research/regime.py',
                           'src/tadq/research/v7.py', 'src/tadq/research/competitive.py', 'src/tadq/models.py',
                           'src/tadq/evaluation.py', 'datos/entrenamiento.csv', 'datos/diccionario.xlsx',
                           'experiments/v7-summary-v2/fold_metrics.csv']))
    cfg, v7, frozen = [json.loads(p.read_text(encoding='utf-8')) for p in files[:3]]
    if not 1 <= cfg['threads'] <= 2:
        raise ValueError('Máximo dos hilos')
    with threadpool_limits(limits=cfg['threads']):
        run(args.out, args.resume, cfg, v7, frozen, files)


if __name__ == '__main__':
    main()
