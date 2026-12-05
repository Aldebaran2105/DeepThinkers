"""Historical-only split-level quantification forests; see experiments/qlearn/a/spec.md."""

import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
import json
from pathlib import Path
from time import perf_counter

for var in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
            'BLIS_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[var] = '1'
sys.dont_write_bytecode = True

import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeClassifier
from threadpoolctl import threadpool_info, threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from tadq.data import CATS, DATE, RESERVED, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits

OUT = ROOT / 'experiments/qlearn/a'
DATA = 'datos/entrenamiento.csv'
BOOK = 'datos/diccionario.xlsx'
VIEWS = 'configs/autonomous/screen.json'
FROZEN = 'configs/frozen.json'
PRIVATE = 'configs/final_predictive_attack/research.json'
ARCHIVE = 'experiments/ultimate_final/c/lot_scores.csv'
LINEAGE = 'experiments/ultimate_final/c/manifest.json'
PANEL = 'experiments/final_predictive_attack/panel/folds.csv'
EVAL = 'src/tadq/evaluation.py'
HISTORY = ('2025-05', '2025-06', '2025-07', '2025-08')
FOLDS = [('rolling', m) for m in HISTORY[1:]] + [('embargo', m) for m in HISTORY[2:]]
ARMS = ('rf', 'qeb', 'cqb', 'hybrid', 'hybrid_stable')
SEED = 2026
TREES, DEPTH, MIN_LEAF = 16, 5, 150
BINS = 34  # 31 quantiles + a zero cut + one finite bin above the last + missing
MAX_FEATURES = 3
LIMA = timezone(timedelta(hours=-5))
STOP = datetime(2026, 12, 4, 17, 10, tzinfo=LIMA)
GUARD_MB = 650
REF = 'ebm_cap_archive'


def read_json(name):
    return json.loads((ROOT / name).read_text(encoding='utf-8'))


def guard(fit=False):
    if fit:
        require(datetime.now(LIMA) < STOP, 'No new training starts at or after 17:10 Lima')
    if sys.platform == 'win32':
        import ctypes as ct
        from ctypes import wintypes as wt

        class Counters(ct.Structure):
            _fields_ = [('cb', wt.DWORD), ('faults', wt.DWORD)] + [
                (k, ct.c_size_t) for k in ('peak_ws', 'ws', 'peak_pool', 'pool',
                                          'peak_nonpool', 'nonpool', 'page', 'peak_page')]

        process = ct.windll.kernel32.GetCurrentProcess
        process.restype = wt.HANDLE
        query = ct.windll.psapi.GetProcessMemoryInfo
        query.argtypes = [wt.HANDLE, ct.POINTER(Counters), wt.DWORD]
        info = Counters()
        require(query(process(), ct.byref(info), ct.sizeof(info)), 'Cannot get peak memory')
        mb = info.peak_ws / 1e6
    else:
        import resource
        mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == 'darwin' else 1024) / 1e6
    require(mb <= GUARD_MB, f'Peak working set exceeds {GUARD_MB} MB: {mb:.1f}')
    return mb


def historical_fields():
    fields = [c for view in read_json(VIEWS)['views'].values() for c in view]
    sheet = pd.read_excel(ROOT / BOOK, sheet_name='Diccionario', skiprows=5)
    require(len(set(fields)) == len(fields) == 13, 'Unexpected view fields')
    require(set(fields) <= set(sheet['Variable']) - RESERVED - set(CATS), 'Unauthorized field')
    return fields


def load_history(fields):
    columns = [DATE, Y, *fields]
    types = {DATE: 'string', Y: 'int8', **dict.fromkeys(fields, 'float32')}
    chunks = list(pd.read_csv(ROOT / DATA, usecols=columns, dtype=types, chunksize=16384,
                              keep_default_na=False, na_values=['', 'NA']))
    raw = pd.concat(chunks, ignore_index=True)
    del chunks
    dates = pd.to_datetime(raw.pop(DATE), format='%Y-%m-%d', errors='raise')
    y, x = raw.pop(Y).to_numpy(), raw[fields].to_numpy()
    month = dates.dt.strftime('%Y-%m').to_numpy()
    require(dates.dt.is_month_end.all() and tuple(sorted(set(month))) == HISTORY, 'Invalid historical dates')
    require(np.isin(y, [0, 1]).all() and not np.isinf(x).any(), 'Invalid inputs')
    return dates, month, y, x


def grow_cal(source, month):
    grow, leaf, acc = [], [], []
    hist = tuple(sorted(set(month[source])))
    for m in hist:
        rows = source[month[source] == m]
        rows = np.random.default_rng(SEED + HISTORY.index(m)).permutation(rows)
        first = len(rows) // 5
        leaf.append(rows[:first // 2])
        acc.append(rows[first // 2:first])
        grow.append(rows[first:])
    a, b, c = map(np.concatenate, (grow, leaf, acc))
    np.testing.assert_array_equal(np.sort(np.r_[a, b, c]), source)
    return hist, a, b, c


def bins_fit(x, grow):
    edges = []
    for c in x.T:
        v = c[grow]
        v = v[np.isfinite(v)]
        q = np.quantile(v, np.arange(1, 32) / 32) if v.size else np.array([])
        edges.append(np.unique(np.r_[q, 0]))
    return edges


def bins_apply(x, rows, edges):
    out = np.empty((len(rows), len(edges)), dtype=np.uint8)
    for j, cuts in enumerate(edges):
        v = x[rows, j]
        out[:, j] = np.where(np.isnan(v), 0, np.searchsorted(cuts, v, side='left') + 1)
    return out


def stats(counts):
    """From month × class × option node counts: hard FP/FN, weighted Gini, soft score sum."""
    neg, pos = counts.sum(axis=0)
    hard = pos > neg
    p = pos / np.maximum(1, neg + pos)
    return np.stack((neg * hard, pos * ~hard, 2 * neg * p)), counts * p


class QuantTree:
    """Greedy histogram splitter updating tree-global confusion after every committed split."""

    def __init__(self, method, seed, min_leaf=MIN_LEAF, max_features=MAX_FEATURES, depth=DEPTH):
        self.method = method
        self.rng = np.random.default_rng(seed)
        self.min_leaf, self.max_features, self.depth = min_leaf, max_features, depth
        self.nodes = []

    def loss(self, confusion, soft):
        fp, fn, gini = confusion / self.n
        imbalance = np.abs(fp - fn)
        if self.method == 'qeb':
            return imbalance
        if self.method == 'cqb':
            return imbalance * (fp + fn)
        val = gini + .25 * imbalance
        if self.method == 'hybrid_stable' and self.month_n > 1:
            val = val + .25 * (soft / self.denom).var(axis=0).mean(axis=0)
        return val

    def fit(self, x, y, month):
        self.n, self.month_n = len(y), int(month.max()) + 1
        codes = month * 2 + y
        counts = np.bincount(codes, minlength=self.month_n * 2).reshape(self.month_n, 2, 1)
        self.denom = np.maximum(counts, 1)
        sc, ss = stats(counts)
        self._grow(x, codes, np.arange(self.n), counts, sc, ss, 0)
        del self.denom
        return self

    def _grow(self, x, codes, ix, counts, global_c, global_s, depth):
        node = len(self.nodes)
        neg, pos = counts.sum(axis=0)[:, 0]
        hard = int(pos > neg)
        self.nodes.append((-1, -1, -1, -1, hard, depth))
        if depth == self.depth or len(ix) < 2 * self.min_leaf or min(neg, pos) == 0:
            return node, global_c, global_s
        cs, ss = stats(counts)
        base = float(self.loss(global_c, global_s)[0])
        outside_c, outside_s = global_c - cs, global_s - ss
        scaled = codes[ix].astype(np.intp) * BINS
        best = None
        for feature in self.rng.choice(x.shape[1], size=self.max_features, replace=False):
            v = x[ix, feature]
            bins = np.bincount(scaled + v, minlength=self.month_n * 2 * BINS)
            bins = bins.reshape(self.month_n, 2, BINS)
            left = bins.cumsum(axis=-1)[..., :-1]
            right = counts - left
            ns = left.sum(axis=(0, 1))
            good = ((ns >= self.min_leaf) & (len(ix) - ns >= self.min_leaf)
                    & (bins[..., :-1].sum(axis=(0, 1)) > 0))
            if not good.any():
                continue
            lc, ls = stats(left)
            rc, rs = stats(right)
            after_c, after_s = outside_c + lc + rc, outside_s + ls + rs
            losses = np.where(good, self.loss(after_c, after_s), np.inf)
            cut = int(losses.argmin())
            if losses[cut] < base - 1e-12:
                base = losses[cut]
                best = (int(feature), cut, left[..., [cut]], right[..., [cut]],
                        after_c[..., [cut]], after_s[..., [cut]])
        if best is None:
            return node, global_c, global_s
        feature, cut, lcount, rcount, gc, gs = best
        mask = x[ix, feature] <= cut
        li, gc, gs = self._grow(x, codes, ix[mask], lcount, gc, gs, depth + 1)
        ri, gc, gs = self._grow(x, codes, ix[~mask], rcount, gc, gs, depth + 1)
        self.nodes[node] = (feature, cut, li, ri, hard, depth)
        return node, gc, gs

    def apply(self, x):
        out = np.empty(len(x), dtype=np.intp)

        def visit(node, ix):
            feature, cut, li, ri, _, _ = self.nodes[node]
            if feature < 0:
                out[ix] = node
            else:
                mask = x[ix, feature] <= cut
                visit(li, ix[mask])
                visit(ri, ix[~mask])

        visit(0, np.arange(len(x)))
        return out


def fit_bank(x, y, month, cal_x, cal_y, fields):
    bank = {arm: [] for arm in ARMS}
    diag = []
    for i in range(TREES):
        seed = SEED + i
        draw = np.random.default_rng(seed).integers(len(y), size=len(y), dtype=np.int32)
        a, b, group = x[draw], y[draw], month[draw]
        for method in ARMS:
            guard(fit=True)
            if method == 'rf':
                tree = DecisionTreeClassifier(max_depth=DEPTH, min_samples_leaf=MIN_LEAF,
                                              max_features=MAX_FEATURES, random_state=seed).fit(a, b)
                f = tree.tree_.feature
                hard = (tree.tree_.value[:, 0, 1] > .5).astype(np.int8)
                maxdepth = tree.tree_.max_depth
            else:
                tree = QuantTree(method, seed).fit(a, b, group)
                f = [t[0] for t in tree.nodes]
                hard = np.array([t[4] for t in tree.nodes], dtype=np.int8)
                maxdepth = max(t[5] for t in tree.nodes)
            hits = Counter(fields[j] for j in f if j >= 0)
            ci = tree.apply(cal_x)
            n = np.bincount(ci, minlength=len(hard))
            p = (np.bincount(ci, weights=cal_y, minlength=len(hard)) + 20 * cal_y.mean()) / (n + 20)
            bank[method].append((tree, p, hard))
            diag.append(dict(method=method, tree=i, depth=maxdepth, splits=hits.total(),
                             uncalibrated_leaves=int(((n == 0) & (np.asarray(f) < 0)).sum()),
                             **{c: hits[c] for c in fields}))
    return bank, diag


def predict(forest, x):
    p, h = np.zeros(len(x)), np.zeros(len(x))
    for tree, probs, hard in forest:
        idx = tree.apply(x)
        p += probs[idx]
        h += hard[idx]
    return p / len(forest), h / len(forest)


def adjust(target, calib, y, threshold):
    h, ref = target >= threshold, calib >= threshold
    fpr, tpr = (float(ref[y == k].mean()) for k in (0, 1))
    cc = float(h.mean())
    separation = tpr - fpr
    raw = (cc - fpr) / separation if separation >= .05 else None
    acc = float(np.clip(raw, 0, 1)) if raw is not None else float(target.mean())
    return acc, dict(threshold=threshold, cc=cc, tpr=tpr, fpr=fpr, separation=separation,
                     acc_raw=raw, acc_supported=raw is not None,
                     acc_clipped=raw is not None and raw != acc)


def checks():
    # Hard-majority balance favors a smaller positive leaf; Gini favors a different cut.
    y = np.repeat([1, 0, 1, 0, 1, 0], [2, 1, 2, 5, 2, 40]).astype(np.int8)
    x = np.repeat([1, 2, 3], [3, 7, 42]).reshape(-1, 1).astype(np.uint8)
    g = np.zeros_like(y)
    for arm in ARMS[1:]:
        t = QuantTree(arm, SEED, min_leaf=1, max_features=1, depth=2).fit(x, y, g)
        require(t.nodes[0][0] == 0, f'{arm} failed a favorable split')
        ids = t.apply(x)
        require(all(t.nodes[j][0] == -1 for j in ids), 'Non-leaf routes')
        guess = np.array([t.nodes[i][4] for i in ids])
        require(guess.sum() == 3, 'Incorrect hard predictions')
    constant = QuantTree('qeb', SEED, min_leaf=1, max_features=1).fit(x, np.zeros_like(y), g)
    require(len(constant.nodes) == 1, 'Pure node was split')
    test, info = adjust(np.array([.2, .4, .4, .4]), np.array([.15, .3, .3, .5]),
                        np.array([0, 0, 1, 1]), .25)
    require(test == .5 and info['acc_supported'], 'ACC recovery control failed')
    test, info = adjust(np.array([.6, .4]), np.array([.4, .4]), np.array([0, 1]), .25)
    require(test == .5 and not info['acc_supported'], 'ACC abstention control failed')


def archives(seeds, hashes):
    lineage = read_json(LINEAGE)['sha256']
    for f in (DATA, BOOK, FROZEN, PRIVATE, EVAL, VIEWS):
        require(hashes[f] == lineage[f], f'Archive lineage differs for {f}')
    lot = pd.read_csv(ROOT / ARCHIVE).query("method == 'ebm_cap'")
    lot = lot.set_index(['protocol', 'month', 'panel', 'mode', 'seed'], verify_integrity=True)
    exp = {(p, m, panel, mode, s) for p, m in FOLDS for panel, vals in seeds.items()
           for s in vals for mode in ('operational', 'oracle_macro')}
    require(set(lot.index) == exp, 'EBM archive seed/panel mismatch')
    rates = pd.read_csv(ROOT / PANEL).query("method == 'ebm_cap' and scenario == 'observed'")
    rates = rates.set_index(['protocol', 'month'], verify_integrity=True)
    require(set(rates.index) == set(FOLDS), 'Missing EBM folds')
    for key in FOLDS:
        saved = lot.loc[(*key, 'historical14', 'operational'), 'mae14'].mean()
        np.testing.assert_allclose(saved, rates.loc[key, 'mae14'], atol=1e-12, rtol=0)
    return lot, rates


def score(key, q, y, seeds, k, archive, rate):
    rows = []
    ny = int(y.sum())
    for panel, vals in seeds.items():
        for seed, lot, order in partitions(len(y), k, vals):
            ids = order[:14]
            n, real = np.bincount(lot, minlength=k), aggregate(y, lot, k)
            common = dict(protocol=key[0], month=key[1], panel=panel, seed=seed)
            for mode, methods in q.items():
                row = common | dict(mode=mode)
                if mode in ('operational', 'oracle_macro'):
                    a = archive.loc[(*key, panel, mode, seed)]
                    total = int(np.rint(rate * len(y))) if mode == 'operational' else ny
                    require(a.predicted_total == total and a.actual_total == ny, 'Archive total differs')
                    rows.append(row | dict(method=REF, int_mae14=a.mae14, int_mae20=a.mae20))
                for label, prob in methods.items():
                    values = aggregate(prob, lot, k)
                    rounded = round_counts(values, n)
                    require(rounded.sum() == np.rint(prob.sum()), 'Integer reconciliation failed')
                    cont, ints = np.abs(values - real), np.abs(rounded - real)
                    rows.append(row | dict(method=label, mae14=cont[ids].mean(), mae20=cont.mean(),
                                           int_mae14=ints[ids].mean(), int_mae20=ints.mean()))
    return rows


def summarize(scores, rates, ebm_rates):
    keys = ['protocol', 'month', 'panel', 'mode', 'method']
    fields = ['mae14', 'mae20', 'int_mae14', 'int_mae20']
    fold = scores.groupby(keys, sort=False)[fields].mean().reset_index()
    # Continuous EBM MAE20 uses frozen seeds, per the rate panel; no paired values available.
    for key, value in ebm_rates['mae'].items():
        pick = ((fold.protocol == key[0]) & (fold.month == key[1]) & (fold.panel == 'frozen')
                & (fold['mode'] == 'operational') & (fold.method == REF))
        fold.loc[pick, 'mae20'] = value
    fold = fold.merge(rates[['protocol', 'month', 'mode', 'method', 'rate', 'actual', 'signed_pp', 'abs_pp']],
                      on=['protocol', 'month', 'mode', 'method'], how='left', validate='many_to_one')
    blocks = {'rolling': fold.protocol.eq('rolling'), 'embargo': fold.protocol.eq('embargo'),
              'normal': fold.protocol.eq('rolling') & fold.month.ne('2025-07'),
              'shock': fold.protocol.eq('rolling') & fold.month.eq('2025-07')}
    summary = pd.concat([fold.loc[mask].groupby(keys[2:], sort=False)[fields + ['signed_pp', 'abs_pp']]
                         .mean().reset_index().assign(block=label) for label, mask in blocks.items()],
                        ignore_index=True)
    table = scores.pivot(index=['protocol', 'month', 'panel', 'mode', 'seed'], columns='method',
                         values='int_mae14')
    diffs = []
    for arm in ARMS[1:]:
        for method, ref in ((arm, 'rf'), (arm, REF), (arm + '_pcc', 'rf_pcc'),
                            (arm + '_acc', 'rf_acc')):
            diffs.append((table[method] - table[ref]).dropna().rename('delta_int_mae14')
                         .reset_index().assign(challenger=method, comparator=ref))
    for arm in ARMS:
        diffs.append((table[arm + '_acc'] - table[arm + '_pcc']).dropna().rename('delta_int_mae14')
                     .reset_index().assign(challenger=arm + '_acc', comparator=arm + '_pcc'))
        direct = table.xs('direct', level='mode')
        reference = table.xs('operational', level='mode')[REF]
        for method in (arm + '_acc', arm + '_pcc'):
            diffs.append((direct[method] - reference).rename('delta_int_mae14').reset_index()
                         .assign(mode='direct', challenger=method, comparator=REF))
    return fold, summary, pd.concat(diffs, ignore_index=True)


def run():
    started = datetime.now(LIMA)
    guard(fit=True)
    checks()
    fields = historical_fields()
    frozen, private = read_json(FROZEN), read_json(PRIVATE)
    k = frozen['competition']['lots']
    require(k == 20 and private['seed_start'] == 81927 and private['partitions'] == 128, 'Partition mismatch')
    seeds = dict(frozen=frozen['partition_seeds'], historical14=list(range(81927, 81927 + 128)))
    paths = (DATA, BOOK, VIEWS, FROZEN, PRIVATE, ARCHIVE, LINEAGE, PANEL, EVAL,
             'src/tadq/data.py', 'scripts/qlearn_trees.py', 'experiments/qlearn/a/spec.md')
    hashes = {name: sha(ROOT / name) for name in paths}
    archive, rates = archives(seeds, hashes)
    dates, month, y, x = load_history(fields)
    plan = [(p, m, np.flatnonzero(tr), np.flatnonzero(te)) for p in ('rolling', 'embargo')
            for m, tr, te in splits(dates, p)]
    require([(p, m) for p, m, _, _ in plan] == FOLDS, 'Five-fold layout differs')
    guard()
    out = OUT / 'run'
    out.mkdir(exist_ok=False)
    models, manifests, all_scores, rate_rows, tree_rows = {}, [], [], [], []
    for protocol, target_month, source, target in plan:
        t0 = perf_counter()
        key = protocol, target_month
        common = dict(protocol=protocol, month=target_month)
        hist, grow, leaf, cal = grow_cal(source, month)
        new_fit = hist not in models
        if new_fit:
            guard(fit=True)
            fit_started = datetime.now(LIMA).isoformat()
            edges = bins_fit(x, grow)
            a, b, c = (bins_apply(x, i, edges) for i in (grow, leaf, cal))
            g = np.searchsorted(hist, month[grow])
            bank, stats_rows = fit_bank(a, y[grow], g, b, y[leaf], fields)
            models[hist] = (edges, bank, {m: predict(bank[m], c)[0] for m in ARMS}, fit_started)
            tree_rows.extend(d | dict(source_months=';'.join(hist)) for d in stats_rows)
            del a, b, c
        edges, bank, calibrations, fit_started = models[hist]
        target_x = bins_apply(x, target, edges)
        available = {m: predict(bank[m], target_x) for m in ARMS}
        # Outer labels first accessed after the model and ACC calibration are fixed.
        grow_rate = float(y[grow].mean())
        estimates = {m: adjust(p, calibrations[m], y[cal], grow_rate) for m, (p, _) in available.items()}
        truth = y[target]
        actual, rate = float(truth.mean()), float(rates.loc[key, 'rate'])
        np.testing.assert_allclose(actual, rates.loc[key, 'actual'], atol=1e-14, rtol=0)
        q = {'direct': {}, 'operational': {}, 'oracle_macro': {}}
        for method, (p, hard) in available.items():
            acc, diagnostics = estimates[method]
            q['direct'][method + '_pcc'] = p
            q['direct'][method + '_acc'] = reconcile(p, acc, 1)
            q['operational'][method] = reconcile(p, rate, 1)
            q['oracle_macro'][method] = reconcile(p, actual, 1)
            diagnostics |= dict(hard_leaf_cc=float(hard.mean()))
            for name in (method + '_pcc', method + '_acc'):
                rate_rows.append(common | dict(method=name, mode='direct',
                                               rate=float(q['direct'][name].mean())) | diagnostics)
        for mode, fixed in [('operational', rate), ('oracle_macro', actual)]:
            q[mode]['uniform'] = np.full(len(target), fixed)
            for method, p in q[mode].items():
                np.testing.assert_allclose(p.mean(), fixed, atol=1e-12, rtol=0)
                rate_rows.append(common | dict(method=method, mode=mode, rate=fixed))
            rate_rows.append(common | dict(method=REF, mode=mode, rate=fixed))
        for row in rate_rows[-(2 * len(ARMS) + 2 * (len(ARMS) + 2)):]:
            row.update(actual=actual, signed_pp=100 * (row['rate'] - actual),
                       abs_pp=100 * abs(row['rate'] - actual))
        all_scores.extend(score(key, q, truth, seeds, k, archive, rate))
        manifests.append(common | dict(source_months=hist, new_fit=new_fit, fit_started_lima=fit_started,
                                       grow_n=len(grow), leaf_n=len(leaf), acc_cal_n=len(cal), target_n=len(target),
                                       seconds=perf_counter() - t0, peak_working_set_mb=guard()))
        print(protocol, target_month, f'{manifests[-1]["seconds"]:.2f}s', f'peak={guard():.1f} MB', flush=True)

    scores, macro = pd.DataFrame(all_scores), pd.DataFrame(rate_rows)
    require(len(scores) == 5 * 138 * 24, 'Incomplete paired lot panel')
    fold, summary, diff = summarize(scores, macro, rates)
    for name, table in [('lot_scores', scores), ('macro', macro), ('folds', fold), ('summary', summary),
                        ('paired_deltas', diff), ('trees', pd.DataFrame(tree_rows))]:
        table.to_csv(out / f'{name}.csv', index=False)
    manifest = dict(started_lima=started.isoformat(), completed_lima=datetime.now(LIMA).isoformat(),
                    train_stop=STOP.isoformat(), sha256=hashes, fields=fields, seeds=seeds,
                    max_depth=DEPTH, min_leaf=MIN_LEAF, n_trees=TREES, fits=manifests,
                    versions={p: version(p) for p in ('pandas', 'numpy', 'scikit-learn', 'scipy')},
                    pools=threadpool_info(), peak_working_set_mb=guard(),
                    outputs={p.name: sha(p) for p in out.glob('*.csv')})
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    with threadpool_limits(limits=1):
        require(all(p['num_threads'] == 1 for p in threadpool_info()), 'Unexpected numerical thread count')
        run()
