"""History-only, fixed-total aggregate LAD allocation. See the registered protocol."""
import argparse
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
from time import perf_counter
import warnings

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
             'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'BLIS_NUM_THREADS'):
    os.environ[name] = '1'
sys.path.insert(0, str(Path('src').resolve()))
sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))

import numpy as np
import pandas as pd
from scipy.optimize import OptimizeWarning
from scipy.special import expit
from sklearn.linear_model import QuantileRegressor
from threadpoolctl import threadpool_info, threadpool_limits

from competitive import load
from final_portfolio import CONFIGS, DATA
from tadq.data import DATE, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits
from tadq.research.accel_micro import eligible_oot
from tadq.research.final_portfolio import fit, infer
from tadq.research.v7 import matrix

OUT = Path('experiments/final_breakthrough/a')
PROTOCOL = OUT/'PROTOCOL.md'
ARCHIVE = Path('experiments/ultimate_final/c/lot_scores.csv')
PAIRED = Path('configs/final_predictive_attack/research.json')
MONTHS = ('2025-05', '2025-06', '2025-07', '2025-08')
FOLDS = (('rolling', '2025-06'), ('rolling', '2025-07'), ('rolling', '2025-08'),
         ('embargo', '2025-07'), ('embargo', '2025-08'))
LIMA = timezone(timedelta(hours=-5))
STOP = datetime(2026, 12, 4, 17, 30, tzinfo=LIMA)
FEATURES = ('risk', 'v7_minus_ebm', 'bernoulli_variance', 'risk_sq',
            'risk_times_disagreement', 'risk_times_variance')
PENALTY = .025
GAIN = .5


def center(v, sizes):
    return v - np.multiply.outer(sizes / sizes.sum(), v.sum(axis=0))


def composition(p, q, lots, k):
    sizes = np.bincount(lots, minlength=k)
    s = np.sqrt(sizes.mean())
    base = aggregate(p, lots, k)
    sums = np.column_stack((base, aggregate(q-p, lots, k), aggregate(p*(1-p), lots, k)))
    x = center(sums, sizes) / s
    return base, sizes, s, np.column_stack((x, center(x[:, :1] * x, sizes)))


def fit_lad(blocks):
    x = np.concatenate([a for a, _ in blocks])
    y = np.concatenate([b for _, b in blocks])
    rms = np.sqrt(np.mean(x*x, axis=0))
    rms[rms < 1e-10] = 1.
    # sklearn weights its median pinball loss by 0.5 relative to absolute loss.
    model = QuantileRegressor(quantile=.5, alpha=PENALTY/2, fit_intercept=False,
                              solver='highs-ds', solver_options={'threads': 1, 'parallel': False})
    with warnings.catch_warnings():
        # SciPy forwards native HiGHS options that are not in its public option list.
        warnings.filterwarnings('ignore', 'Unrecognized options detected.*', OptimizeWarning)
        model.fit(x/rms, y)
    require(np.isfinite(model.coef_).all(), 'Nonfinite LAD fit')
    return (model.coef_/rms,
            dict(rms=rms.tolist(), standardized_coef=model.coef_.tolist(), samples=len(y),
                 train_mae_at_zero=float(np.mean(abs(y))),
                 train_mae_full_step=float(np.mean(abs(y-model.predict(x/rms))))))


def allocate(base, sizes, s, x, coef):
    if coef is None:
        return base.copy(), 1.
    delta = center(x @ coef, sizes) * (GAIN * s)
    inc, dec = delta > 0., delta < 0.
    scalar = min(1., np.min((sizes[inc] - base[inc])/delta[inc], initial=1.),
                 np.min(-base[dec]/delta[dec], initial=1.))
    return np.clip(base + scalar*delta, 0., sizes), float(scalar)


def selftest():
    sizes = np.array([5, 7, 9])
    p = np.linspace(.05, .8, sizes.sum())
    q = np.sqrt(p)
    lots = np.repeat(np.arange(3), sizes)
    b, n, s, x = composition(p, q, lots, 3)
    np.testing.assert_allclose(x.sum(axis=0), 0, atol=1e-13)
    coef = np.arange(1., 7.) * 100
    adj, scalar = allocate(b, n, s, x, coef)
    require(0. <= scalar < 1. and (adj >= 0).all() and (adj <= n).all(), 'Capacity guard failed')
    np.testing.assert_allclose(adj.sum(), b.sum(), atol=1e-13)
    perm = np.array([2, 0, 1])
    adj2, _ = allocate(*composition(p[::-1], q[::-1], perm[lots[::-1]], 3), coef)
    np.testing.assert_allclose(adj2[perm], adj, atol=1e-13)
    np.testing.assert_array_equal(allocate(b, n, s, x, None)[0], b)
    toy_x = np.linspace(-2, 2, 101)[:, None]
    toy_coef, _ = fit_lad([(toy_x, 2*toy_x[:, 0])])
    np.testing.assert_allclose(toy_coef, [2.], atol=1e-9)


def oot_block(p, q, y, k, seeds):
    xs, ys = [], []
    for _, lots, _ in partitions(len(p), k, seeds):
        b, n, s, x = composition(p, q, lots, k)
        xs.append(x)
        ys.append(center(aggregate(y, lots, k)-b, n)/s)
    return np.concatenate(xs), np.concatenate(ys)


def predict(p, q, k, seeds, coef):
    for seed, lots, order in partitions(len(p), k, seeds):
        b, n, s, x = composition(p, q, lots, k)
        a, scalar = allocate(b, n, s, x, coef)
        np.testing.assert_allclose(a.sum(), b.sum(), atol=1e-8, rtol=0.)
        bi, ai = round_counts(b, n), round_counts(a, n)
        require(bi.sum() == ai.sum() == int(np.rint(p.sum())), 'Rounded champion total changed')
        require(coef is not None or np.array_equal(bi, ai), 'Champion fallback changed')
        yield seed, lots, order[:14], b, a, bi, ai, n, scalar


def score(y, k, predictions):
    for seed, lots, ix, b, a, bi, ai, n, scalar in predictions:
        t = aggregate(y, lots, k)
        e, f = abs(bi-t), abs(ai-t)
        return_row = dict(seed=seed, champion_mae14=e[ix].mean(), lad_mae14=f[ix].mean(),
                          champion_mae20=e.mean(), lad_mae20=f.mean(), predicted_total=bi.sum(),
                          actual_total=int(t.sum()), capacity_scalar=scalar,
                          adjusted_lots=np.count_nonzero(bi != ai),
                          mean_abs_adjustment=np.mean(abs(a-b)))
        for name, counts in [('champion', b), ('lad', a)]:
            return_row[f'{name}_centered_mae14'] = abs(center(counts-t, n))[ix].mean()
        for m in ('mae14', 'mae20', 'centered_mae14'):
            return_row[f'delta_{m}'] = return_row[f'lad_{m}'] - return_row[f'champion_{m}']
        yield return_row


def run(out):
    start = perf_counter()
    started = datetime.now(LIMA)
    require(started < STOP, 'Historical run cutoff reached')
    selftest()
    out.mkdir(parents=True, exist_ok=True)
    require(not (out/'manifest.json').exists() and not (out/'paired_results.csv').exists(),
            'Choose a fresh output directory')
    screen, v7, frozen, views, ebm = [json.loads(p.read_text()) for p in CONFIGS]
    paired = json.loads(PAIRED.read_text())
    k = frozen['competition']['lots']
    train_seeds = frozen['partition_seeds']
    seeds = list(range(paired['seed_start'], paired['seed_start'] + paired['partitions']))
    require(k == 20 and seeds == list(range(81927, 82055)) and len(set(train_seeds)) == 10
            and not set(seeds) & set(train_seeds), 'Partition configuration changed')
    require(version('interpret-core') == ebm['ebm_version'], 'EBM version mismatch')
    ebm['threads'] = 1
    paths = [Path(__file__), PROTOCOL, *CONFIGS, PAIRED, ARCHIVE, DATA/'entrenamiento.csv',
             DATA/'diccionario.xlsx', *map(Path, ('scripts/competitive.py', 'src/tadq/data.py',
             'src/tadq/evaluation.py', 'src/tadq/research/final_portfolio.py',
             'src/tadq/research/accel_micro.py', 'src/tadq/research/v7.py'))]
    manifest = dict(status='running', started_lima=started.isoformat(), threads=1, features=FEATURES,
                    penalty=PENALTY, gain=GAIN, train_seeds=train_seeds, paired_seeds=seeds,
                    versions={p: version(p) for p in ('numpy', 'pandas', 'scipy', 'scikit-learn',
                                                      'interpret-core')},
                    sha256={p.as_posix(): sha(p) for p in paths})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    ref = pd.read_csv(ARCHIVE).query("panel == 'historical14' and mode == 'operational' and method == 'ebm_cap'")
    ref = ref.set_index(['protocol', 'month', 'seed'], verify_integrity=True)
    require(len(ref) == len(FOLDS)*len(seeds), 'Archive size changed')
    frame, fields = load(DATA)
    months = frame[DATE].dt.strftime('%Y-%m')
    require(tuple(sorted(months.unique())) == MONTHS, 'Out of allowed May–August history')
    plan = {(protocol, month): (tr, te) for protocol in ('rolling', 'embargo')
            for month, tr, te in splits(frame[DATE], protocol)}
    require(tuple(plan) == FOLDS, 'Frozen fold grid changed')
    groups = {}
    for key, (tr, _) in plan.items():
        groups.setdefault(tuple(sorted(months[tr].unique())), []).append(key)

    oot, logs, results = {}, [], []
    for hist, jobs in groups.items():
        group_start = perf_counter()
        require(datetime.now(LIMA) < STOP, 'No new fits at or after 17:30 Lima')
        source = plan[jobs[0]][0]
        bundle = fit(frame.loc[source, [DATE, Y, *fields]], fields, v7, views['views'], ebm, frozen['seed'])
        for protocol, month in jobs:
            key = protocol, month
            tr, te = plan[key]
            require(tr.equals(source) and not (tr & te).any(), 'Invalid champion source reuse')
            candidates = eligible_oot(month, hist, protocol, MONTHS)
            eligible = [c for c in candidates if c['eligible']]
            blocks = []
            for c in eligible:
                inner = protocol, c['oot_month']
                itr, ite = plan[inner]
                require(not ((itr | ite) & ~tr).any() and not (itr & ite).any()
                        and list(sorted(months[itr].unique())) == c['inner_train_months'],
                        'OOT isolation failed')
                blocks.append(oot[inner])
            x = frame.loc[te, list(fields)]
            bank, diag = infer(bundle, x, screen)
            p = bank['ebm_cap']
            w = diag['quality']
            q = reconcile(expit(np.column_stack(matrix(bundle['d'], x)) @ bundle['beta']), float(p.mean()), w)
            coef, learned = fit_lad(blocks) if blocks and w > 0 else (None, {})
            # Freeze every partition's predictions before the month outcomes are read.
            predictions = list(predict(p, q, k, seeds, coef))
            y = frame.loc[te, Y].to_numpy()
            rows = pd.DataFrame(score(y, k, predictions))
            m = ['mae14', 'mae20', 'predicted_total', 'actual_total']
            expected = ref.loc[key].loc[seeds, m]
            np.testing.assert_allclose(rows[['champion_mae14', 'champion_mae20', *m[2:]]], expected,
                                       atol=1e-11, rtol=0.)
            results.append(rows.assign(protocol=protocol, month=month))
            # Only cache a labeled pseudo-lot block if a later authorized fold needs it.
            if key in {('rolling', '2025-06'), ('rolling', '2025-07')}:
                oot[key] = oot_block(p, q, y, k, train_seeds)
            log = dict(protocol=protocol, month=month, outer_train=hist, oot_candidates=candidates,
                       used_oot=[c['oot_month'] for c in eligible] if coef is not None else [],
                       status='fit' if coef is not None else 'quality_guard' if blocks else 'no_eligible_oot',
                       quality=w, fit=learned, seconds_since_group_start=perf_counter()-group_start)
            logs.append(log)
            print(f'{protocol}/{month}: {log["status"]}, exact archive, '
                  f'MAE14 delta {rows.delta_mae14.mean():+.6f}', flush=True)
            pd.concat(results, ignore_index=True).to_csv(out/'paired_results.csv', index=False)
            (out/'fold_provenance.json').write_text(json.dumps(logs, indent=2), encoding='utf-8')
            del x, predictions
        del bundle

    result = pd.concat(results, ignore_index=True)
    require(len(result) == 5*128 and not result.duplicated(['protocol', 'month', 'seed']).any(),
            'Incomplete paired result')
    summary = result.drop(columns='seed').groupby(['protocol', 'month']).mean(numeric_only=True)
    summary.to_csv(out/'fold_summary.csv')
    rolling = summary.loc['rolling']
    blocks = pd.DataFrame({'rolling': rolling.mean(), 'embargo': summary.loc['embargo'].mean(),
                           'normal': rolling.drop('2025-07').mean()}).T
    blocks.index.name = 'block'
    blocks.to_csv(out/'block_summary.csv')
    manifest.update(status='complete', elapsed_s=perf_counter()-start, replay_fits=len(groups),
                    completed_lima=datetime.now(LIMA).isoformat(), thread_pools=threadpool_info(),
                    outputs={p.name: sha(p) for p in (*out.glob('*.csv'), out/'fold_provenance.json')})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    with threadpool_limits(limits=1):
        run(parser.parse_args().out)
