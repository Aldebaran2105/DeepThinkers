"""History-only mixture of frozen model count laws; no candidate export."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
from time import perf_counter

for env in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
            'VECLIB_MAXIMUM_THREADS', 'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS'):
    os.environ[env] = '1'

import numpy as np
import pandas as pd
from scipy.fft import set_workers
from threadpoolctl import threadpool_limits

import max_segment as m
from loop_integer_decision import poisson_pmf
from tadq.data import sha
from tadq.delivery import fit_v6, scores
from tadq.evaluation import aggregate, partitions, round_counts, splits
from tadq.research.v7 import fit_models, infer as infer_v7

OUT = Path('experiments/ensfinal/a')
ATTACK = Path('configs/final_predictive_attack/research.json')
V6 = Path('configs/t002.json')
REFERENCE = Path('experiments/final_predictive_attack/panel/folds.csv')
INTEGER_REF = Path('experiments/autonomous_final_loop/integer/integer.csv')
MODELS = ('ebm_cap', 'seg_cap', 'v7', 'v6')
WEIGHTS = {'principal_led': np.array([.60, .10, .15, .15]),
           'equal_family_sensitivity': np.full(4, .25)}
FOLDS = {('rolling', '2025-06'), ('rolling', '2025-07'), ('rolling', '2025-08'),
         ('embargo', '2025-07'), ('embargo', '2025-08')}
LIMA = timezone(timedelta(hours=-5))
STOP = datetime(2026, 12, 4, 17, 10, tzinfo=LIMA)


def guard_fit():
    if datetime.now(LIMA) >= STOP:
        raise SystemExit('No new fit starts at or after 17:10 Lima.')


def load_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def replay():
    guard_fit()
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    screen, v7, frozen, views, ebm = map(load_json, m.CONFIGS)
    sc, rev, rep, v6 = map(load_json, (m.CFG, m.REV_CFG, m.RESEARCH, V6))
    frame, fields = m.load(m.DATA)
    if set(frame[m.DATE].dt.strftime('%Y-%m')) != {f'2025-{i:02}' for i in range(5, 9)}:
        raise ValueError('Only May–August history is allowed.')
    archive = pd.read_csv(REFERENCE).query("scenario == 'observed'")
    archive = archive.set_index(['protocol', 'month', 'method'], verify_integrity=True)
    checkpoints = []
    for proto in ('rolling', 'embargo'):
        for month, train, test in splits(frame[m.DATE], proto):
            key = (proto, month)
            assert key in FOLDS
            start = perf_counter()
            tr, ta = frame.loc[train], frame.loc[test]
            x, y = ta.drop(columns=m.Y), ta[m.Y].to_numpy()
            seed = frozen['seed']
            guard_fit()
            b = m.fit(tr, fields, v7, views['views'], ebm | {'threads': 1}, seed)
            guard_fit()
            ref = m.train_refs(tr, fields, b, views, seed, sc)
            ix = [b['d']['nums'].index(c) for c in rep['latent_fields']]
            h, _ = m.matrix(b['d'], tr)
            labels = tr[m.Y].to_numpy()
            joint = (ix, [])
            for c in (0, 1):
                guard_fit()
                joint[1].append(m.gmm(h[labels == c][:, ix], rev['seeds'][0], rev['components'], rev['max_rows']))
            arms, _, _ = m.predict(b, x, ref, screen, sc, joint)
            del b, ref, h
            guard_fit()
            arms['v7'] = infer_v7(fit_models(tr, fields, v7), x, 'v7_full')[0]
            guard_fit()
            arms['v6'] = scores(fit_v6(tr, fields, v6), x, 'v6')
            probs = np.stack([arms[name] for name in MODELS])
            assert np.isfinite(probs).all() and np.all((probs >= 0) & (probs <= 1))
            targets = archive.loc[[(*key, name) for name in MODELS]]
            np.testing.assert_allclose(probs.mean(1), targets.rate, rtol=0, atol=1e-8)
            np.testing.assert_allclose(y.mean(), targets.actual, rtol=0, atol=1e-13)
            checkpoints.append((key, y, probs))
            print(f'Replay {proto} {month}: {perf_counter()-start:.1f}s (rates verified)', flush=True)
    assert {x[0] for x in checkpoints} == FOLDS
    return checkpoints, archive, frozen['partition_seeds']


def cdf(p):
    f = np.cumsum(poisson_pmf(p)).clip(0, 1)
    f[-1] = 1
    return f


def score_cdf(f, truth):
    """Return median, discrete ranked probability score, coverage and width."""
    lo, med, hi = np.searchsorted(f, [.05, .5, .95])
    return med, (f[:truth] ** 2).sum() + ((1-f[truth:-1]) ** 2).sum(), lo <= truth <= hi, hi-lo


def validate():
    p = np.array([.10, .26, .7, .9, .88, .02])
    pmf = np.array([1.0])
    for q in p:
        pmf = np.convolve(pmf, [1-q, q])
    np.testing.assert_allclose(np.diff(cdf(p), prepend=0), pmf, atol=1e-14)
    probs = np.random.default_rng(2026).uniform(.001, .999, size=(4, 3500))
    counts = np.arange(probs.shape[-1]+1)
    pmfs = np.stack([np.diff(cdf(p), prepend=0) for p in probs])
    mu = probs.sum(1)
    np.testing.assert_allclose(pmfs @ counts, mu, rtol=0, atol=1e-7)
    np.testing.assert_allclose((pmfs * (counts - mu[:, None])**2).sum(1),
                               (probs * (1-probs)).sum(1), atol=2e-6, rtol=0)
    for w in WEIGHTS.values():
        assert np.isclose(w.sum(), 1) and np.all(w > 0)
        toy = np.array([[.05]*10, [.95]*10, [.15]*10, [.8]*10])
        assert not np.allclose(np.stack([cdf(p) for p in toy]).T @ w, cdf(w @ toy))


def score(key, y, probs, seeds):
    rows = []
    weighted_probs = {name: w @ probs for name, w in WEIGHTS.items()}
    for panel, seed_list in seeds.items():
        for seed, lot, order in partitions(len(y), 20, seed_list):
            ix14 = order[:14]
            groups = [np.flatnonzero(lot == j) for j in range(20)]
            truth = aggregate(y, lot, 20).astype(int)
            size = np.bincount(lot, minlength=20)
            mean = np.stack([aggregate(p, lot, 20) for p in probs])
            variance = np.stack([aggregate(p * (1-p), lot, 20) for p in probs])
            full = {name: round_counts(mu, size) for name, mu in zip(MODELS, mean)}
            cdf_stats = {name: [] for name in MODELS}
            extras = {}
            for name, w in WEIGHTS.items():
                cdf_stats[f'{name}_mixture_median'] = []
                cdf_stats[f'{name}_rowpool_median'] = []
                pooled_mean = w @ mean
                full[f'{name}_mean_round'] = round_counts(pooled_mean, size)
                for suffix in ('mixture_median', 'rowpool_median', 'mean_round'):
                    extras[f'{name}_{suffix}'] = dict(
                        within_var=float((w @ variance).mean()),
                        between_var=float((w @ (mean - pooled_mean) ** 2).mean()))

            for j, idx in enumerate(groups):
                fs = np.stack([cdf(p[idx]) for p in probs])
                for name, f in zip(MODELS, fs):
                    cdf_stats[name].append(score_cdf(f, truth[j]))
                for name, w in WEIGHTS.items():
                    f = w @ fs
                    f[-1] = 1
                    cdf_stats[f'{name}_mixture_median'].append(score_cdf(f, truth[j]))
                    q = cdf(weighted_probs[name][idx])
                    cdf_stats[f'{name}_rowpool_median'].append(score_cdf(q, truth[j]))

            stats = {name: np.asarray(value).T for name, value in cdf_stats.items()}
            full.update({name: arr[0].astype(int) for name, arr in stats.items() if name not in MODELS})
            for name, count in full.items():
                err = count - truth
                row = dict(protocol=key[0], month=key[1], panel=panel, seed=seed, method=name,
                           mae20=np.abs(err).mean(), mae14=np.abs(err[ix14]).mean(),
                           signed20=err.mean(), signed14=err[ix14].mean(), predicted_total=count.sum())
                if name in stats:
                    _, crps, coverage, width = stats[name]
                    row |= dict(crps14=crps[ix14].mean(), cover90_14=coverage[ix14].mean(), width90_14=width[ix14].mean())
                rows.append(row | extras.get(name, {}))
    return pd.DataFrame(rows)


def summaries(records, out):
    keys = ['protocol', 'month', 'panel', 'seed']
    records = records.join(records.query("method == 'ebm_cap'").set_index(keys)[['mae14', 'mae20']]
                           .add_suffix('_principal'), on=keys)
    records['delta14'] = records.mae14 - records.mae14_principal
    records['delta20'] = records.mae20 - records.mae20_principal
    records['win14'] = records.delta14 < -1e-12
    records['loss14'] = records.delta14 > 1e-12
    row = records.groupby(['protocol', 'month', 'panel', 'method'], sort=False).mean(numeric_only=True)
    records.to_csv(out/'paired_results.csv', index=False)
    row.drop(columns='seed').to_csv(out/'fold_summary.csv')
    return row


def run(out):
    if (out/'manifest.json').exists() or (out/'paired_results.csv').exists():
        raise FileExistsError('A benchmark already exists at this path.')
    validate()
    start = perf_counter()
    with threadpool_limits(limits=1), set_workers(1):
        checkpoints, archive, frozen = replay()
        cfg = load_json(ATTACK)
        seeds = dict(frozen=frozen, paired14=list(range(cfg['seed_start'], cfg['seed_start']+cfg['partitions'])))
        assert len(seeds['paired14']) == 128
        rows = []
        for key, y, p in checkpoints:
            start_score = perf_counter()
            result = score(key, y, p, seeds)
            got = result.query("panel == 'paired14'").groupby('method').mae14.mean()
            expected = archive.loc[[(*key, name) for name in MODELS], 'mae14'].to_numpy()
            np.testing.assert_allclose(got.loc[list(MODELS)], expected, atol=1e-11, rtol=0)
            rows.append(result)
            summaries(pd.concat(rows), out)
            print(f'Score {key[0]} {key[1]}: {perf_counter()-start_score:.1f}s (paired archive verified)', flush=True)

    records = pd.concat(rows)
    cols = ['protocol', 'month', 'seed', 'panel']
    old = pd.read_csv(INTEGER_REF).query("method == 'restos' and scenario == 'observed'")
    old['panel'] = old['sample'].map({'fold': 'frozen', 'paired': 'paired14'})
    verify = records.query("method == 'ebm_cap'").merge(old.rename(columns={'mae': 'mae20'}), on=cols,
                                                      validate='one_to_one')
    assert len(verify) == len(old) == 5 * (128 + len(frozen))
    for stat in ('mae14', 'mae20'):
        np.testing.assert_allclose(verify[f'{stat}_x'], verify[f'{stat}_y'], rtol=0, atol=1e-12)
    inputs = [*m.CONFIGS, m.CFG, m.REV_CFG, m.RESEARCH, ATTACK, V6, REFERENCE, INTEGER_REF,
              m.DATA/'entrenamiento.csv', m.DATA/'diccionario.xlsx', Path(__file__),
              Path('scripts/loop_integer_decision.py'), Path('scripts/max_segment.py')]
    (out/'manifest.json').write_text(json.dumps(dict(
        folds=sorted(FOLDS), models=MODELS, weights={k: w.tolist() for k, w in WEIGHTS.items()},
        partition_seeds=seeds, threads=1, count_law='exact PB (FFT), no normal approximation',
        archive_checked='rates and paired14 MAE for all components; all point MAEs per partition for principal',
        runtime_s=perf_counter()-start, hashes={p.as_posix(): sha(p) for p in inputs}), indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    run(args.out)
