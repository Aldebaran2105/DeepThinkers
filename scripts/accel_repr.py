"""Run frozen representation/DFM ablations; only aggregate checkpoints are written."""
import argparse
import json
import os
from pathlib import Path
import platform
import sys
from time import perf_counter, process_time

# Cap native pools before importing numeric libraries, and avoid modifying the venv.
for name in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[name] = '2'
ROOT = Path(__file__).resolve().parents[1]
DEPS = ROOT / 'artifacts/acceleration/deps-torch'
if DEPS.is_dir():
    sys.path.insert(0, str(DEPS))

import numpy as np
import pandas as pd
import scipy
from scipy.special import expit
import sklearn
from sklearn.model_selection import train_test_split
from threadpoolctl import threadpool_limits
import torch

from competitive import load
from run_v7 import stress_cases
from tadq.data import DATE, Y, sha
from tadq.evaluation import metrics, partitions, reconcile, splits
from tadq.research.accel_repr import dfm, fit, reference_moments
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate, fit_design, matrix, quality, transport


def features(design, frame):
    return np.column_stack(matrix(design, frame))


def measure(y, preds, parts, k, prefix):
    rows = []
    for method, (family, p, oracle_core) in preds.items():
        out = metrics(y, p, parts, k, probability=False)
        del out['partitions']
        oracle = reconcile(oracle_core, float(y.mean()), 1)
        rows.append(dict(**prefix, method=method, family=family, **out,
                         oracle_mae=metrics(y, oracle, parts, k, probability=False)['mae']))
    return rows


def predictions(base_raw, base_rate, weight, x, models, references):
    """Compare micro at fixed v7 rate, and DFM at fixed v7 composition."""
    v7 = reconcile(base_raw, base_rate, weight)
    arms = {'v7_full': ('baseline', v7, v7)}
    diag, reused = {}, {}
    for name, ensemble in models.items():
        cache_key = id(ensemble)
        if cache_key not in reused:
            output = [net.predict(x) for net in ensemble]
            scores = np.mean([p for p, _ in output], axis=0)
            micro = reconcile(scores, base_rate, weight)
            embedding = np.column_stack([z for _, z in output]) / np.sqrt(len(ensemble))
            d = dfm(references[name], embedding)
            # Diagnostic unconstrained transport, not a proposal to replace the guard.
            rate = base_rate if d['rate'] is None else d['rate']
            macro = reconcile(base_raw, rate, weight)
            reused[cache_key] = micro, macro, d
        micro, macro, d = reused[cache_key]
        diag[name] = d
        arms[f'{name}_v7_macro'] = ('representation_micro', micro, micro)
        arms[f'dfm_{name}'] = ('representation_dfm', macro, v7)
    return arms, diag


def run_fold(train, val, fields, cfg, v7, frozen, protocol, month):
    started, cpu_started = perf_counter(), process_time()
    y = train[Y].to_numpy()
    g, months = pd.factorize(train[DATE].dt.to_period('M'), sort=True)
    rng = frozen['seed']
    k, seeds = frozen['competition']['lots'], frozen['partition_seeds']
    xval = val[list(fields)]
    ix, ref_ix = train_test_split(np.arange(len(train)), random_state=rng,
                                  test_size=cfg['reference_fraction'], stratify=g*2+y)
    h_rates = np.bincount(g, weights=y) / np.bincount(g)
    base_design = fit_design(train, fields, v7)
    beta, alpha = fit_shared(features(base_design, train), y, g, c=v7['C'])

    def infer_base(frame):
        z = features(base_design, frame) @ beta
        w = quality(base_design, frame, v7)['weight']
        rate = controlled_rate(h_rates, transport(z, alpha), w, v7['composition_cap'], .12)
        return expit(z + np.median(alpha)), rate, w

    v7_s = perf_counter() - started
    design = fit_design(train.iloc[ix], fields, v7)
    x = features(design, train.iloc[ix]).astype(np.float32)
    xref = features(design, train.iloc[ref_ix]).astype(np.float32)
    xt = features(design, xval).astype(np.float32)
    design_s = perf_counter() - started - v7_s
    models, references, fit_runs = {}, {}, []
    for name in cfg['arms']:
        if len(months) == 1 and name != 'mlp':
            models[name], references[name] = models['mlp'], references['mlp']
            continue
        models[name] = []
        for seed in cfg['model_seeds']:
            st, cpu = perf_counter(), process_time()
            model, d = fit(x, y[ix], g[ix], cfg, name, seed)
            fit_runs.append(dict(protocol=protocol, month=month, arm=name, seed=seed,
                                 wall_s=perf_counter()-st, cpu_s=process_time()-cpu, **d))
            models[name].append(model)
        zz = np.column_stack([m.predict(xref)[1] for m in models[name]]) / np.sqrt(len(models[name]))
        references[name] = reference_moments(zz, y[ref_ix], g[ref_ix])
    raw, rate, w = infer_base(xval)
    pred, d = predictions(raw, rate, w, xt, models, references)
    # The first access to target Y in the main fold: outcome assessment only.
    actual = val[Y].to_numpy()
    prefix = dict(protocol=protocol, month=month)
    result = measure(actual, pred, list(partitions(len(val), k, seeds)), k, prefix)
    for row in result:
        if row['family'] == 'representation_micro' and abs(row['rate']-rate) > 1e-10:
            raise ValueError('Cambió la macro fija')

    stress, begin = [], perf_counter()
    if protocol == 'rolling':
        for scenario, frame, observations, size, unequal in stress_cases(
                xval, actual, pred['v7_full'][1], fields, rng):
            if scenario not in cfg['stress']:
                continue
            if size != k or unequal:
                raise ValueError('Escenario no comparable con particiones congeladas')
            inputs = infer_base(frame)
            if frame is xval:  # pure concept shocks retain exactly the same X and predictions
                stress_pred = pred
            else:
                xx = features(design, frame).astype(np.float32)
                stress_pred, _ = predictions(*inputs, xx, models, references)
            stress.extend(measure(observations, stress_pred, list(partitions(len(frame), k, seeds)), k,
                                  prefix | dict(scenario=scenario, quality_weight=inputs[2])))
    for row in result:
        row['quality_weight'] = w
    return dict(metrics=result, stress=stress, fit_runs=fit_runs,
                dfm=[dict(**prefix, arm=a, **diag) for a, diag in d.items()],
                runtime=dict(**prefix, runtime_s=perf_counter()-started, cpu_s=process_time()-cpu_started,
                             v7_fit_s=v7_s, design_s=design_s, stress_s=perf_counter()-begin,
                             train_rows=len(train), repr_fit_rows=len(ix), reference_rows=len(ref_ix),
                             target_rows=len(val), source_months=len(months), threads=cfg['threads']))


def write_json(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False), encoding='utf-8')
    tmp.replace(path)


def export(out, checkpoints):
    records = [json.loads(p.read_text(encoding='utf-8')) for p in checkpoints]
    for key, filename in dict(metrics='fold_metrics', stress='stress_metrics',
                              fit_runs='fit_runtime', dfm='dfm_diagnostics').items():
        pd.DataFrame([row for r in records for row in r[key]]).to_csv(out/f'{filename}.csv', index=False)
    pd.DataFrame([r['runtime'] for r in records]).to_csv(out/'runtime.csv', index=False)
    all_metrics = pd.DataFrame([row for r in records for row in r['metrics']])
    normal = all_metrics[all_metrics.protocol == 'rolling'].assign(
        protocol=lambda x: np.where(x.month == '2025-07', 'rolling_shock', 'rolling_normal'))
    summary = pd.concat([all_metrics, normal]).groupby(['protocol', 'method', 'family'], as_index=False).agg(
        n_folds=('mae', 'size'), mae=('mae', 'mean'), oracle_mae=('oracle_mae', 'mean'),
        abs_rate_error=('abs_rate_error', 'mean'))
    base = summary[summary.method == 'v7_full'].set_index('protocol')
    summary['delta_mae_v7'] = summary.mae - summary.protocol.map(base.mae)
    summary['delta_oracle_mae_v7'] = summary.oracle_mae - summary.protocol.map(base.oracle_mae)
    summary.to_csv(out/'summary.csv', index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT/'experiments/acceleration/representation')
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    start = perf_counter()
    c, v, f = [ROOT/'configs'/n for n in ('acceleration/representation.json', 'v7.json', 'frozen.json')]
    cfg, v7, frozen = [json.loads(p.read_text()) for p in (c, v, f)]
    torch.set_num_threads(cfg['threads'])
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    data = ROOT/'datos'
    ref_path = ROOT/'experiments/v7-summary-v2/fold_metrics.csv'
    paths = [c, v, f, ref_path, Path(__file__).resolve(), data/'entrenamiento.csv', data/'diccionario.xlsx',
             *[ROOT/p for p in ('scripts/competitive.py', 'scripts/run_v7.py', 'src/tadq/data.py',
                                'src/tadq/evaluation.py', 'src/tadq/research/accel_repr.py',
                                'src/tadq/research/autonomous.py', 'src/tadq/research/v7.py',
                                'src/tadq/research/regime.py', 'src/tadq/research/competitive.py')]]
    manifest = dict(hashes={p.relative_to(ROOT).as_posix(): sha(p) for p in paths}, config=cfg,
                    versions=dict(python=platform.python_version(), numpy=np.__version__, pandas=pd.__version__,
                                  scipy=scipy.__version__, sklearn=sklearn.__version__, torch=str(torch.__version__)),
                    partition_seeds=frozen['partition_seeds'])
    args.out.mkdir(parents=True, exist_ok=args.resume)
    mp = args.out/'manifest.json'
    if args.resume:
        if json.loads(mp.read_text(encoding='utf-8')) != manifest:
            raise ValueError('Cambió el manifiesto')
    else:
        write_json(mp, manifest)
    frame, fields = load(data)
    if sorted(map(str, frame[DATE].dt.to_period('M').unique())) != ['2025-05', '2025-06', '2025-07', '2025-08']:
        raise ValueError('Meses históricos inesperados')
    ref = pd.read_csv(ref_path).query("method == 'v7_full'").set_index(['protocol', 'month'])
    done = []
    with threadpool_limits(limits=cfg['threads']):
        for proto, expected in cfg['protocols'].items():
            folds = list(splits(frame[DATE], proto))
            if [m for m, _, _ in folds] != expected:
                raise ValueError('No coinciden los folds congelados')
            for month, tr, va in folds:
                dest = args.out/f'{proto}-{month}.json'
                if not dest.exists():
                    out = run_fold(frame.loc[tr], frame.loc[va], fields, cfg, v7, frozen, proto, month)
                    base = out['metrics'][0]
                    if any(abs(base[k]-ref.loc[(proto, month), k]) > 1e-8 for k in ('mae', 'rate', 'oracle_mae')):
                        raise ValueError('Control v7 no coincide')
                    write_json(dest, out)
                    print(proto, month, round(out['runtime']['runtime_s'], 2), flush=True)
                done.append(dest)
                export(args.out, done)
    print('Tiempo de proceso completo (s):', round(perf_counter()-start, 2), flush=True)


if __name__ == '__main__':
    main()
