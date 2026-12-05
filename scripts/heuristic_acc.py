"""Historical-only, fixed-macro FS-UP-ACC (Damke & Hüllermeier, eqs. 24–27)."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path

for variable in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
                 'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS'):
    os.environ[variable] = '1'

import numpy as np
import pandas as pd
from scipy.fft import irfft, next_fast_len, rfft
from scipy.optimize import brentq
from scipy.special import betaln, expit, gammaln, logit, logsumexp
from scipy.stats import beta, betabinom, binom
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from tadq.evaluation import aggregate, partitions, round_counts


ROOT = Path('experiments/heuristic_attack')
ARCHIVE = Path('experiments/last_optimization/run/paired.csv')
DATA = Path('datos/entrenamiento.csv')
VIEWS = Path('configs/autonomous/screen.json')
FOLDS = (('rolling', '2025-06'), ('rolling', '2025-07'), ('rolling', '2025-08'),
         ('embargo', '2025-07'), ('embargo', '2025-08'))
REFERENCES = {
    FOLDS[1]: (FOLDS[0], FOLDS[3], ['2025-05']),
    FOLDS[2]: (FOLDS[1], FOLDS[4], ['2025-05', '2025-06']),
    FOLDS[4]: (FOLDS[0], None, ['2025-05']),
}
CONTROLS = {'ebm_cap': 'ebm', 'lgb_fixed_effects': 'fe', 'blend50': 'blend'}
ARMS = ('fs_beta_macro_prior', 'fs_plugin_macro_prior', 'fs_beta_flat_prior')
SEEDS = range(81927, 82055)
LOTS = 20


def filename(fold):
    return '-'.join(fold) + '.npz'


def block_logpmf(n0, x, logfac, params, plugin):
    """Rows are integer trial counts; columns are successes with log-zero beyond support."""
    n = n0[:, None]
    rem = np.maximum(n - x, 0)
    lp = logfac[n] - logfac[x] - logfac[rem]
    a, b = params
    if plugin:
        lp += x * np.log(a / (a + b)) + rem * np.log(b / (a + b))
    else:
        lp += betaln(x + a, rem + b) - betaln(a, b)
    lp[x > n] = -np.inf
    return lp


def likelihood(size, observed, rates, plugin=False):
    """Full-support discrete convolution. Reuse each computed row for all observed k."""
    ks = np.unique(observed)
    if ks.min() < 0 or ks.max() > size:
        raise ValueError('Hard positives outside lot support')
    x = np.arange(size + 1)
    logfac = gammaln(x + 1)
    nfft = next_fast_len(size + 1, real=True)
    prob = np.empty((size + 1, len(ks)))
    for start in range(0, size + 1, 32):
        j = x[start:start + 32]
        a = np.exp(block_logpmf(j, x, logfac, rates[0], plugin))
        b = np.exp(block_logpmf(size - j, x, logfac, rates[1], plugin))
        f = rfft(a, nfft, axis=1, workers=1)
        f *= rfft(b, nfft, axis=1, workers=1)
        result = irfft(f, nfft, axis=1, workers=1)[:, ks]
        if result.min() < -1e-12:
            raise ArithmeticError('Unexpected negative convolution mass')
        np.maximum(result, 0., out=prob[start:start + len(j)])
    return ks, prob


def log_posterior(size, ks, rates, plugin, log_prior):
    """Compute the same convolution by direct log-sums for rare observations."""
    x = np.arange(size + 1)
    logfac = gammaln(x + 1)
    log_post = np.empty((size + 1, len(ks)))
    for start in range(0, size + 1, 32):
        j = x[start:start + 32]
        a = block_logpmf(j, x, logfac, rates[0], plugin)
        b = block_logpmf(size - j, x, logfac, rates[1], plugin)
        for col, k in enumerate(ks):
            log_post[j, col] = logsumexp(a[:, :k+1] + b[:, k::-1], axis=1) + log_prior[j]
    log_post -= logsumexp(log_post, axis=0)
    return np.exp(log_post)


def posterior(prob, log_prior, ks, rates, plugin=False):
    post = prob * np.exp(log_prior[:, None])
    evidence = post.sum(axis=0)
    stable = evidence >= 1e-8
    post[:, stable] /= evidence[stable]
    if not stable.all():
        post[:, ~stable] = log_posterior(len(post) - 1, ks[~stable], rates, plugin, log_prior)
    j = np.arange(len(post))
    means = (post * j[:, None]).sum(axis=0)
    cdf = np.cumsum(post, axis=0)
    return np.stack((means, (cdf < .025).sum(axis=0), (cdf < .975).sum(axis=0)), axis=1)


def infer_lookup(sizes, hard_counts, rates, macro):
    tables = {arm: {} for arm in ARMS}
    for size in np.unique(sizes):
        seen = hard_counts[sizes == size]
        ks, lk = likelihood(size, seen, rates)
        prior = binom.logpmf(np.arange(size + 1), size, macro)
        _, plug = likelihood(size, seen, rates, plugin=True)
        for arm, model, weight in ((ARMS[0], lk, prior), (ARMS[1], plug, prior),
                                   (ARMS[2], lk, np.full(size + 1, -np.log(size + 1)))):
            estimates = posterior(model, weight, ks, rates, plugin=arm == ARMS[1])
            tables[arm].update({(int(size), int(k)): r for k, r in zip(ks, estimates)})
    return tables


def fixed_macro(means, sizes, rate):
    z = logit(np.clip(means / sizes, 1e-12, 1 - 1e-12))
    center = logit(rate)
    total = rate * sizes.sum()
    d = brentq(lambda d: (sizes * expit(z + d)).sum() - total,
               center - z.max() - 1, center - z.min() + 1)
    guess = sizes * expit(z + d)
    np.testing.assert_allclose(guess.sum(), total, atol=1e-7, rtol=0)
    return guess


def sha(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def cheap_scores(train, ref, fold, ref_index, index):
    """Use row index for joining only; dates for history guards only, never predictors."""
    cols = [c for group in json.loads(VIEWS.read_text())['views'].values() for c in group]
    data = pd.read_csv(DATA, usecols=['FECHA', *cols], dtype={c: 'float32' for c in cols},
                       keep_default_na=False, na_values=['', 'NA'])
    months = data.pop('FECHA').str.slice(0, 7)
    assert set(months) == {'2025-05', '2025-06', '2025-07', '2025-08'}
    fit = months.isin(train)
    np.testing.assert_array_equal(data.index[months == ref[1]], ref_index)
    np.testing.assert_array_equal(data.index[months == fold[1]], index)
    # Skip non-training rows before the target column is parsed.
    mask = np.r_[False, ~fit.to_numpy()]
    y = pd.read_csv(DATA, usecols=['TARGET'], skiprows=lambda r: bool(mask[r]), dtype='int8')['TARGET']
    assert len(y) == fit.sum() and y.isin([0, 1]).all()
    model = make_pipeline(SimpleImputer(strategy='median', add_indicator=True), StandardScaler(),
                          LogisticRegression(max_iter=300, solver='lbfgs'))
    model.fit(data.loc[fit, cols], y)
    return tuple(model.decision_function(data.loc[rows, cols]) for rows in (ref_index, index))


def hard_channel(cache, fold, index, history):
    if fold not in REFERENCES:
        return None, dict(fallback='no eligible same-classifier disjoint calibration month')
    ref, shadow, train = REFERENCES[fold]
    assert history.get(filename(ref)) == train
    if shadow is not None:
        assert history.get(filename(shadow)) == train
    assert ref[1] < fold[1] and ref[1] not in train and fold[1] not in train
    if fold[0] == 'embargo':
        assert int(fold[1][-2:]) - int(ref[1][-2:]) >= 2
    with np.load(cache / filename(ref), allow_pickle=False) as r:
        ref_index = r['row']
        if np.intersect1d(index, ref_index).size:
            raise ValueError('Reference and target rows overlap')
        x = t = None
        if shadow is not None and 'ebm_raw' in r.files:
            with np.load(cache / filename(shadow), allow_pickle=False) as s:
                if 'ebm_raw' in s.files:
                    np.testing.assert_array_equal(index, s['row'])
                    x, t = r['ebm_raw'], s['ebm_raw']
        scorer = 'raw_ebm' if x is not None else 'selective_logistic'
        if x is None:
            x, t = cheap_scores(train, ref, fold, ref_index, index)
        assert x.shape == ref_index.shape and t.shape == index.shape
        assert np.isfinite(x).all() and np.isfinite(t).all()
        threshold = float(np.median(x))
        pred, y = x >= threshold, r['y']
    if not np.isin(y, (0, 1)).all() or y.shape != x.shape:
        raise ValueError('Malformed historical truth')
    yy = y == 1
    tp, fn, fp, tn = map(int, ((pred & yy).sum(), ((~pred) & yy).sum(),
                                (pred & ~yy).sum(), ((~pred) & ~yy).sum()))
    if min(tp + fn, fp + tn, tp + fp, fn + tn) == 0:
        return None, dict(fallback='degenerate historical confusion table')
    rates = ((tp + 1, fn + 1), (fp + 1, tn + 1))
    means = [a / (a + b) for a, b in rates]
    if means[0] <= means[1]:
        return None, dict(fallback='nonpositive historical separation')
    diag = dict(ref=filename(ref), shadow=filename(shadow) if scorer == 'raw_ebm' else None,
                scorer=scorer, history=train,
                tp=tp, fn=fn, fp=fp, tn=tn, threshold=threshold,
                tpr=means[0], fpr=means[1], beta_shapes=rates,
                tpr_95=beta.ppf([.025, .975], *rates[0]).tolist(),
                fpr_95=beta.ppf([.025, .975], *rates[1]).tolist())
    return (t >= threshold).astype(np.int64), rates, diag


def predict(cache, fold, history):
    """All 128 integer vectors are frozen before even opening this target's label array."""
    with np.load(cache / filename(fold), allow_pickle=False) as target:
        p = {arm: target[key] for arm, key in CONTROLS.items()}
        idx = target['row']
    rate = float(p['ebm_cap'].mean())
    for v in p.values():
        assert v.shape == idx.shape and np.isfinite(v).all()
        np.testing.assert_allclose(v.mean(), rate, atol=1e-12, rtol=0)
    channel, *other = hard_channel(cache, fold, idx, history)
    if channel is None:
        diag, = other
    else:
        rates, diag = other
        hard = channel > 0
        sizes, ks = map(np.stack, zip(*[(np.bincount(lots, minlength=LOTS),
                                         np.bincount(lots[hard], minlength=LOTS))
                                        for _, lots, _ in partitions(len(idx), LOTS, SEEDS)]))
        lookup = infer_lookup(sizes, ks, rates, rate)
        diag.update(hard_positive_rate=float(channel.mean()), lot_sizes=np.unique(sizes).tolist())
    plan = []
    for i, (seed, lots, _) in enumerate(partitions(len(idx), LOTS, SEEDS)):
        n = np.bincount(lots, minlength=LOTS)
        bank = {arm: (round_counts(aggregate(v, lots, LOTS), n), None) for arm, v in p.items()}
        for arm in ARMS:
            if channel is None:
                bank[arm] = bank['ebm_cap']
            else:
                post = np.stack([lookup[arm][int(m), int(k)] for m, k in zip(n, ks[i])])
                bank[arm] = (round_counts(fixed_macro(post[:, 0], n, rate), n), post)
        assert all(g.sum() == bank['ebm_cap'][0].sum() for g, _ in bank.values())
        plan.append((seed, bank))
    return plan, diag | {'protocol': fold[0], 'month': fold[1], 'rate': rate}


def evaluate(path, plan, fold, archive):
    with np.load(path, allow_pickle=False) as target:
        truth = target['y']
    assert np.isin(truth, (0, 1)).all()
    rows = []
    for (seed, lots, order), (planned_seed, bank) in zip(partitions(len(truth), LOTS, SEEDS), plan):
        assert seed == planned_seed
        actual = aggregate(truth, lots, LOTS)
        metric = order[:14]
        for arm, (guess, post) in bank.items():
            err = abs(guess - actual)
            r = dict(protocol=fold[0], month=fold[1], mode='operational', method=arm, seed=seed,
                     mae14=float(err[metric].mean()), mae20=float(err.mean()),
                     predicted_total=int(guess.sum()), actual_total=int(actual.sum()),
                     marginal_width14=None, marginal_coverage14=None, raw_mae14=None)
            if post is not None:
                point, lo, hi = post[metric].T
                r.update(marginal_width14=float(np.mean(hi - lo)),
                         marginal_coverage14=float(np.mean((lo <= actual[metric]) & (actual[metric] <= hi))),
                         raw_mae14=float(np.mean(abs(point - actual[metric]))))
            if arm in CONTROLS:
                ref = archive[fold + (str(seed), arm)]
                cols = ('mae14', 'mae20', 'predicted_total', 'actual_total')
                np.testing.assert_allclose([r[k] for k in cols], [float(ref[k]) for k in cols],
                                           atol=1e-11, rtol=0)
            rows.append(r)
    return rows


def write(path, rows):
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def summarize(paired):
    base = {(r['protocol'], r['month'], r['seed']): r['mae14']
            for r in paired if r['method'] == 'ebm_cap'}
    folds, summary = [], []
    for fold in FOLDS:
        for arm in (*CONTROLS, *ARMS):
            records = [r for r in paired if (r['protocol'], r['month']) == fold and r['method'] == arm]
            d = np.array([r['mae14'] - base[fold + (r['seed'],)] for r in records])
            assert len(d) == len(SEEDS)
            stats = {key: float(np.mean(vals)) if (vals := [r[key] for r in records if r[key] is not None]) else None
                     for key in ('mae14', 'mae20', 'raw_mae14', 'marginal_width14', 'marginal_coverage14')}
            folds.append(dict(protocol=fold[0], month=fold[1], method=arm, **stats,
                              delta14=float(d.mean()), wins=int((d < -1e-12).sum()),
                              losses=int((d > 1e-12).sum()), ties=int((abs(d) <= 1e-12).sum())))
    for block in ('rolling', 'embargo', 'normal'):
        for arm in (*CONTROLS, *ARMS):
            records = [r for r in folds if r['method'] == arm and
                       (r['protocol'] == block or (block == 'normal' and r['protocol'] == 'rolling'
                                                   and r['month'] != '2025-07'))]
            summary.append(dict(block=block, method=arm, folds=len(records),
                                **{k: float(np.mean([r[k] for r in records])) for k in ('mae14', 'mae20', 'delta14')}))
    return folds, summary


def selftest():
    rates = ((5, 3), (2, 9))
    size = 31
    for plugin in (False, True):
        counts, lk = likelihood(size, np.arange(size + 1), rates, plugin)
        for j in counts:
            pos, neg = np.arange(j + 1), np.arange(size - j + 1)
            if plugin:
                a, b = rates
                p, q = binom.pmf(pos, j, a[0] / sum(a)), binom.pmf(neg, size - j, b[0] / sum(b))
            else:
                p, q = betabinom.pmf(pos, j, *rates[0]), betabinom.pmf(neg, size - j, *rates[1])
            np.testing.assert_allclose(lk[j], np.convolve(p, q), rtol=1e-11, atol=1e-14)
        np.testing.assert_allclose(lk.sum(axis=1), 1, rtol=0, atol=3e-14)
        prior = np.full(size + 1, -np.log(size + 1))
        results = posterior(lk, prior, counts, rates, plugin)
        np.testing.assert_allclose(results, posterior(np.zeros_like(lk), prior, counts, rates, plugin), atol=1e-10)
        assert np.all(np.diff(results[:, 0]) >= 0)
        assert np.all((results[:, 1] >= 0) & (results[:, 2] <= size))
    n = np.array([100, 101, 100]); rate = .25
    guess = fixed_macro(np.array([4., 10., 66.]), n, rate)
    assert round_counts(guess, n).sum() == round(n.sum() * rate)
    assert np.all(np.diff(guess / n) > 0)


def run(cache, out):
    manifest = cache / 'manifest.json'
    meta = json.loads(manifest.read_text())
    history = {r['file']: r['history'] for r in meta['folds']}
    paths = {filename(fold): cache / filename(fold) for fold in FOLDS}
    assert set(history) == paths.keys()
    assert all(sha(paths[r['file']]) == r['sha256'] for r in meta['folds'])
    with ARCHIVE.open(newline='', encoding='utf-8') as handle:
        archive = {(r['protocol'], r['month'], r['seed'], r['method']): r
                   for r in csv.DictReader(handle) if r['mode'] == 'operational'}
    paired, diags = [], []
    for fold in FOLDS:
        plan, diag = predict(cache, fold, history)
        paired.extend(evaluate(paths[filename(fold)], plan, fold, archive))
        diags.append(diag)
        print(fold, diag.get('fallback', f"{diag.get('ref')} vs {diag.get('shadow')}"), flush=True)
    out.mkdir(parents=True, exist_ok=True)
    folds, summary = summarize(paired)
    for key, data in (('paired', paired), ('folds', folds), ('summary', summary)):
        write(out / f'{key}.csv', data)
    inputs = [Path(__file__), ARCHIVE, manifest, *paths.values()]
    if any(d.get('scorer') == 'selective_logistic' for d in diags):
        inputs.extend((DATA, VIEWS))
    outputs = [out / name for name in ('paired.csv', 'folds.csv', 'summary.csv')]
    protocol = ROOT / 'c' / 'PROTOCOL.md'
    if protocol.is_file():
        inputs.append(protocol)
    (out / 'manifest.json').write_text(json.dumps(dict(folds=diags, inputs={str(p): sha(p) for p in inputs},
                                                       outputs={str(p): sha(p) for p in outputs}), indent=2))
    for row in summary:
        print(row['block'], row['method'], f"MAE14 {row['mae14']:.5f} (Δ {row['delta14']:+.5f})")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT / 'oot')
    parser.add_argument('--out', type=Path, default=ROOT / 'c')
    parser.add_argument('--selftest', action='store_true')
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        selftest()
        if not args.selftest:
            run(args.cache, args.out)
