"""Final ensemble E: fixed, source-percentile disagreement tempering."""
import argparse
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
from time import perf_counter

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
             'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[name] = '1'
sys.path.insert(0, str(Path('src').resolve()))
sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.metrics import log_loss
from threadpoolctl import threadpool_info, threadpool_limits

from competitive import load
from tadq.data import DATE, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits
from tadq.research.final_portfolio import fit, infer
from tadq.research.v7 import matrix

OUT = Path('experiments/ensfinal/e')
DATA = Path('datos')
ARCHIVE = Path('experiments/ultimate_final/c/lot_scores.csv')
CONFIGS = tuple(map(Path, ('configs/final_competitive_research/screen.json', 'configs/v7.json',
                           'configs/frozen.json', 'configs/autonomous/screen.json',
                           'configs/acceleration/micro.json',
                           'configs/final_predictive_attack/research.json')))
LIMA = timezone(timedelta(hours=-5))
STOP = datetime(2026, 12, 4, 17, 10, tzinfo=LIMA)
FOLDS = (('rolling', '2025-06'), ('rolling', '2025-07'), ('rolling', '2025-08'),
         ('embargo', '2025-07'), ('embargo', '2025-08'))
CONTROL = 'risk_bin_temperature'
ARM = 'disagreement_temperature'
BASE = 'ebm_cap'
N_BINS = 20


def now():
    return datetime.now(LIMA).isoformat()


def midcdf(sorted_ref, query):
    return (np.searchsorted(sorted_ref, query, 'left') +
            np.searchsorted(sorted_ref, query, 'right')) / (2 * len(sorted_ref))


def geometry(sorted_z, sorted_s, z, s):
    u, v = midcdf(sorted_z, z), midcdf(sorted_s, s)
    d = abs(u - v)
    return np.minimum((u * N_BINS).astype(int), N_BINS - 1), d, 1 - .5 * np.minimum(4 * d, 1)


def calibrate_geometry(z, s):
    """Uses only source scores (no labels, no target-fitted transform)."""
    sz, ss = np.sort(z), np.sort(s)
    bins, _, g = geometry(sz, ss, z, s)
    counts = np.bincount(bins, minlength=N_BINS)
    control = np.divide(np.bincount(bins, weights=g, minlength=N_BINS), counts,
                        out=np.full(N_BINS, g.mean()), where=counts > 0)
    return sz, ss, float(np.median(z)), control


def temper(reference, z, s):
    sz, ss, center, control = reference
    bins, d, g = geometry(sz, ss, z, s)
    return {ARM: center + g * (z - center), CONTROL: center + control[bins] * (z - center)}, d, g


def raw_scores(bank, frame):
    require(Y not in frame, 'Scores must receive only features')
    x = np.column_stack(matrix(bank['d'], frame))
    return bank['ebm'].decision_function(x), x @ bank['beta']


def selftest():
    z = np.array([-2., -2., 0., 2., 3.])
    np.testing.assert_allclose(midcdf(np.sort(z), [-3, -2, -1, 3, 4]), [0, .2, .4, .9, 1])
    s = z + 7
    r = calibrate_geometry(z, s)
    arms, d, g = temper(r, z, s)
    np.testing.assert_array_equal(d, 0)
    np.testing.assert_array_equal(g, 1)
    for value in arms.values():
        np.testing.assert_array_equal(value, z)
    arms, d, g = temper(r, z, s[::-1])
    np.testing.assert_allclose(arms[ARM], z * g)
    require(d.max() > .25 and g.min() == .5, 'Tail attenuation did not activate')
    p = reconcile(expit(arms[ARM]), .2, .6)
    np.testing.assert_allclose(p.mean(), .2, rtol=0, atol=1e-12)
    reverse, _, _ = temper(r, z[::-1], s)
    np.testing.assert_array_equal(arms[ARM], reverse[ARM][::-1])


def score(y, predictions, k, seeds):
    banks = {'operational': predictions, 'oracle_macro': {
        n: reconcile(p, float(y.mean()), 1) for n, p in predictions.items()}}
    rows, proper = [], []
    for mode, ps in banks.items():
        for method, p in ps.items():
            proper.append(dict(mode=mode, method=method, rate=p.mean(), brier=np.mean((p - y)**2),
                               logloss=log_loss(y, p, labels=[0, 1])))
    for seed, lots, order in partitions(len(y), k, seeds):
        actual = aggregate(y, lots, k)
        sizes = np.bincount(lots, minlength=k)
        for mode, ps in banks.items():
            for method, p in ps.items():
                guess = round_counts(aggregate(p, lots, k), sizes)
                e = abs(guess - actual)
                rows.append(dict(mode=mode, seed=seed, method=method, mae14=e[order[:14]].mean(),
                                 mae20=e.mean(), rms20=np.sqrt(np.mean(e**2)),
                                 tail20=np.sort(e)[-2:].mean(),
                                 predicted_total=guess.sum(), actual_total=actual.sum()))
    return rows, proper


def archive_verify(scores, archive):
    keys = ['protocol', 'month', 'mode', 'seed']
    metrics = ['mae14', 'mae20', 'predicted_total', 'actual_total']
    current = scores[scores.method.eq(BASE)].set_index(keys).sort_index()[metrics]
    reference = archive.loc[current.index, metrics]
    require(len(reference) == len(current) and current.index.is_unique, 'Bad pairing')
    np.testing.assert_allclose(current, reference, rtol=0, atol=1e-11)


def run(out):
    selftest()
    started = now()
    out.mkdir(parents=True, exist_ok=False)
    screen, v7, frozen, views, ecfg, private = [json.loads(p.read_text()) for p in CONFIGS]
    k = frozen['competition']['lots']
    seeds = list(range(private['seed_start'], private['seed_start'] + private['partitions']))
    require(k == 20 and seeds == list(range(81927, 82055)), 'Partition design changed')
    require(version('interpret-core') == ecfg['ebm_version'], 'EBM version mismatch')
    ecfg['threads'] = 1
    source_files = (*CONFIGS, ARCHIVE, OUT/'PROTOCOL.md', Path(__file__),
                    DATA/'entrenamiento.csv', DATA/'diccionario.xlsx', Path('scripts/competitive.py'),
                    *map(Path, ('src/tadq/evaluation.py', 'src/tadq/data.py',
                                'src/tadq/research/final_portfolio.py', 'src/tadq/research/v7.py')))
    manifest = dict(started_lima=started, train_stop=STOP.isoformat(), threads=1, seeds=seeds,
                    sha256={p.as_posix(): sha(p) for p in source_files},
                    versions={p: version(p) for p in ('numpy', 'scipy', 'pandas', 'scikit-learn',
                                                      'interpret-core')})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    archive = pd.read_csv(ARCHIVE).query('method == @BASE and panel == "historical14"').set_index(
        ['protocol', 'month', 'mode', 'seed'])
    require(archive.index.is_unique and len(archive) == 5 * 128 * 2, 'Archive design changed')
    frame, fields = load(DATA)
    periods = frame[DATE].dt.strftime('%Y-%m')
    require(tuple(sorted(periods.unique())) == ('2025-05', '2025-06', '2025-07', '2025-08'),
            'Out of allowed historical calendar')
    groups = {}
    grid = tuple((p, m, tr, te) for p in ('rolling', 'embargo') for m, tr, te in splits(frame[DATE], p))
    require(tuple((p, m) for p, m, _, _ in grid) == FOLDS, 'Historical grid changed')
    for p, m, tr, te in grid:
        require(not (tr & te).any(), 'Target rows in training')
        groups.setdefault(tuple(sorted(periods[tr].unique())), []).append((p, m, tr, te))

    all_scores, proper, foldlog = [], [], []
    for months, jobs in groups.items():
        tic = perf_counter()
        tr = jobs[0][2]
        require(all(np.array_equal(tr, j[2]) for j in jobs), 'Source reuse may not be valid')
        fit_start = now()
        source = frame.loc[tr, [DATE, Y, *fields]]
        require(datetime.now(LIMA) < STOP, 'No training start after 17:10 Lima')
        bank = fit(source, fields, v7, views['views'], ecfg, frozen['seed'])
        reference = calibrate_geometry(*raw_scores(bank, source[list(fields)]))
        del source
        for protocol, month, _, te in jobs:
            x = frame.loc[te, list(fields)]
            champion, diag = infer(bank, x, screen)
            w, rate = diag['quality'], float(champion[BASE].mean())
            z, s = raw_scores(bank, x)
            del x
            arms, d, g = temper(reference, z, s)
            np.testing.assert_allclose(reconcile(expit(z), rate, w), champion[BASE], rtol=0, atol=1e-11)
            predictions = {BASE: champion[BASE],
                           'v7_same_macro': reconcile(expit(s + np.median(bank['alpha'])), rate, w),
                           **{n: reconcile(expit(v), rate, w) for n, v in arms.items()}}
            for v in predictions.values():
                np.testing.assert_allclose(v.mean(), rate, rtol=0, atol=1e-12)
            # Only scoring reads target outcomes. Nothing derived below changes any arm.
            y = frame.loc[te, Y].to_numpy()
            scores, diagnostic = score(y, predictions, k, seeds)
            key = dict(protocol=protocol, month=month)
            scores = pd.DataFrame([key | r for r in scores])
            archive_verify(scores, archive)
            all_scores.append(scores)
            proper.extend(key | r for r in diagnostic)
            foldlog.append(key | dict(source_months=months, fit_started_lima=fit_start, n=len(y),
                                      quality=w, mean_disagreement=d.mean(), probe_p90=np.quantile(d, .9),
                                      mean_gate=g.mean(), floor_gate_fraction=np.mean(g == .5)))
            print(f'{protocol}/{month}: archive exact, {perf_counter()-tic:.1f}s since group start', flush=True)
        del bank, reference

    scores = pd.concat(all_scores, ignore_index=True)
    score_names = ['mae14', 'mae20', 'rms20', 'tail20']
    paired_keys = ['protocol', 'month', 'mode', 'seed']
    base = scores[scores.method.eq(BASE)].set_index(paired_keys)[score_names]
    scored = scores.join(base.add_prefix('base_'), on=paired_keys, validate='many_to_one')
    for m in score_names:
        scored['delta_' + m] = scored[m] - scored['base_' + m]
    primary = ['protocol', 'month', 'mode', 'method']
    reported = [*score_names, *('delta_' + m for m in score_names)]
    by_fold = scored.groupby(primary)[reported].mean().join(pd.DataFrame(proper).set_index(primary)).reset_index()
    summary = pd.concat([by_fold[(by_fold.protocol == 'rolling') & (by_fold.month != '2025-07')].assign(block='normal'),
                         by_fold.assign(block=by_fold.protocol)], ignore_index=True)
    summary = summary.groupby(['block', 'mode', 'method'])[reported + ['brier', 'logloss']].mean().reset_index()
    for name, table in [('paired_scores', scored), ('fold_scores', by_fold), ('summary', summary)]:
        table.to_csv(out/f'{name}.csv', index=False)
    manifest.update(completed_lima=now(), fits=len(groups), foldlog=foldlog, pools=threadpool_info(),
                    output_hashes={p.name: sha(p) for p in out.glob('*.csv')})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-name', default='run')
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    require(args.run_name.replace('-', '').replace('_', '').isalnum(), 'Invalid output basename')
    with threadpool_limits(limits=1):
        require(all(p['num_threads'] == 1 for p in threadpool_info()), 'Multithreaded numerical pool')
        if args.self_test:
            selftest()
            print('Synthetic controls passed')
        else:
            run(OUT/args.run_name)
