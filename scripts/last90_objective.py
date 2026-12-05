"""Historical-only paired comparison of ordinary and month-centered Brier."""

import os
from datetime import datetime, timedelta, timezone
from itertools import combinations
import json
from pathlib import Path
import sys
from time import perf_counter

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
             'BLIS_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[name] = '1'

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))

import numpy as np
import pandas as pd
from scipy.optimize import check_grad, minimize
from scipy.special import expit, logit
from threadpoolctl import threadpool_info, threadpool_limits

from tadq.data import CATS, DATE, RESERVED, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits


OUT = ROOT/'experiments/last90/d'
DATA = ROOT/'datos/entrenamiento.csv'
BOOK = ROOT/'datos/diccionario.xlsx'
FROZEN = ROOT/'configs/frozen.json'
PRIVATE = ROOT/'configs/final_predictive_attack/research.json'
VIEWS = ROOT/'configs/autonomous/screen.json'
DESIGN = ROOT/'configs/v7.json'
ARCHIVE = ROOT/'experiments/ultimate_final/c/lot_scores.csv'
PROVENANCE = ARCHIVE.with_name('manifest.json')
QUALITY = ARCHIVE.with_name('oot_provenance.json')
RATE_ARCHIVE = ROOT/'experiments/final_predictive_attack/panel/folds.csv'
INTEGER = ROOT/'experiments/autonomous_final_loop/integer/integer.csv'
LIMA = timezone(timedelta(hours=-5))
STOP = datetime(2026, 12, 4, 17, tzinfo=LIMA)
HISTORY = ('2025-05', '2025-06', '2025-07', '2025-08')
FOLDS = [('rolling', m) for m in HISTORY[1:]] + [('embargo', m) for m in HISTORY[2:]]
ARMS = ('ordinary_brier', 'centered_brier')
REFERENCE = 'ebm_cap_archive'
QUANTILES = (.005, .25, .5, .75, .995)
RIDGE = .001
MAX_MIB = 750
METRICS = ['mae14', 'mae20']


def load_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def memory_mib():
    if os.name == 'nt':
        from ctypes import sizeof, windll, wintypes, Structure, c_size_t, byref

        class Counters(Structure):
            _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD),
                        *((name, c_size_t) for name in ('peak_rss', 'rss', 'peak_paged',
                          'paged', 'peak_nonpaged', 'nonpaged', 'commit', 'peak_commit', 'private'))]

        counters = Counters()
        counters.cb = sizeof(counters)
        windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        proc = windll.kernel32.GetCurrentProcess()
        ok = windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(proc), byref(counters), counters.cb)
        require(ok, 'Could not read process memory counters')
        return {'peak_rss': counters.peak_rss / 2**20, 'peak_commit': counters.peak_commit / 2**20}
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {'peak_rss': peak / (2**20 if sys.platform == 'darwin' else 2**10)}


def guard(fit=False):
    if fit:
        require(datetime.now(LIMA) < STOP, 'No new fitting at or after 17:00 Lima')
    memory = memory_mib()
    require(max(memory.values()) <= MAX_MIB, 'Process memory budget exceeded')
    return memory


def make_basis(raw, source, target, log_mask, interactions):
    """Fit 5 basis columns per input plus fixed products, writing in place."""
    n_cols = 5 * raw.shape[1] + len(interactions)
    require((len(source) + len(target)) * n_cols * 8 / 2**20 < 225, 'Basis memory budget exceeded')
    a = np.empty((len(source), n_cols), dtype=np.float64, order='F')
    b = np.empty((len(target), n_cols), dtype=np.float64, order='F')
    for j, col in enumerate(raw.T):
        train, test = col[source].astype(float), col[target].astype(float)
        if log_mask[j]:
            train, test = (np.sign(x) * np.log1p(np.abs(x)) for x in (train, test))
        miss_train, miss_test = np.isnan(train), np.isnan(test)
        lo, q1, med, q3, hi = (np.quantile(train[~miss_train], QUANTILES)
                             if (~miss_train).any() else np.zeros(len(QUANTILES)))
        scale = max(q3 - q1, (hi - lo) / 10, 1e-8)
        train[miss_train], test[miss_test] = med, med
        train, test = ((np.clip(x, lo, hi) - med) / scale for x in (train, test))
        for i, knot in enumerate((None, (q1-med)/scale, 0, (q3-med)/scale)):
            a[:, 5*j+i] = train if knot is None else np.maximum(train - knot, 0)
            b[:, 5*j+i] = test if knot is None else np.maximum(test - knot, 0)
        a[:, 5*j+4], b[:, 5*j+4] = miss_train, miss_test
    for offset, (i, j) in enumerate(interactions, start=5 * raw.shape[1]):
        a[:, offset] = a[:, 5*i] * a[:, 5*j]
        b[:, offset] = b[:, 5*i] * b[:, 5*j]
    for x, t in zip(a.T, b.T):
        mu, scale = x.mean(), max(x.std(), .1)
        x -= mu
        x /= scale
        t -= mu
        t /= scale
        np.clip(t, -12, 12, out=t)
        np.clip(x, -12, 12, out=x)
    return a, b


def objective(x, y, group=None):
    offset = logit(y.mean())
    if group is not None:
        sizes = np.bincount(group)

    def loss(beta):
        p = expit(x @ beta[1:] + beta[0] + offset)
        e = p - y
        if group is not None:
            e -= (np.bincount(group, weights=e) / sizes)[group]
        # Demeaning is an orthogonal projection; the projected e already sums to zero by group.
        g = (2 / len(y)) * e * p * (1 - p)
        return e @ e / len(y) + RIDGE * (beta @ beta), np.r_[g.sum(), x.T @ g] + 2 * RIDGE * beta

    return loss, offset


def controls():
    rng = np.random.default_rng(2026)
    x, y, z = rng.normal(size=(12, 3)), np.tile([0., 1.], 6), rng.normal(size=4)
    group = np.repeat(np.arange(3), 4)
    for g in (None, group):
        loss, _ = objective(x, y, g)
        require(check_grad(lambda h: loss(h)[0], lambda h: loss(h)[1], z) < 1e-7, 'Gradient check failed')
    loss, _ = objective(x, y, group)
    require(abs(loss(np.zeros(4))[0] - .25) < 1e-12, 'Centered-null check failed')
    e = np.array([-.4, .2, .1, .8, -.3])
    e -= e.mean()
    empirical = np.mean([e[list(i)].sum() ** 2 for i in combinations(range(len(e)), 2)])
    require(abs(empirical - 2 * (len(e) - 2) / (len(e) - 1) * np.mean(e**2)) < 1e-12,
            'Exact uniform-lot identity failed')


def load_archives(seeds, hashes):
    for path in (DATA, BOOK, FROZEN, PRIVATE, ROOT/'src/tadq/evaluation.py'):
        name = path.relative_to(ROOT).as_posix()
        require(load_json(PROVENANCE)['sha256'][name] == hashes[name], 'Champion lineage mismatch')
    archive = pd.read_csv(ARCHIVE).query("method == 'ebm_cap'").drop(columns='method')
    archive = archive.set_index(['protocol', 'month', 'panel', 'mode', 'seed'], verify_integrity=True)
    expected = {(p, m, panel, mode, seed) for p, m in FOLDS for panel, z in seeds.items()
                for seed in z for mode in ('operational', 'oracle_macro')}
    require(set(archive.index) == expected, 'Champion paired panel mismatch')
    integer = pd.read_csv(INTEGER).query("method == 'restos' and scenario in ['observed', 'oracle']").copy()
    integer['panel'] = integer['sample'].map({'fold': 'frozen', 'paired': 'historical14'})
    integer['mode'] = integer['scenario'].map({'observed': 'operational', 'oracle': 'oracle_macro'})
    integer = integer.set_index(archive.index.names, verify_integrity=True).rename(columns={'mae': 'mae20'})
    require(set(integer.index) == {idx for idx in expected if idx[2] == 'frozen' or idx[3] == 'operational'},
            'Independent integer panel mismatch')
    np.testing.assert_allclose(archive.loc[integer.index, METRICS], integer[METRICS], atol=1e-12, rtol=0)
    rates = pd.read_csv(RATE_ARCHIVE).query("method == 'ebm_cap' and scenario == 'observed'")
    rates = rates.set_index(['protocol', 'month'], verify_integrity=True)
    require(set(rates.index) == set(FOLDS), 'Champion rate archive mismatch')
    require({(r['protocol'], r['month']) for r in load_json(QUALITY) if r['quality'] == 1} == set(FOLDS),
            'Historical champion quality is not 1 throughout')
    for key in FOLDS:
        saved = archive.loc[(*key, 'historical14', 'operational'), 'mae14'].mean()
        np.testing.assert_allclose(saved, rates.loc[key, 'mae14'], atol=1e-12, rtol=0)
    return archive, rates


def score(key, p, truth, archive, rate, seeds, k):
    n = len(truth)
    y_total = int(truth.sum())
    predictions = {'operational': {name: reconcile(raw, rate, 1) for name, raw in p.items()}}
    predictions['oracle_macro'] = {name: reconcile(raw, y_total / n, 1) for name, raw in p.items()}
    rows, diagnostics = [], []
    for mode, bank in predictions.items():
        desired = rate if mode == 'operational' else y_total / n
        for name, q in bank.items():
            require(abs(q.mean() - desired) < 1e-12, 'Macro rate was not held fixed')
            err = q - truth
            diagnostics.append(dict(protocol=key[0], month=key[1], mode=mode, method=name,
                                    macro=float(q.mean()), brier=float(np.mean(err**2)),
                                    centered_brier=float(np.var(err))))
    for panel, seeds_in_panel in seeds.items():
        for seed, lot, order in partitions(n, k, seeds_in_panel):
            sizes = np.bincount(lot, minlength=k)
            actual = aggregate(truth, lot, k)
            for mode, bank in predictions.items():
                c = archive.loc[(*key, panel, mode, seed)]
                total = int(np.rint(rate * n)) if mode == 'operational' else y_total
                require(c.actual_total == y_total and c.predicted_total == total, 'Archived fold totals differ')
                common = dict(protocol=key[0], month=key[1], panel=panel, mode=mode, seed=seed)
                rows.append(common | dict(method=REFERENCE, mae14=c.mae14, mae20=c.mae20))
                for name, q in bank.items():
                    counts = round_counts(aggregate(q, lot, k), sizes)
                    require(counts.sum() == total, 'Integer total differs from champion total')
                    error = np.abs(counts - actual)
                    rows.append(common | dict(method=name, mae14=error[order[:14]].mean(), mae20=error.mean()))
    return rows, diagnostics


def summarize(table):
    keys = ['protocol', 'month', 'panel', 'mode', 'seed']
    pairs = table.pivot(index=keys, columns='method', values=METRICS)
    require(not pairs.isna().any().any(), 'Incomplete paired scores')
    deltas = []
    for challenger, base in ((ARMS[1], ARMS[0]), (ARMS[0], REFERENCE), (ARMS[1], REFERENCE)):
        d = pd.DataFrame({m: pairs[m][challenger] - pairs[m][base] for m in METRICS})
        base_values = pd.DataFrame({f'{m}_base': pairs[m][base] for m in METRICS})
        deltas.append(d.join(base_values).reset_index().assign(challenger=challenger, comparator=base))
    paired = pd.concat(deltas, ignore_index=True)
    pairs_by_fold = paired.groupby(keys[:-1] + ['challenger', 'comparator'], sort=False)
    fold = pairs_by_fold.agg(delta_mae14=('mae14', 'mean'), delta_mae20=('mae20', 'mean'),
                             mae14_base=('mae14_base', 'mean'), mae20_base=('mae20_base', 'mean'),
                             win14=('mae14', lambda x: (x < -1e-10).mean()), seeds=('mae14', 'size')).reset_index()
    for m in METRICS:
        fold[m] = fold[f'{m}_base'] + fold[f'delta_{m}']
    blocks = {'rolling': fold.protocol.eq('rolling'), 'embargo': fold.protocol.eq('embargo'),
              'normal': fold.protocol.eq('rolling') & fold.month.ne('2025-07'),
              'shock': fold.protocol.eq('rolling') & fold.month.eq('2025-07')}
    measures = METRICS + ['delta_mae14', 'delta_mae20', 'mae14_base', 'mae20_base', 'win14']
    summary = pd.concat([fold.loc[ix].groupby(['panel', 'mode', 'challenger', 'comparator'], sort=False)
                         [measures].mean().reset_index().assign(block=name) for name, ix in blocks.items()],
                        ignore_index=True)
    return paired, fold, summary


def run():
    started = datetime.now(LIMA)
    guard(fit=True)
    controls()
    frozen, private, views, design = [load_json(p) for p in (FROZEN, PRIVATE, VIEWS, DESIGN)]
    seeds = dict(frozen=frozen['partition_seeds'], historical14=list(range(private['seed_start'],
                 private['seed_start'] + private['partitions'])))
    k = frozen['competition']['lots']
    require(k == 20, 'Unexpected lot count')
    interactions = design['interactions']
    fields = list(dict.fromkeys([*(c for v in views['views'].values() for c in v),
                                *design['log_fields'], *(c for pair in interactions for c in pair)]))
    book = pd.read_excel(BOOK, sheet_name='Diccionario', skiprows=5)
    require(set(fields) <= set(book['Variable']) - RESERVED - set(CATS), 'Unauthorized model column')
    raw = pd.read_csv(DATA, usecols=[DATE, Y, *fields], keep_default_na=False, na_values=['', 'NA'],
                      dtype={DATE: 'string', Y: 'int8', **dict.fromkeys(fields, 'float32')})
    dates = pd.to_datetime(raw.pop(DATE), format='%Y-%m-%d', errors='raise')
    labels = raw.pop(Y).to_numpy()
    x = raw[fields].to_numpy()
    del raw, book
    month = dates.dt.strftime('%Y-%m').to_numpy()
    require(dates.dt.is_month_end.all() and tuple(sorted(set(month))) == HISTORY, 'Unexpected historical dates')
    require(np.isin(labels, [0, 1]).all() and not np.isinf(x).any(), 'Unexpected label/feature values')
    paths = (DATA, BOOK, FROZEN, PRIVATE, VIEWS, DESIGN, ARCHIVE, PROVENANCE, QUALITY, RATE_ARCHIVE, INTEGER,
             Path(__file__).resolve(), ROOT/'src/tadq/data.py', ROOT/'src/tadq/evaluation.py')
    hashes = {p.relative_to(ROOT).as_posix(): sha(p) for p in paths}
    archive, rates = load_archives(seeds, hashes)
    plan = [(p, m, np.flatnonzero(i), np.flatnonzero(j)) for p in ('rolling', 'embargo')
            for m, i, j in splits(dates, p)]
    require([(p, m) for p, m, _, _ in plan] == FOLDS, 'Unexpected five-fold plan')
    manifests, fits, rows, diagnostics = [], {}, [], []
    (OUT/'run').mkdir(exist_ok=False)
    out = OUT/'run'
    for protocol, target_month, source, target in plan:
        t0 = perf_counter()
        key = protocol, target_month
        hist, group = np.unique(month[source], return_inverse=True)
        hist = tuple(hist)
        needs_fit = hist not in fits
        guard(fit=needs_fit)
        a, b = make_basis(x, source, target, [c in design['log_fields'] for c in fields],
                          [(fields.index(i), fields.index(j)) for i, j in interactions])
        if needs_fit:
            estimates, fit_info = {}, {}
            for method in ARMS:
                guard(fit=True)
                time_fit = datetime.now(LIMA).isoformat()
                loss, offset = objective(a, labels[source].astype(float), group if method == ARMS[1] else None)
                result = minimize(loss, np.zeros(a.shape[1] + 1), jac=True, method='L-BFGS-B',
                                  options={'gtol': 2e-7, 'ftol': 1e-11, 'maxiter': 300})
                grad_max = float(np.max(np.abs(result.jac)))
                require(result.success and grad_max < 1e-5, 'Brier optimization did not converge')
                estimates[method] = (result.x, offset)
                fit_info[method] = dict(started_lima=time_fit, iterations=result.nit,
                                        train_loss=result.fun, grad_max=grad_max)
                del loss
                guard()
            fits[hist] = estimates, fit_info
        estimates, fit_info = fits[hist]
        probs = {name: expit(b @ beta[1:] + beta[0] + offset) for name, (beta, offset) in estimates.items()}
        del a, b
        # Outer labels are used only after freezing both shapes; only oracle probabilities use their mean.
        y = labels[target]
        rate = float(rates.loc[key, 'rate'])
        require(np.isclose(y.mean(), rates.loc[key, 'actual'], atol=1e-14, rtol=0), 'Historical outcome mismatch')
        pairs, diags = score(key, probs, y, archive, rate, seeds, k)
        rows.extend(pairs)
        diagnostics.extend(diags)
        manifests.append(dict(protocol=protocol, month=target_month, source_months=hist, reused=not needs_fit,
                              source_n=len(source), target_n=len(target), fit=fit_info, seconds=perf_counter()-t0))
        print(protocol, target_month, f'{manifests[-1]["seconds"]:.1f}s', f'peak MiB={guard()}', flush=True)

    scores = pd.DataFrame(rows)
    paired, fold, summary = summarize(scores)
    for name, table in [('lot_scores', scores), ('paired_deltas', paired), ('fold_deltas', fold),
                        ('summary', summary), ('brier_diagnostics', pd.DataFrame(diagnostics))]:
        table.to_csv(out/f'{name}.csv', index=False)
    manifest = dict(started_lima=started.isoformat(), completed_lima=datetime.now(LIMA).isoformat(),
                    train_stop=STOP.isoformat(), sha256=hashes, threads=1, pools=threadpool_info(),
                    controls=['ordinary_gradient', 'centered_gradient', 'centered_null', 'exact_uniform_lot'],
                    ridge=RIDGE, quantiles=QUANTILES, fields=fields, interactions=interactions,
                    seeds=seeds, memory_mib=guard(), folds=manifests,
                    versions=dict(python=sys.version, numpy=np.__version__, pandas=pd.__version__),
                    output_hashes={f.name: sha(f) for f in out.glob('*.csv')})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    with threadpool_limits(limits=1):
        require(all(p['num_threads'] == 1 for p in threadpool_info()), 'A numerical pool is multithreaded')
        run()
