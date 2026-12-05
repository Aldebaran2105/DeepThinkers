"""Run only final competitive research block B, on historical data."""

import argparse
import json
import platform
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.spatial.distance import cdist
from scipy.special import expit
from sklearn.kernel_approximation import RBFSampler
from threadpoolctl import threadpool_limits

from competitive import load
from final_jcpot import cluster, solve, source_atoms
from run_v7 import stress_cases
from run_v8 import evaluate
from tadq.data import DATE, Y, sha
from tadq.evaluation import metrics, partitions, reconcile, splits
from tadq.research.multisource import project
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate, fit_design, matrix, quality


OUT = Path('experiments/final_competitive_research/transport')
FOLDS = [('rolling', f'2025-{m:02d}') for m in (6, 7, 8)] + [
    ('embargo', f'2025-{m:02d}') for m in (7, 8)]
PARAMS = dict(source_atoms_per_class=24, target_codebook=96, epsilon_fraction=.05,
              solver_max_iter=3000, solver_tol=1e-8, threads=2, shrink=.25, cap=.003,
              lots=20, rff_components=32, rff_gamma_numerator=.5)
STRESS = ('mask6_exact', 'scale_income', 'covariate_mix', 'shock_intercept', 'low_demand')
METHODS = ('v7', 'rff_median_direct', 'rff_median_cap', 'jcpot_direct', 'jcpot_cap')
SRC_DEPS = ('__init__.py', 'data.py', 'delivery.py', 'evaluation.py', 'models.py',
            'research/competitive.py', 'research/mixture.py',
            'research/multisource.py', 'research/regime.py', 'research/v7.py', 'research/v8.py')


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False, default=lambda x: x.item()) + '\n',
                    encoding='utf-8')


def fit_predictor(train, fields, views, v7, seed):
    y = train[Y].to_numpy()
    g, months = pd.factorize(train[DATE].dt.to_period('M').astype(str), sort=True)
    d = fit_design(train, fields, v7)
    a = np.column_stack(matrix(d, train))
    beta, alpha = fit_shared(a, y, g, c=v7['C'])
    hist = np.bincount(g, weights=y) / np.bincount(g)
    ix_views = []
    for cols in views.values():
        ix = [d['nums'].index(c) for c in cols]
        ix_views.append(ix + [j + len(d['nums']) for j in ix])

    def geometry(x):
        # Each numeric+missing view contributes a mean squared distance.
        return np.column_stack([x[:, ix] / np.sqrt(len(ix)) for ix in ix_views])

    a_ot = geometry(a)
    domains = [source_atoms(a_ot[g == j], y[g == j], PARAMS['source_atoms_per_class'], seed)
               for j in range(len(months))]
    codebook = cluster(a_ot, PARAMS['target_codebook'], seed)
    costs = [cdist(s, codebook.cluster_centers_, 'sqeuclidean') for s, _, _ in domains]
    epsilon = max(1e-8, PARAMS['epsilon_fraction'] * float(np.median(np.concatenate(costs))))
    labels, mass = zip(*[(c, q) for _, c, q in domains])

    # Matched moment baseline, same v7 micro, reference months, views and cap.
    samplers = [RBFSampler(gamma=PARAMS['rff_gamma_numerator'] / (len(ix) / 2),
                           n_components=PARAMS['rff_components'], random_state=seed).fit(a[:, ix])
                for ix in ix_views]

    def map_rff(x):
        return np.column_stack([s.transform(x[:, ix]) for ix, s in zip(ix_views, samplers)])

    rff = map_rff(a)
    refs = np.array([[rff[(g == j) & (y == c)].mean(axis=0) for c in (0, 1)]
                     for j in range(len(months))])

    def predict(frame):
        x = np.column_stack(matrix(d, frame))
        w = quality(d, frame, v7)['weight']
        z = x @ beta
        raw = expit(z + np.median(alpha))
        anchor = controlled_rate(hist, np.array([expit(z + h).mean() for h in alpha]), w, .005, .12)
        diag = dict(quality=w, anchor=anchor, epsilon=epsilon, target_atoms=0,
                    status='quality_stop', iterations=0, raw_rate=None, row_l1=None,
                    column_l1=None, rff_rate=None, rff_status='quality_stop')
        rates = dict.fromkeys(METHODS, anchor)
        if w:
            counts = np.bincount(codebook.predict(geometry(x)), minlength=codebook.n_clusters)
            keep = counts > 0
            sol = solve([c[:, keep] for c in costs], labels, mass, counts[keep] / len(frame),
                        epsilon, max_iter=PARAMS['solver_max_iter'], tol=PARAMS['solver_tol'])
            estimate = float(sol.proportions[1])
            diag.update(status='ok' if sol.converged else 'nonconverged', raw_rate=estimate,
                        iterations=sol.iterations, row_l1=sol.row_l1, column_l1=sol.column_l1,
                        target_atoms=int(keep.sum()))
            target_rff = map_rff(x).mean(axis=0)
            rff_rate = float(np.median([project(pair, target_rff)[0] for pair in refs]))
            diag['rff_status'] = 'ok' if np.isfinite(rff_rate) else 'degenerate'
            diag['rff_rate'] = rff_rate if np.isfinite(rff_rate) else None
            for name, rate, valid in (('jcpot', estimate, sol.converged),
                                      ('rff_median', rff_rate, np.isfinite(rff_rate))):
                if valid:
                    delta = rate - anchor
                    rates[f'{name}_direct'] = anchor + w * delta
                    rates[f'{name}_cap'] = anchor + w * np.clip(PARAMS['shrink'] * delta,
                                                               -PARAMS['cap'], PARAMS['cap'])
        return {m: reconcile(raw, rate, w) for m, rate in rates.items()}, diag

    info = dict(sources=months.tolist(), source_rates=hist.tolist(),
                source_atoms_per_month=[len(c) for c in labels], target_codebook_size=codebook.n_clusters)
    return predict, info


def fold(train, val, fields, views, v7, frozen, protocol, month):
    start = perf_counter()
    key = dict(protocol=protocol, month=month)
    predict, info = fit_predictor(train, fields, views, v7, frozen['seed'])
    fitted_seconds = perf_counter() - start
    frame, y = val.drop(columns=Y), val[Y].to_numpy()
    lots = list(partitions(len(val), PARAMS['lots'], frozen['partition_seeds']))
    preds, diag = predict(frame)
    clean = []
    for method, p in preds.items():
        reason = (diag['status'] if method.startswith('jcpot') else
                  diag['rff_status'] if method.startswith('rff') else 'ok')
        clean.append(key | dict(method=method, n=len(y), quality=diag['quality'], fallback=reason != 'ok',
                                **evaluate(y, p, lots)))
    diagnostics = [key | dict(scenario='clean', **info, **diag)]
    stress = []
    if protocol == 'rolling':
        for name, f, labels, _, _ in stress_cases(frame, y, preds['v7'], fields, frozen['seed']):
            if name not in STRESS:
                continue
            pred, ds = (preds, diag) if f is frame else predict(f)
            diagnostics.append(key | dict(scenario=name, **info, **ds))
            for method, p in pred.items():
                ev = metrics(labels, p, lots, PARAMS['lots'], probability=False)
                stress.append(key | dict(scenario=name, method=method, quality=ds['quality'],
                                         mae=ev['mae'], rate=ev['rate'], actual_rate=ev['actual_rate']))
    return dict(rows=clean, diagnostics=diagnostics, stress=stress,
                runtime=key | dict(fit_seconds=fitted_seconds, seconds=perf_counter()-start))


def summarize(out, checkpoints):
    def table(key):
        return pd.DataFrame([row for ck in checkpoints for row in ck[key]])

    clean = table('rows')
    if (set(zip(clean.protocol, clean.month)) != set(FOLDS) or
            len(clean) != len(FOLDS) * len(METHODS) or
            clean.duplicated(['protocol', 'month', 'method']).any()):
        raise ValueError('Incomplete historical metrics')
    clean['abs_error_pp'] = 100 * clean.abs_rate_error
    clean['delta_mae_v7'] = clean.mae - clean.groupby(['protocol', 'month']).mae.transform(
        lambda x: x[clean.method[x.index] == 'v7'].item())
    clean.to_csv(out/'fold_metrics.csv', index=False)
    panels = {'rolling': clean.protocol.eq('rolling'), 'normal': clean.protocol.eq('rolling') &
              clean.month.ne('2025-07'), 'shock': clean.protocol.eq('rolling') & clean.month.eq('2025-07'),
              'embargo': clean.protocol.eq('embargo')}
    agg = pd.concat([clean.loc[mask].groupby('method').agg(
        folds=('mae', 'size'), mae=('mae', 'mean'), worst_mae=('mae', 'max'),
        delta_mae_v7=('delta_mae_v7', 'mean'), abs_error_pp=('abs_error_pp', 'mean'),
        oracle_mae=('oracle_mae', 'mean'), fallbacks=('fallback', 'sum')).assign(panel=panel).reset_index()
        for panel, mask in panels.items()], ignore_index=True)
    agg.to_csv(out/'aggregate.csv', index=False)
    stress = table('stress')
    stress['delta_mae_v7'] = stress.mae - stress.groupby(['month', 'scenario']).mae.transform(
        lambda x: x[stress.method[x.index] == 'v7'].item())
    stress.to_csv(out/'stress.csv', index=False)
    stress.groupby(['scenario', 'method']).agg(
        folds=('mae', 'size'), mae=('mae', 'mean'), delta_mae_v7=('delta_mae_v7', 'mean'),
        worst_delta_v7=('delta_mae_v7', 'max')).to_csv(out/'stress_aggregate.csv')
    table('diagnostics').to_csv(out/'diagnostics.csv', index=False)
    pd.DataFrame([ck['runtime'] for ck in checkpoints]).to_csv(out/'runtime.csv', index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT, help='New directory for a reproducibility run')
    out = parser.parse_args().out
    start = perf_counter()
    data = Path('datos')
    configs = list(map(Path, ['configs/frozen.json', 'configs/v7.json', 'configs/autonomous/screen.json']))
    frozen, v7, cfg = [json.loads(p.read_text(encoding='utf-8')) for p in configs]
    deps = configs + [data/'entrenamiento.csv', data/'diccionario.xlsx']
    deps += [Path('scripts')/p for p in ('final_jcpot.py', 'final_jcpot_run.py', 'competitive.py',
                                          'run_v7.py', 'run_v8.py')]
    deps += [Path('src/tadq')/p for p in SRC_DEPS]
    manifest = dict(block='B', status='running', started_utc=datetime.now(timezone.utc).isoformat(),
                    scope='historical training and dictionary only; no official portfolio, Kaggle or submission',
                    folds=FOLDS, seed=frozen['seed'], partition_seeds=frozen['partition_seeds'],
                    parameters=PARAMS, stress=STRESS, views=cfg['views'], methods=METHODS,
                    literature=['https://proceedings.mlr.press/v89/redko19a.html',
                                'https://arxiv.org/html/1803.04899v3#S4.SS2',
                                'https://pythonot.github.io/_modules/ot/bregman/_barycenter.html#jcpot_barycenter'],
                    solver='Weighted prototype JCPOT objective; exact weighted KL projection, not POT API.',
                    python=platform.python_version(), versions={p: version(p) for p in
                    ('numpy', 'pandas', 'scipy', 'scikit-learn', 'threadpoolctl', 'openpyxl')},
                    hashes={p.as_posix(): sha(p) for p in deps})
    out.mkdir(parents=True, exist_ok=False)
    write_json(out/'manifest.json', manifest)
    historical, fields = load(data)
    jobs = [(protocol, month, tr, va) for protocol in ('rolling', 'embargo')
            for month, tr, va in splits(historical[DATE], protocol)]
    if [(protocol, month) for protocol, month, _, _ in jobs] != FOLDS:
        raise ValueError('Unexpected historical split contract')
    checkpoints = []
    with threadpool_limits(limits=PARAMS['threads']):
        for protocol, month, tr, va in jobs:
            result = fold(historical.loc[tr], historical.loc[va], fields, cfg['views'], v7, frozen,
                          protocol, month)
            checkpoints.append(result)
            write_json(out/f'{protocol}-{month}.json', result)
            print(protocol, month, round(result['runtime']['seconds'], 2), flush=True)
    summarize(out, checkpoints)
    manifest.update(status='complete', seconds=perf_counter()-start,
                    output_hashes={p.name: sha(p) for p in sorted(out.iterdir()) if p.name != 'manifest.json'})
    write_json(out/'manifest.json', manifest)


if __name__ == '__main__':
    main()
