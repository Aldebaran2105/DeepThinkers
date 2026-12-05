"""Historical Q/KLD/NKLD structured hinge with exact small-bag separation."""

import argparse
from datetime import datetime
from itertools import product
import json
from pathlib import Path
import sys
from time import perf_counter

sys.dont_write_bytecode = True
# Imports establish the one-thread environment before loading numerical libraries.
from last90_objective import (ARCHIVE, BOOK, DATA, FOLDS, FROZEN, HISTORY, INTEGER,
                              LIMA, PRIVATE, PROVENANCE, QUALITY, RATE_ARCHIVE, ROOT,
                              VIEWS, DESIGN, load_archives, load_json, make_basis,
                              memory_mib)

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, kl_div
from threadpoolctl import threadpool_info, threadpool_limits

from tadq.data import CATS, DATE, RESERVED, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits


OUT = ROOT / 'experiments/qlearn/b'
STOP = datetime(2026, 12, 4, 17, 10, tzinfo=LIMA)
SAMPLE_SEED, N_BAGS, BAG_N = 1649, 128, 64
RIDGE, TOL, MAX_CUTS = .1, .001, 100
SOFT_SLOPE = 4.
ARMS = ('row_hinge', 'q', 'kld', 'nkld')
REFERENCE = 'ebm_cap_archive'
MAX_MIB = 610  # <650 million bytes


def guard(fit=False):
    if fit:
        require(datetime.now(LIMA) < STOP, 'No new fit at/after 17:10 Lima')
    memory = memory_mib()
    require(max(memory.values()) <= MAX_MIB, 'Process memory exceeded')
    return memory


def contingency_loss(method, tp, fp, positive, n):
    """Unit-scale Q/NKLD; KLD in nats; smoothing matches the QuaPy patch."""
    if method == 'q':
        qperf = 1 - abs(tp + fp - positive) / np.maximum(positive, n - positive)
        recall = tp / np.maximum(positive, 1)
        den = qperf + recall
        return 1 - np.divide(2 * qperf * recall, den, out=np.zeros_like(den), where=den != 0)
    p, q = (positive + .5) / (n + 1), (tp + fp + .5) / (n + 1)
    d = kl_div(p, q) + kl_div(1 - p, 1 - q)
    return d if method == 'kld' else np.tanh(d / 2)


def separation(y, method):
    """Return exact loss-augmented inference for every equal-sized bag."""
    bags, n = y.shape
    npos = y.sum(axis=1, dtype=int)
    rows = np.arange(bags)
    counts = np.arange(n + 1)
    shape = n + 1

    def prefix(a):
        return np.column_stack((np.zeros(bags), a.cumsum(axis=1)))

    if method == 'row_hinge':
        def oracle(z):
            pred = (z + 1 - 2 * y > 0).astype(float)
            return pred, np.mean(pred != y, axis=1)
        return oracle

    if method in ('kld', 'nkld'):
        loss = contingency_loss(method, 0, counts[None, :], npos[:, None], n)

        def oracle(z):
            ordering = np.argsort(-z, axis=1, kind='stable')
            acc = prefix(np.take_along_axis(z, ordering, axis=1))
            k = (loss + acc / n).argmax(axis=1)
            pred = np.empty_like(z)
            np.put_along_axis(pred, ordering, np.arange(n) < k[:, None], axis=1)
            return pred, loss[rows, k]
        return oracle

    a, b = counts[None, :, None], counts[None, None, :]
    pos = npos[:, None, None]
    valid = (a <= pos) & (b <= n - pos)
    loss = np.where(valid, contingency_loss('q', a, b, pos, n), -np.inf)

    def oracle(z):
        ordering = np.argsort(-z, axis=1, kind='stable')
        zs = np.take_along_axis(z, ordering, axis=1)
        ys = np.take_along_axis(y, ordering, axis=1)
        # Stable partition places one class first while preserving score order within classes.
        positive_rank = np.argsort(-ys, axis=1, kind='stable')
        negative_rank = np.argsort(ys, axis=1, kind='stable')
        pa = prefix(np.take_along_axis(zs, positive_rank, axis=1))
        pb = prefix(np.take_along_axis(zs, negative_rank, axis=1))
        augmented = loss + (pa[:, :, None] + pb[:, None, :]) / n
        tp, fp = np.divmod(augmented.reshape(bags, -1).argmax(axis=1), shape)
        pred = np.zeros_like(z)
        rank = np.arange(n)
        np.put_along_axis(pred, np.take_along_axis(ordering, positive_rank, axis=1),
                          rank < tp[:, None], axis=1)
        # The second permutation also contains positives at its tail; never overwrite positives.
        neg = np.zeros_like(z)
        np.put_along_axis(neg, np.take_along_axis(ordering, negative_rank, axis=1),
                          rank < fp[:, None], axis=1)
        return pred + neg, loss[rows, tp, fp]
    return oracle


def selftest():
    rng = np.random.default_rng(2026)
    # Include all-negative/all-positive bags, heterogeneous prevalences, and tied scores.
    for n in (1, 4, 8):
        y = rng.integers(0, 2, (8, n)).astype(float)
        y[:2] = np.array([[0], [1]])
        z = rng.normal(size=y.shape)
        z[2] = 0
        candidates = np.array(list(product((0, 1), repeat=n)))
        for method in ARMS:
            pred, loss = separation(y, method)(z)
            tp = (y[:, None] * candidates).sum(axis=2)
            fp = ((1 - y[:, None]) * candidates).sum(axis=2)
            np.testing.assert_array_equal(pred, pred.astype(bool))
            if method == 'row_hinge':
                expected_losses = np.mean(y[:, None] != candidates, axis=2)
                observed_losses = np.mean(y != pred, axis=1)
            else:
                expected_losses = contingency_loss(method, tp, fp, y.sum(axis=1)[:, None], n)
                observed_losses = contingency_loss(method, (y * pred).sum(axis=1),
                                                   ((1-y) * pred).sum(axis=1), y.sum(axis=1), n)
            np.testing.assert_allclose(loss, observed_losses, atol=1e-13)
            exact = (expected_losses + z @ candidates.T / n).max(axis=1)
            np.testing.assert_allclose(loss + (pred * z).mean(axis=1), exact, atol=1e-13)
    np.testing.assert_allclose(contingency_loss('q', 2, 1, 4, 10), 1 - 2 * .5 * (5/6) / (.5 + 5/6))
    np.testing.assert_allclose(contingency_loss('kld', 2, 2, 4, 10), 0.)


def fit(x, y, method):
    """One-slack cuts; solve each restricted dual over the simplex incl. a zero cut."""
    guard(fit=True)
    started = datetime.now(LIMA).isoformat()
    t0 = perf_counter()
    w = np.zeros(x.shape[1])
    oracle = separation(y, method)
    gradients, intercepts, alpha = [w.copy()], [0.], np.ones(1)
    lower, gap = 0., np.inf
    for cuts in range(MAX_CUTS + 1):
        z = (x @ w).reshape(y.shape)
        pred, loss = oracle(z)
        d = (pred - y).ravel()
        b, g = loss.mean(), x.T @ d / y.size
        hinge = b + g @ w
        upper = .5 * RIDGE * (w @ w) + hinge
        gap = upper - lower
        require(gap > -1e-8, 'Invalid signed optimality gap')
        if gap <= TOL or cuts == MAX_CUTS:
            break
        gradients.append(g)
        intercepts.append(b)
        G, B = np.asarray(gradients), np.asarray(intercepts)
        H = G @ G.T / RIDGE

        def dual(a):
            ha = H @ a
            return .5 * (a @ ha) - B @ a, ha - B

        qp = minimize(dual, np.r_[alpha, 0.], jac=True, method='SLSQP',
                      bounds=[(0., 1.)] * len(B),
                      constraints={'type': 'eq', 'fun': lambda a: a.sum() - 1,
                                   'jac': lambda a: np.ones_like(a)},
                      options={'ftol': 1e-11, 'maxiter': 500})
        require(qp.success, f'Q learner restricted dual failed: {qp.message}')
        alpha = np.clip(qp.x, 0., 1.)
        alpha /= alpha.sum()
        w, lower = -(alpha @ G) / RIDGE, -dual(alpha)[0]
    guard()
    return w, dict(started_lima=started, cuts=cuts, primal=upper, dual_bound=lower,
                   gap=gap, converged=bool(gap <= TOL), weight_norm=np.linalg.norm(w),
                   train_cc=(z > 0).mean(), train_rate=y.mean(), seconds=perf_counter()-t0)


def score(key, margins, y, archived, rate, seeds, k):
    n = len(y)
    total = int(y.sum())
    common = dict(protocol=key[0], month=key[1])
    cc = {a: (z > 0).astype(float) for a, z in margins.items()}
    soft = {a: expit(SOFT_SLOPE * z) for a, z in margins.items()}
    banks = dict(direct_cc=cc,
                 operational={a: reconcile(p, rate, 1) for a, p in soft.items()},
                 oracle_macro={a: reconcile(p, total / n, 1) for a, p in soft.items()})
    rates = [dict(common, method=a, predicted_rate=p.mean(), actual_rate=total / n,
                  soft_rate=soft[a].mean(), margin_sd=margins[a].std()) for a, p in cc.items()]
    rates.append(dict(common, method=REFERENCE, predicted_rate=rate, actual_rate=total / n))
    rows = []
    for panel, seed_list in seeds.items():
        for seed, lot, order in partitions(n, k, seed_list):
            sizes = np.bincount(lot, minlength=k)
            actual = aggregate(y, lot, k)
            for mode, bank in banks.items():
                c = archived.loc[(*key, panel, 'operational' if mode == 'direct_cc' else mode, seed)]
                desired_total = total if mode == 'oracle_macro' else int(np.rint(rate * n))
                require(c.actual_total == total and c.predicted_total == desired_total, 'Archive total mismatch')
                cell = dict(common, panel=panel, seed=seed, mode=mode)
                rows.append(dict(cell, method=REFERENCE, mae14=c.mae14, mae20=c.mae20))
                for a, p in bank.items():
                    counts = round_counts(aggregate(p, lot, k), sizes)
                    require(counts.sum() == (cc[a].sum() if mode == 'direct_cc' else desired_total),
                            'Unexpected integer total')
                    err = abs(counts - actual)
                    rows.append(dict(cell, method=a, mae14=err[order[:14]].mean(), mae20=err.mean()))
    return rows, rates


def reductions(scores, rate_diag):
    keys = ['protocol', 'month', 'panel', 'mode', 'seed']
    wide = scores.pivot(index=keys, columns='method', values='mae14')
    require(not wide.isna().any().any(), 'Unpaired lot scores')
    paired = pd.concat([
        (wide[a] - wide[b]).rename('delta_mae14').reset_index().assign(method=a, comparator=b)
        for a in ARMS for b in ('row_hinge', REFERENCE) if a != b], ignore_index=True)
    by_fold = paired.groupby(keys[:-1] + ['method', 'comparator']).delta_mae14.agg(
        delta_mae14='mean', seed_sd='std', win_share=lambda d: (d < -1e-10).mean()).reset_index()
    scores_fold = scores.groupby(keys[:-1] + ['method'])[['mae14', 'mae20']].mean().reset_index()
    masks = dict(rolling=lambda f: f.protocol.eq('rolling'), embargo=lambda f: f.protocol.eq('embargo'),
                 normal=lambda f: f.protocol.eq('rolling') & f.month.ne('2025-07'),
                 shock=lambda f: f.protocol.eq('rolling') & f.month.eq('2025-07'))
    summary, stability = [], []
    for block, mask in masks.items():
        group = scores_fold[mask(scores_fold)].groupby(['panel', 'mode', 'method'])
        summary.append(group.mae14.agg(mae14='mean', worst_fold_mae14='max').reset_index().assign(block=block))
        group = rate_diag[mask(rate_diag)].groupby('method')
        st = group.agg(mean_bias_pp=('signed_pp', 'mean'), mae_pp=('abs_pp', 'mean'),
                       max_abs_pp=('abs_pp', 'max'), temporal_bias_span_pp=('signed_pp', np.ptp),
                       predicted_span_pp=('predicted_rate', lambda r: 100*np.ptp(r)),
                       n_folds=('signed_pp', 'size'))
        stability.append(st.reset_index().assign(block=block))
    shift = rate_diag.pivot(index='method', columns=['protocol', 'month'], values='signed_pp')
    stability = pd.concat(stability, ignore_index=True)
    for p in ('rolling', 'embargo'):
        july_to_aug = shift[p, '2025-08'] - shift[p, '2025-07']
        stability.loc[stability.block.eq(p), 'july_to_aug_bias_change_pp'] = stability.loc[
            stability.block.eq(p), 'method'].map(july_to_aug)
    return paired, by_fold, scores_fold, pd.concat(summary, ignore_index=True), stability


def run(name):
    started = datetime.now(LIMA)
    guard(fit=True)
    selftest()
    frozen, private, views, design = (load_json(p) for p in (FROZEN, PRIVATE, VIEWS, DESIGN))
    seeds = dict(frozen=frozen['partition_seeds'], historical14=list(range(private['seed_start'],
                 private['seed_start'] + private['partitions'])))
    k = frozen['competition']['lots']
    require(k == 20 and len(seeds['historical14']) == 128, 'Unexpected paired design')
    interactions = design['interactions']
    fields = list(dict.fromkeys([*(c for v in views['views'].values() for c in v),
                                 *design['log_fields'], *(c for pair in interactions for c in pair)]))
    book = pd.read_excel(BOOK, sheet_name='Diccionario', skiprows=5)
    require(set(fields) <= set(book['Variable']) - RESERVED - set(CATS), 'Unauthorized model column')
    raw = pd.read_csv(DATA, usecols=[DATE, Y, *fields], keep_default_na=False, na_values=['', 'NA'],
                      dtype={DATE: 'string', Y: 'int8', **dict.fromkeys(fields, 'float32')})
    dates = pd.to_datetime(raw.pop(DATE), format='%Y-%m-%d', errors='raise')
    labels, x = raw.pop(Y).to_numpy(), raw[fields].to_numpy()
    del raw, book
    months = dates.dt.strftime('%Y-%m').to_numpy()
    require(dates.dt.is_month_end.all() and tuple(sorted(set(months))) == HISTORY, 'Unexpected calendar')
    require(np.isin(labels, [0, 1]).all() and not np.isinf(x).any(), 'Unexpected label/feature values')
    paths = (DATA, BOOK, FROZEN, PRIVATE, VIEWS, DESIGN, ARCHIVE, PROVENANCE, QUALITY, RATE_ARCHIVE, INTEGER,
             Path(__file__).resolve(), OUT/'design.md', ROOT/'scripts/last90_objective.py',
             ROOT/'src/tadq/data.py', ROOT/'src/tadq/evaluation.py')
    hashes = {p.relative_to(ROOT).as_posix(): sha(p) for p in paths}
    archive, rates = load_archives(seeds, hashes)
    plan = [(p, m, np.flatnonzero(i), np.flatnonzero(j)) for p in ('rolling', 'embargo')
            for m, i, j in splits(dates, p)]
    require([(p, m) for p, m, _, _ in plan] == FOLDS, 'Unexpected historical folds')
    out = OUT / name
    out.mkdir(exist_ok=False)
    rows, rate_rows, manifests, models = [], [], [], {}
    for protocol, month, src, tgt in plan:
        t0 = perf_counter()
        key = protocol, month
        hist = tuple(np.unique(months[src]))
        sampled = []
        for m in hist:
            pool = src[months[src] == m]
            rng = np.random.default_rng([SAMPLE_SEED, int(m[-2:])])
            sampled.append(rng.choice(pool, size=N_BAGS * BAG_N, replace=False))
        sample = np.concatenate(sampled)
        a, b = make_basis(x, sample, tgt, [c in design['log_fields'] for c in fields],
                          [(fields.index(i), fields.index(j)) for i, j in interactions])
        reused = hist in models
        if not reused:
            train = np.empty((a.shape[0], a.shape[1] + 1), order='F')
            train[:, :-1], train[:, -1] = a, 1.
            y = labels[sample].reshape(-1, BAG_N).astype(float)
            models[hist] = {arm: fit(train, y, arm) for arm in ARMS}
            del train, y
        del a
        bank = models[hist]
        margins = {arm: b @ w[:-1] + w[-1] for arm, (w, _) in bank.items()}
        del b
        # Target labels are accessed only for scoring after all model weights are fixed.
        y = labels[tgt]
        require(np.isclose(y.mean(), rates.loc[key, 'actual'], atol=1e-14, rtol=0), 'Truth rate mismatch')
        obs, rate_obs = score(key, margins, y, archive, float(rates.loc[key, 'rate']), seeds, k)
        rows.extend(obs)
        rate_rows.extend(rate_obs)
        manifests.append(dict(protocol=protocol, month=month, source_months=hist, reused=reused,
                              eligible_n=len(src), train_n=len(sample), target_n=len(tgt),
                              fit={arm: info for arm, (_, info) in bank.items()}, seconds=perf_counter()-t0))
        print(key, f'{manifests[-1]["seconds"]:.1f}s', {a: round(v['gap'], 6) for a, (_, v) in bank.items()},
              guard(), flush=True)

    rate_diag = pd.DataFrame(rate_rows)
    rate_diag['signed_pp'] = 100 * (rate_diag.predicted_rate - rate_diag.actual_rate)
    rate_diag['abs_pp'] = rate_diag.signed_pp.abs()
    rate_diag['soft_signed_pp'] = 100 * (rate_diag.soft_rate - rate_diag.actual_rate)
    scores = pd.DataFrame(rows)
    paired, delta_folds, scores_folds, summary, stability = reductions(scores, rate_diag)
    outputs = dict(lot_scores=scores, paired_deltas=paired, fold_deltas=delta_folds, fold_scores=scores_folds,
                   summary=summary, rates=rate_diag, temporal_stability=stability)
    for filename, table in outputs.items():
        table.to_csv(out/f'{filename}.csv', index=False)
    manifest = dict(started_lima=started.isoformat(), completed_lima=datetime.now(LIMA).isoformat(),
                    train_stop=STOP.isoformat(), threads=1, pools=threadpool_info(), memory_mib=guard(),
                    sample_seed=SAMPLE_SEED, bags_per_source_month=N_BAGS, bag_size=BAG_N, fields=fields,
                    ridge=RIDGE, optimality_tolerance=TOL, max_cuts=MAX_CUTS, soft_slope=SOFT_SLOPE,
                    versions=dict(python=sys.version, numpy=np.__version__, pandas=pd.__version__),
                    tests=['exhaustive_binary_labelings_1_4_8', 'q_example', 'equal_prevalence_zero_kld'],
                    seeds=seeds, folds=manifests, sha256=hashes,
                    output_hashes={f.name: sha(f) for f in out.glob('*.csv')})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name', default='run', help='fresh output directory basename within worker B')
    parser.add_argument('--self-test', action='store_true', help='only run the synthetic oracle controls')
    args = parser.parse_args()
    require(args.name.replace('-', '').replace('_', '').isalnum(), 'Invalid run name')
    with threadpool_limits(limits=1):
        require(all(p['num_threads'] == 1 for p in threadpool_info()), 'A numerical pool is multithreaded')
        if args.self_test:
            selftest()
            print('Exact separation controls passed')
        else:
            run(args.name)
