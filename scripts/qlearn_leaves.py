"""Historical quantification from independently calibrated forest occupancies."""
import argparse
import ctypes
from datetime import datetime, timedelta, timezone
from itertools import combinations
import json
import os
from pathlib import Path
import sys
from time import perf_counter

for var in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
            'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[var] = '1'
sys.path.insert(0, str(Path('src').resolve()))

import numpy as np
import pandas as pd
from scipy.optimize import brentq, minimize_scalar
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from threadpoolctl import threadpool_limits

from tadq.data import DATE, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits

OUT = Path('experiments/qlearn/c')
HISTORY = Path('datos/entrenamiento.csv')
FROZEN = Path('configs/frozen.json')
PRIVATE = Path('configs/final_predictive_attack/research.json')
SCREEN = Path('configs/final_competitive_research/screen.json')
PORT = Path('experiments/final_competitive_research/portfolio')
PANEL = Path('experiments/predictive_breakthrough/panel')
CHAMP = Path('experiments/ultimate_final/c/lot_scores.csv')
ANCHORS = Path('experiments/last90/c/final/lot_scores.csv')
INTERVALS = Path('experiments/last90/interval_intersection_diagnostic.csv')
MASK = ('AVANCE_MONTO_MAX', 'INGRESO', 'SALCAP_TOT_RCC',
        'MESES_PENDIENTES_MAX', 'SOW_ENT', 'MTOUSO_TARJETA_RCC')
FEATURES = MASK + (
    'NRO_CUO_PAG_MIN', 'NRO_MESES_ACTIVO_ENT_ULT60M', 'MONTO_DESEMBOLSADO_ENT',
    'NRO_DESEMBOLSOS_ENT_ULT60M', 'NRO_CREDITOS_ACTUAL_ENT', 'SALDO_VIGENTE',
    'NROENT_USO_TARJ_RCC', 'NROENT_TOT_RCC', 'NROENT_DIR_CONSUMO_RCC_3M',
    'RATIOSALDO_RCC_3M', 'PEOR_ATRASO_RCC', 'SALDO_CMAC_ENTRE_SALDOTOT_3M',
)
MONTHS = ('2025-05', '2025-06', '2025-07', '2025-08')
FOLDS = [('rolling', m) for m in MONTHS[1:]] + [('embargo', m) for m in MONTHS[2:]]
LIMA = timezone(timedelta(hours=-5))
STOP = datetime(2026, 12, 4, 17, 10, tzinfo=LIMA)
SETTINGS = dict(n_estimators=24, max_depth=5, min_samples_leaf=160,
                max_features=.5, n_jobs=1, criterion='gini')
EPS = 1e-12
MISS = np.float32(-1e10)
SLACK = .0001
PRIMARY = 'rf_stable_equal'
SMOOTHING = {'equal': 40., 'pooled': 40., 'median': 40., 'minimax': 40.,
             'weak': 0., 'strong': 250.}


def before_fit():
    require(datetime.now(LIMA) < STOP, 'No new fits at or after 17:10 Lima')


def peak_mb():
    if os.name != 'nt':
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    class Counters(ctypes.Structure):
        _fields_ = [('cb', ctypes.c_uint32), ('PageFaultCount', ctypes.c_uint32)] + [
            (name, ctypes.c_size_t) for name in ('PeakWorkingSetSize', 'WorkingSetSize',
             'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
             'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    ok = ctypes.windll.psapi.GetProcessMemoryInfo(
        ctypes.c_void_p(-1), ctypes.byref(counters), counters.cb)
    require(ok, 'Could not query process memory')
    return counters.PeakWorkingSetSize / 2**20


def load():
    frame = pd.read_csv(HISTORY, usecols=[DATE, Y, *FEATURES], keep_default_na=False,
                        na_values=['', 'NA'], dtype={Y: 'int8', **dict.fromkeys(FEATURES, 'float32')})
    dates = pd.to_datetime(frame[DATE], format='%Y-%m-%d')
    domains = dates.dt.strftime('%Y-%m').to_numpy()
    require(tuple(sorted(set(domains))) == MONTHS and dates.dt.is_month_end.all(), 'Bad months')
    x = np.ascontiguousarray(frame[list(FEATURES)].to_numpy(), dtype=np.float32)
    require(not np.isinf(x).any() and not (x == MISS).any(), 'Invalid numeric or sentinel collision')
    x[np.isnan(x)] = MISS
    y = frame[Y].to_numpy()
    require(np.isin(y, [0, 1]).all(), 'Nonbinary historical target')
    return x, y, dates, domains


def source_splits(groups, y, source_set, seed):
    """Stratification only within history; row indices never become model inputs."""
    parts = [[] for _ in range(4)]
    for month in source_set:
        rng = np.random.default_rng(np.random.SeedSequence([seed, int(month[-2:])]))
        for label in (0, 1):
            ix = rng.permutation(np.flatnonzero((groups == month) & (y == label)))
            require(len(ix) >= 60, 'Insufficient historical class support')
            for bucket, sub in zip(parts, np.split(ix, [len(ix)*k//100 for k in (50, 65, 87)])):
                bucket.append(sub)
    out = tuple(np.concatenate(i) for i in parts)
    joined = np.concatenate(out)
    require(len(np.unique(joined)) == len(joined) == np.isin(groups, source_set).sum(),
            'Partition, discovery, calibration and control must be disjoint and exhaustive')
    return out


def counts_by_leaf(codes, cells, g, y, n_month):
    return np.bincount((2*g+y)*cells + codes, minlength=2*n_month*cells).reshape(n_month, 2, cells)


def node_counts(t, raw):
    cnt = raw.copy()
    for k in range(t.node_count - 1, -1, -1):
        a, b = t.children_left[k], t.children_right[k]
        if a >= 0:
            cnt[..., k] = cnt[..., a] + cnt[..., b]
    return cnt


def reduce_tree(t, discovery):
    left, right = t.children_left, t.children_right
    stops, lut = [], np.full(t.node_count, -1, dtype=np.int32)

    def descendants(k, region):
        if left[k] < 0:
            lut[k] = region
        else:
            descendants(left[k], region)
            descendants(right[k], region)

    def walk(k):
        a, b = left[k], right[k]
        if a < 0 or min(discovery[..., a].min(), discovery[..., b].min()) < 10:
            descendants(k, len(stops))
            stops.append(k)
        else:
            walk(a)
            walk(b)

    walk(0)
    return np.asarray(stops), lut


def stability(discovery, stops):
    values = discovery[..., stops] + .5
    p = values / values.sum(axis=-1, keepdims=True)
    separation = np.sqrt(.5 * np.square(np.sqrt(p[:, 1]) - np.sqrt(p[:, 0])).sum(axis=-1)).min()
    drift = max((.5 * abs(a-b).sum(axis=-1).max() for a, b in combinations(p, 2)), default=0.)
    return float(separation / (1 + 5*drift)), float(separation), float(drift)


def hierarchy(t, counts, stops, strength):
    """Smoothed source/class branch mass using a pooled same-label branch prior."""
    pooled = counts.sum(axis=0)
    mass = np.ones_like(counts, dtype=float)
    stopping = set(stops)
    todo = [0]
    while todo:
        k = todo.pop()
        if k in stopping:
            continue
        a, b = t.children_left[k], t.children_right[k]
        ref = (pooled[:, a] + .5)/(pooled[:, k] + 1.)
        # Exclude the source itself from the shrinkage prior if alternatives exist.
        if len(counts) > 1:
            ref = (pooled[:, a] - counts[..., a] + .5)/(pooled[:, k] - counts[..., k] + 1.)
        q = (counts[..., a] + .5 + strength*ref)/(counts[..., k] + 1. + strength)
        mass[..., a], mass[..., b] = mass[..., k]*q, mass[..., k]*(1-q)
        todo.extend((a, b))
    probs = mass[..., stops]
    np.testing.assert_allclose(probs.sum(axis=-1), 1., atol=1e-10)
    require(np.all(probs > 0), 'Hierarchy produced a zero cell')
    return probs


def fit_bank(x, y, domains, months, indices, family, seed):
    fitter, discovery, calibration, control = indices
    clf = (RandomForestClassifier(**SETTINGS, bootstrap=True, max_samples=.75, random_state=seed)
           if family == 'rf' else ExtraTreesClassifier(**SETTINGS, random_state=seed))
    before_fit()
    clf.fit(x[fitter], y[fitter])
    with_months = lambda ix: np.searchsorted(months, domains[ix])
    xd, gd, yd = x[discovery], with_months(discovery), y[discovery]
    xc, gc, yc = x[calibration], with_months(calibration), y[calibration]
    xx, gx, yx = x[control], with_months(control), y[control]
    trees = []
    for model in clf.estimators_:
        t = model.tree_
        raw = counts_by_leaf(model.apply(xd), t.node_count, gd, yd, len(months))
        dis = node_counts(t, raw)
        stops, lut = reduce_tree(t, dis)
        rank, sep, drift = stability(dis, stops)
        raw = counts_by_leaf(model.apply(xc), t.node_count, gc, yc, len(months))
        cal = node_counts(t, raw)
        holdout = counts_by_leaf(lut[model.apply(xx)], len(stops), gx, yx, len(months))
        refs = {a: np.concatenate([hierarchy(t, cal, stops, a),
                                   hierarchy(t, cal.sum(axis=0, keepdims=True), stops, a)])
                for a in set(SMOOTHING.values())}
        trees.append(dict(model=model, lut=lut, cells=len(stops), holdout=holdout,
                          refs=refs, rank=rank, separation=sep, drift=drift))
    stable = sorted(range(len(trees)), key=lambda k: (-trees[k]['rank'], k))[:len(trees)//2]
    require(max(trees[j]['cells'] for j in stable) > 1, 'No calibrated partition has signal')
    return trees, {'stable': stable, 'all': list(range(len(trees)))}


def composite(trees, indices, h, strength):
    """One categorical distribution on (tree identity, cell) per class/source."""
    weight = 1 / len(indices)
    counts = weight * np.concatenate([h[i] for i in indices], axis=-1)
    refs = weight * np.concatenate([trees[i]['refs'][strength] for i in indices], axis=-1)
    np.testing.assert_allclose(counts.sum(axis=-1), 1., atol=1e-10)
    np.testing.assert_allclose(refs.sum(axis=-1), 1., atol=1e-10)
    return counts, refs


def project(h, f):
    d = f[1] - f[0]
    loss = lambda p: float(-h @ np.log(f[0] + p*d))
    score = lambda p: float(h @ (d / (f[0] + p*d)))
    p = (.5 if np.max(abs(d)) < EPS else 0. if score(0) <= 0 else 1. if score(1) >= 0
         else brentq(score, 0, 1, xtol=1e-11))
    return float(p), loss(p), loss


def profile(rate, loss, objective):
    excess = lambda p: objective(p) - loss - SLACK
    low = 0. if excess(0) <= 0 else brentq(excess, 0, rate)
    high = 1. if excess(1) <= 0 else brentq(excess, rate, 1)
    return low, high


def robust(h, refs, solutions):
    """Minimize the worst source regret, not the worst absolute entropy."""
    opt = np.array([q[1] for q in solutions])
    objective = lambda p: float(np.max(-np.log((1-p)*refs[:, 0] + p*refs[:, 1]) @ h - opt))
    lo, hi = np.min([q[0] for q in solutions]), np.max([q[0] for q in solutions])
    if hi-lo < EPS:
        rate = float(lo)
    else:
        fit = minimize_scalar(objective, bounds=(lo, hi), method='bounded', options={'xatol': 1e-10})
        require(fit.success, 'Minimax failure')
        rate = min((lo, float(fit.x), hi), key=objective)
    return rate, objective(rate), objective


def rates(pack, h, details=False):
    trees, selection = pack
    result = {}
    for select, ix in selection.items():
        for estimator, smoothing in SMOOTHING.items():
            if select == 'all' and estimator not in ('equal', 'pooled'):
                continue
            mix, refs = composite(trees, ix, h, smoothing)
            sources, pooled = refs[:-1], refs[-1]
            source_equal = sources.mean(axis=0)
            sol = [project(mix, f) for f in sources]
            per_source = [q[0] for q in sol]
            one = project(mix, pooled if estimator == 'pooled' else source_equal)
            if estimator == 'median':
                p = float(np.median(per_source))
                one = (p, one[2](p), one[2])
            elif estimator == 'minimax':
                one = robust(mix, sources, sol)
            rate, loss, objective = one
            row = dict(rate=rate, range_pp=100*np.ptp(per_source), loss=loss,
                       per_source=per_source)
            if details and estimator != 'median':
                row['profile_lo'], row['profile_hi'] = profile(rate, loss, objective)
            result[f'{select}_{estimator}'] = row
    return result


def occupancy(pack, x):
    trees, selection = pack
    h, acc = [], np.zeros(len(x))
    for idx, t in enumerate(trees):
        code = t['lut'][t['model'].apply(x)]
        h.append(np.bincount(code, minlength=t['cells']) / len(x))
        if idx in selection['stable']:
            f = t['refs'][40.][:-1].mean(axis=0)
            acc += (.2*f[1] / (.8*f[0] + .2*f[1]))[code]
    return h, acc / len(selection['stable'])


def controls(pack, months):
    trees, stable = pack
    ix = stable['stable']
    for target, month in enumerate(months):
        empirical = [t['holdout'][target] / t['holdout'][target].sum(axis=-1, keepdims=True)
                     for t in trees]
        for pi in (.12, .20, .28):
            h = [(1-pi)*a[0] + pi*a[1] for a in empirical]
            m, f = composite(trees, ix, h, 40.)
            for source, ref in zip([*months, 'count_pool', 'equal_pool', 'leave_source_out'],
                                   [*f, f[:-1].mean(axis=0),
                                    np.delete(f[:-1], target, axis=0).mean(axis=0) if len(months) > 1 else None]):
                if ref is not None:
                    bias = project(m, ref)[0]-pi
                    yield dict(source=source, holdout_month=month, actual=pi,
                               bias_pp=100*bias, abs_pp=100*abs(bias))


def analytic_checks():
    f = np.array([[.25, .65, .10], [.50, .25, .25]])
    pi = .37
    h = (1-pi)*f[0] + pi*f[1]
    q = project(h, f)
    np.testing.assert_allclose(q[0], pi)
    lo, hi = profile(*q)
    assert lo < pi < hi
    assert project(f[0], f)[0] < 1e-8 and project(f[1], f)[0] > 1 - 1e-8
    same = np.stack([f[0], f[0]])
    assert profile(*project(h, same)) == (0, 1)
    mixed = np.array([f, f[::-1]])
    ans = robust(h, mixed, [project(h, p) for p in mixed])
    np.testing.assert_allclose(ans[0], .5, atol=1e-7)
    # Class-conditional drift can produce identical observable occupancy at another rate.
    other = .74
    shifted_pos = .5*f[0] + .5*f[1]
    np.testing.assert_allclose((1-other)*f[0] + other*shifted_pos, h)


def lot_records(y, predictions, frozen, private, fast=False):
    k = frozen['competition']['lots']
    panels = [('historical14', range(private['seed_start'], private['seed_start']+private['partitions']))]
    if not fast:
        panels.append(('frozen', frozen['partition_seeds']))
    for panel, seeds in panels:
        for seed, lots, order in partitions(len(y), k, seeds):
            sizes, truth = np.bincount(lots, minlength=k), aggregate(y, lots, k)
            for arm, (p, rate) in predictions.items():
                guess = round_counts(aggregate(p, lots, k), sizes)
                err = abs(guess - truth)
                yield dict(panel=panel, seed=seed, arm=arm, mae20=err.mean(),
                           mae14=err[order[:14]].mean(), actual_n=int(truth.sum()),
                           pred_n=int(guess.sum()), rate=rate, actual_rate=float(y.mean()))


def stress(x, y, seed):
    masked = x.copy()
    masked[:, :len(MASK)] = MISS
    yield 'mask6_exact', masked, y
    rng = np.random.default_rng(seed)
    mcar = x.copy()
    mcar[rng.random(x.shape, dtype=np.float32) < .1] = MISS
    yield 'mcar10_selected', mcar, y
    for pi in (.12, .28):
        n = round(pi*len(y))
        ix = np.concatenate([rng.choice(np.flatnonzero(y == 0), len(y)-n),
                             rng.choice(np.flatnonzero(y == 1), n)])
        rng.shuffle(ix)
        yield f'label_rebag_{pi:.2f}', x[ix], y[ix]


def archive(out):
    x = pd.read_csv(PANEL/'paired_14.csv')
    x = x[x.method.isin(['ebm_cap', 'seg_cap', 'rev_tempered', 'v7', 'v6'])].copy()
    x = x[['protocol', 'month', 'scenario', 'method', 'mae14']].rename(columns={'method': 'arm'})
    x['panel'] = 'historical14'
    x['archive'] = 'predictive_breakthrough'
    c = pd.read_csv(CHAMP)
    ctl = c[(c.method == 'ebm_cap') & ((c.panel == 'frozen') | (c['mode'] == 'oracle_macro'))].copy()
    ctl['arm'] = np.where(ctl['mode'] == 'oracle_macro', 'ebm_oracle_macro', 'ebm_cap')
    a = pd.read_csv(ANCHORS)
    a = a[a.arm.isin(['median_uniform', 'posterior_bilateral', 'class_conditional_bilateral'])]
    extra = ['protocol', 'month', 'arm', 'panel']
    tables = [x]
    for df, tag in [(ctl, 'ultimate_final'), (a, 'last90_financial_anchors')]:
        sub = df.groupby(extra, as_index=False)['mae14'].mean()
        sub['scenario'], sub['archive'] = 'observed', tag
        tables.append(sub)
    combined = pd.concat(tables, ignore_index=True)
    require(not combined.duplicated(['protocol', 'month', 'scenario', 'arm', 'panel']).any(),
            'Archive entries are not unique')
    combined.to_csv(out/'archived_comparators.csv', index=False)
    return combined, c[(c.method == 'ebm_cap') & (c['mode'] == 'operational')]


def fold(families, x, y, key, references, frozen, private, screen, score_rows, likelihood):
    protocol, target = key['protocol'], key['month']
    ref = references['diagnostic']
    quality, anchor = ref['quality'], ref['anchor']
    cap = lambda rate: anchor + quality*np.clip(screen['weight']*(rate-anchor), -screen['cap'], screen['cap'])
    actual = lambda p, r, weight: (reconcile(p, r, weight), float(r))
    # Diagnostics are calculated after estimating from target x alone.
    scenarios = [('observed', x, y)]
    if protocol == 'rolling':
        scenarios.extend(stress(x, y, frozen['seed']))
    for scenario, tx, ty in scenarios:
        observed = scenario == 'observed'
        stress_ref = references.get(scenario)
        predictions = {}
        for family, pack in families.items():
            h, composition = occupancy(pack, tx)
            estimates = rates(pack, h, details=observed)
            predictions[f'{family}_anchor'] = actual(composition, anchor, quality)
            if observed:
                predictions[f'{family}_champion_macro'] = actual(composition, references['champion_rate'], quality)
                predictions[f'{family}_oracle_macro'] = actual(composition, float(ty.mean()), quality)
            if stress_ref is not None:
                predictions[f'{family}_mask_anchor'] = actual(composition, stress_ref['rate'], 0.)
            for estimator, info in estimates.items():
                arm = f'{family}_{estimator}'
                raw_rate = info['rate']
                predictions[arm] = actual(composition, raw_rate, quality)
                # The observed cap uses verified archived policy. Stress cap freezes observed quality;
                # it is deliberately named differently to avoid implying matched stress quality.
                capped = cap(raw_rate)
                suffix = 'cap' if observed else 'fixed_obs_cap'
                predictions[f'{arm}_{suffix}'] = actual(composition, capped, quality)
                if estimator == 'stable_minimax':
                    use = len(info['per_source']) > 1 and info['range_pp'] <= 3.
                    predictions[f'{arm}_gated_{suffix}'] = actual(composition, capped if use else anchor, quality)
                if observed or arm == PRIMARY or estimator == 'stable_minimax':
                    likelihood.append(key | dict(scenario=scenario, arm=arm, actual_rate=float(ty.mean()),
                                                 capped_rate=capped, anchor=anchor, quality=quality,
                                                 hit_cap=bool(abs(screen['weight']*(raw_rate-anchor)) >= screen['cap']),
                                                 **info))
        for r in lot_records(ty, predictions, frozen, private, fast=not observed):
            score_rows.append(key | dict(scenario=scenario, **r))


def run(out):
    before_fit()
    out.mkdir(parents=True, exist_ok=False)
    tick = perf_counter()
    analytic_checks()
    frozen, private, screen = [json.loads(p.read_text()) for p in (FROZEN, PRIVATE, SCREEN)]
    arches, champion = archive(out)
    panel_rates = pd.read_csv(PANEL/'folds.csv')
    interval = pd.read_csv(INTERVALS).set_index(['protocol', 'month'])
    x, y, dates, domains = load()
    plans = {(p, m): (tr.to_numpy(), te.to_numpy()) for p in ('rolling', 'embargo')
             for m, tr, te in splits(dates, p)}
    require(list(plans) == FOLDS, 'Frozen fold mismatch')
    rows, likelihood, control_rows, trees, splits_log, temporal = [], [], [], [], [], []
    fitted = {}
    input_paths = [Path(__file__), HISTORY, FROZEN, PRIVATE, SCREEN, CHAMP, ANCHORS, INTERVALS,
                   PANEL/'folds.csv', PANEL/'paired_14.csv', Path('src/tadq/evaluation.py')]
    for p, m in FOLDS:
        loop = perf_counter()
        tr, te = plans[p, m]
        target = np.flatnonzero(te)
        months = tuple(sorted(set(domains[tr])))
        key = dict(protocol=p, month=m)
        if months not in fitted:
            indices = source_splits(domains, y, months, frozen['seed'])
            fitted[months] = {}
            for family in ('rf', 'extra'):
                model = fit_bank(x, y, domains, months, indices, family, frozen['seed'])
                fitted[months][family] = model
                for g, region in zip(('partition_fit', 'discovery', 'calibration', 'control'), indices):
                    for source in months:
                        z = region[domains[region] == source]
                        splits_log.append(dict(train_months=';'.join(months), family=family, role=g,
                                               month=source, n=len(z), positives=int(y[z].sum())))
                control_rows.extend(dict(train_months=';'.join(months), family=family, **r)
                                    for r in controls(model, months))
                for j, t in enumerate(model[0]):
                    tree_info = {z: t[z] for z in ('cells', 'rank', 'separation', 'drift')}
                    trees.append(dict(train_months=';'.join(months), family=family, tree=j,
                                      selected=j in model[1]['stable'], **tree_info))
            require(peak_mb() < 650, 'Exceeded memory allowance')
        path = PORT/f'{p}-{m}.json'
        input_paths.append(path)
        diagnostics = json.loads(path.read_text())['diagnostic']
        seen = panel_rates[(panel_rates.protocol == p) & (panel_rates.month == m) &
                           (panel_rates.method == 'ebm_cap')].set_index('scenario')
        champion_rate = float(seen.loc['observed', 'rate'])
        np.testing.assert_allclose(y[target].mean(), seen.loc['observed', 'actual_rate'], atol=1e-12)
        references = dict(diagnostic=diagnostics, champion_rate=champion_rate)
        if 'mask6_exact' in seen.index:
            references['mask6_exact'] = seen.loc['mask6_exact'].to_dict()
        fold(fitted[months], x[target], y[target], key, references, frozen, private, screen, rows, likelihood)
        bounds = interval.loc[p, m]
        for r in likelihood:
            if (r['protocol'], r['month'], r['scenario']) != (p, m, 'observed'):
                continue
            r.update({f'contains_{name}': bool(bounds[f'{name}_lo'] <= r['rate'] <= bounds[f'{name}_hi'])
                      for name in ('ac', 'abc')})
            r['rff_projection_median'] = float(np.median(diagnostics.get('rates', [diagnostics['anchor']])))
        for inner in months:
            inner_key = (p, inner)
            if inner_key not in plans:
                continue
            itr, ite = plans[inner_key]
            require(not np.any(itr & ~tr) and not np.any(ite & ~tr), 'Invalid temporal source control')
            im = tuple(sorted(set(domains[itr])))
            for family, pack in fitted[im].items():
                h, _ = occupancy(pack, x[ite])
                for arm, v in rates(pack, h).items():
                    temporal.append(key | dict(inner_month=inner, family=family, arm=arm, rate=v['rate'],
                                               actual_rate=float(y[ite].mean()), train_months=';'.join(im)))
        print(f'{p} {m}: {perf_counter()-loop:.1f}s, peak {peak_mb():.1f} MiB', flush=True)

    scores = pd.DataFrame(rows)
    observed_baseline = scores[(scores.scenario == 'observed') & (scores.arm == PRIMARY)]
    joint = observed_baseline.merge(champion, on=['protocol', 'month', 'panel', 'seed'], validate='one_to_one')
    require(len(joint) == len(observed_baseline), 'Champion seeds did not match')
    np.testing.assert_array_equal(joint.actual_n, joint.actual_total)
    index = ['protocol', 'month', 'scenario', 'panel', 'arm']
    metrics = scores.groupby(index, as_index=False)[['mae14', 'mae20', 'rate', 'actual_rate']].mean()
    ch = arches[arches.arm == 'ebm_cap'].drop(columns=['archive', 'arm']).rename(columns={'mae14': 'champion_mae14'})
    metrics = metrics.merge(ch, on=index[:-1], how='left', validate='many_to_one')
    metrics['delta_mae14_champion'] = metrics.mae14-metrics.champion_mae14
    metrics['bias_pp'] = 100*(metrics.rate-metrics.actual_rate)
    metrics['abs_pp'] = abs(metrics.bias_pp)
    tables = dict(lot_scores=scores, fold_metrics=metrics, likelihood=pd.DataFrame(likelihood),
                  controls=pd.DataFrame(control_rows), tree_selection=pd.DataFrame(trees),
                  split_audit=pd.DataFrame(splits_log), temporal_controls=pd.DataFrame(temporal))
    obs = pd.concat([metrics, arches], ignore_index=True).query("scenario == 'observed' and panel == 'historical14'")
    tables['summary'] = pd.concat([
        d.groupby('arm', as_index=False)[['mae14', 'mae20', 'abs_pp']].mean().assign(regime=name)
        for name, d in [('rolling', obs[obs.protocol == 'rolling']), ('embargo', obs[obs.protocol == 'embargo']),
                        ('normal', obs[(obs.protocol == 'rolling') & (obs.month != '2025-07')]),
                        ('july', obs[(obs.protocol == 'rolling') & (obs.month == '2025-07')])]
    ])
    for name, tab in tables.items():
        tab.to_csv(out/f'{name}.csv', index=False)
    mem = peak_mb()
    manifest = dict(folds=FOLDS, features=FEATURES, settings=SETTINGS, independent_roles=(50, 15, 22, 13),
                    smoothing=SMOOTHING, threads=1, primary=PRIMARY, peak_mib=mem, fit_cutoff=STOP.isoformat(),
                    seconds=perf_counter()-tick, end_lima=datetime.now(LIMA).isoformat(),
                    sha256={f.as_posix(): sha(f) for f in [*input_paths, *out.glob('*.csv')]})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    require(peak_mb() < 650, 'Exceeded memory allowance')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', default='run', help='new run name under experiments/qlearn/c')
    args = parser.parse_args()
    require(Path(args.run).name == args.run and args.run not in ('', '.', '..'), 'Invalid new run name')
    with threadpool_limits(limits=1):
        run(OUT/args.run)
