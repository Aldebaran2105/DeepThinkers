"""Source-only financial anchor selection and partial-identification controls."""

import argparse
import ctypes
from datetime import datetime, timedelta, timezone
from itertools import product
import json
import os
from pathlib import Path
import sys
from time import perf_counter

for env in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
            'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[env] = '1'
sys.path.insert(0, str(Path('src').resolve()))

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from tadq.data import DATE, Y, require, sha
from tadq.evaluation import aggregate, partitions, round_counts, splits

OUT = Path('experiments/last90/c')
HISTORY = Path('datos/entrenamiento.csv')
FROZEN = Path('configs/frozen.json')
PRIVATE = Path('configs/final_predictive_attack/research.json')
CHAMP = Path('experiments/ultimate_final/c/lot_scores.csv')
CHAMP_FOLD = Path('experiments/final_competitive_research/portfolio/fold_metrics.csv')
CHAMP_HISTORY = Path('reports/autonomous_final_loop/champion_history.csv')
AUDITS = [Path('reports/last_breakthrough') / f for f in
          ('financial_information_audit.md', 'pipeline_audit.md')]
LIMA = timezone(timedelta(hours=-5))
STOP = datetime(2026, 12, 4, 17, tzinfo=LIMA)
MONTHS = ('2025-05', '2025-06', '2025-07', '2025-08')
EXPECTED = {(p, m) for p, start in [('rolling', 1), ('embargo', 2)] for m in MONTHS[start:]}
FAMILIES = ('posterior', 'class_conditional')
MODES = ('positive', 'negative', 'bilateral')
PADS = (0., .02, .05)
PAD = .02
Z = 3.
MIN_CELL = 250
MIN_MASS = .02
MAX_SPREAD = .04
MIN_LIFT = {'posterior': .065, 'class_conditional': .06}
EPS = 1e-10

# In each fixed partition cell code = 2*first + second; 4 = either missing.
CARD = 'MTOUSO_TARJETA_RCC'
CARD_N = 'NROENT_USO_TARJ_RCC'
CURRENT = 'NRO_CREDITOS_ACTUAL_ENT'
CONSUMER = 'NROENT_DIR_CONSUMO_RCC_3M'
TENURE = 'NRO_MESES_ACTIVO_ENT_ULT60M'
RCC = 'SALCAP_TOT_RCC'
ENT = 'SALDO_VIGENTE'
MONTH_LEFT = 'MESES_PENDIENTES_MAX'
INSTALL = 'NRO_CUO_PAG_MIN'
REGIONS = {
    'card_breadth': ((CARD, '>', 0), (CARD_N, '>=', 2)),
    'card_current_ent': ((CARD, '>', 0), (CURRENT, '>', 0)),
    'consumer_breadth_card': ((CONSUMER, '>=', 2), (CARD, '>', 0)),
    'consumer_breadth_tenure': ((CONSUMER, '>=', 2), (TENURE, '>=', 24)),
    'ent_tenure_current': ((TENURE, '>=', 24), (CURRENT, '>', 0)),
    'stock_coverage': ((RCC, '>', 0), (ENT, '>', 0)),
    'payment_lifecycle': ((MONTH_LEFT, '<=', 6), (INSTALL, '<=', 3)),
}
COLS = sorted({axis[0] for rule in REGIONS.values() for axis in rule})
K = 5


def before_fit():
    require(datetime.now(LIMA) < STOP, 'No new anchor fits from 17:00 Lima')


def encode(frame, rule):
    (a, op_a, x), (b, op_b, y) = rule
    cmp = {'>': np.greater, '>=': np.greater_equal, '<=': np.less_equal}
    av, bv = frame[a].to_numpy(), frame[b].to_numpy()
    code = 2 * cmp[op_a](av, x).astype('int8') + cmp[op_b](bv, y)
    return np.where(np.isfinite(av) & np.isfinite(bv), code, 4).astype('int8')


def split_source(domains, train, seed):
    """Within-month deterministic, unstratified sampling; original order is not a feature."""
    rng = np.random.default_rng(seed)
    out = {}
    for month in sorted(set(domains[train])):
        idx = rng.permutation(np.flatnonzero(train & (domains == month)))
        out[month] = np.split(idx, [len(idx)//2, 3*len(idx)//4])
    return out


def joint(c, y):
    return np.stack([np.bincount(c[y == v], minlength=K) for v in (0, 1)])


def div(n, d):
    return np.divide(n, d, out=np.zeros(np.broadcast_shapes(np.shape(n), np.shape(d))), where=d > 0)


def moments(j, family):
    """Returns shape (months, moments, cells): positives in cell or cell in class."""
    if family == 'posterior':
        return j[:, 1:2, :], j.sum(axis=1, keepdims=True)
    return j, j.sum(axis=2, keepdims=True)


def wilson(n, d):
    p, inv = div(n, d), div(1., d)
    norm = 1. + Z**2 * inv
    center = (p + .5 * Z**2 * inv) / norm
    half = Z * np.sqrt(p * (1 - p) * inv + .25 * Z**2 * inv**2) / norm
    return np.where(d > 0, center-half, 0), np.where(d > 0, center+half, 1)


def envelope(j, family, pad):
    lo, hi = wilson(*moments(j, family))
    return np.maximum(0, lo.min(axis=0)-pad), np.minimum(1, hi.max(axis=0)+pad)


def cell_info(j, family):
    q = div(*moments(j, family))
    masses = div(j.sum(axis=1), j.sum(axis=(1, 2))[:, None])
    prior = j[:, 1].sum(axis=1) / j.sum(axis=(1, 2))
    effect = (q[:, 0] - prior[:, None]) if family == 'posterior' else (q[:, 1] - q[:, 0])
    support = (masses.min(axis=0) >= MIN_MASS) & (j.sum(axis=1).min(axis=0) >= MIN_CELL)
    stable = support & (np.ptp(q, axis=0).max(axis=0) <= MAX_SPREAD)
    stable[-1] = False  # do not infer a financial region from unknown status
    pos = stable & (effect.min(axis=0) >= MIN_LIFT[family])
    neg = stable & (effect.max(axis=0) <= -MIN_LIFT[family])
    if family == 'posterior':
        utility = (masses.min(axis=0) * (pos * q[:, 0].min(axis=0)
                                         + neg * (1 - q[:, 0].max(axis=0)))).sum()
    else:
        utility = np.abs(effect).min(axis=0)[pos | neg].sum()
    return pos, neg, float(utility), masses.min(axis=0), np.ptp(q, axis=0).max(axis=0), effect


def fit(codes, y, groups, context, discovery):
    before_fit()
    raw = {r: np.stack([[joint(code[idx], y[idx]) for idx in parts] for parts in groups.values()])
           for r, code in codes.items()}
    models = {}
    for family in FAMILIES:
        candidates = {r: cell_info(j[:, 0], family) for r, j in raw.items()}
        best = max(candidates, key=lambda r: candidates[r][2])
        for r, (p, n, utility, mass, spread, effect) in candidates.items():
            discovery.extend(context | dict(family=family, partition=r, cell=i, chosen=r == best,
                                            utility=utility, min_mass=mass[i], spread=spread[i],
                                            lift_min=effect[:, i].min(), lift_max=effect[:, i].max(),
                                            positive=bool(p[i]), negative=bool(n[i])) for i in range(K))
        pos, neg, *_ = candidates[best]
        cal = raw[best][:, 1]
        # The independent calibration sample must support each selected region.
        significant_support = cal.sum(axis=1).min(axis=0) >= MIN_CELL // 2
        _, hi = envelope(cal, family, PAD)
        pos, neg = pos & significant_support, neg & significant_support
        if family == 'class_conditional':
            pos &= hi[1] - hi[0] > EPS
            neg &= hi[0] - hi[1] > EPS
        models[family] = dict(region=best, pos=pos, neg=neg, cal=cal,
                              internal=raw[best][:, 2], env={pad: envelope(cal, family, pad) for pad in PADS})
    return models


def affine_bounds(rows):
    """Intersect constraints alpha + beta*p >= 0 with [0,1]."""
    low, high = 0., 1.
    for a, b in rows:
        if abs(b) <= EPS:
            if a < -EPS:
                return None
        elif b > 0:
            low = max(low, -a/b)
        else:
            high = min(high, -a/b)
    if low > high + EPS:
        return None
    return float(np.clip(min(low, high), 0, 1)), float(np.clip(max(low, high), 0, 1))


def bounds(family, mode, m, lo, hi, pos, neg):
    picked = {'positive': pos, 'negative': neg, 'bilateral': pos | neg}[mode]
    m, lo, hi = m[picked], lo[:, picked], hi[:, picked]
    rem = max(0., 1 - m.sum())
    if not len(m):
        return (0., 1.)
    if family == 'posterior':
        lower, upper = float(m @ lo[0]), float(rem + m @ hi[0])
        return (0. if mode == 'negative' else lower, 1. if mode == 'positive' else upper)
    rows = list(zip(hi[0]-m, hi[1]-hi[0]))
    if mode != 'bilateral':
        # Do not reinterpret an ambiguous slope as evidence in the other direction.
        sign = 1 if mode == 'positive' else -1
        return affine_bounds([(a, b) for a, b in rows if sign*b > EPS])

    # Eliminate q_j = P(Y=1,R=j) exactly. Interval lower endpoints are max of
    # two affine expressions; upper endpoints are min. Unselected mass is free.
    L = [((0., l1), (mj-u0, u0)) for mj, l1, u0 in zip(m, lo[1], hi[0])]
    U = [((0., u1), (mj-l0, l0)) for mj, u1, l0 in zip(m, hi[1], lo[0])]
    rows = [(au-al, bu-bl) for ls, us in zip(L, U) for al, bl in ls for au, bu in us]
    rows += [(-sum(a for a, _ in arm), 1-sum(b for _, b in arm)) for arm in product(*L)]
    rows += [(rem + sum(a for a, _ in arm), sum(b for _, b in arm)-1) for arm in product(*U)]
    return affine_bounds(rows)


def interval_fields(interval, truth):
    if interval is None:
        return dict(lower=None, upper=None, width=None, covers=False, informative=False)
    lo, hi = interval
    return dict(lower=lo, upper=hi, width=hi-lo, covers=lo-EPS <= truth <= hi+EPS,
                informative=lo > .001 or hi < .999)


def control(family, mode, model, j):
    """Actual outcome-conditioned moments evaluated only in a disjoint source control."""
    lo, hi = model['env'][PAD]
    chosen = {'positive': model['pos'], 'negative': model['neg'],
              'bilateral': model['pos'] | model['neg']}[mode]
    num, denom = moments(j[None], family)
    q = div(num, denom)[0]
    m = j.sum(axis=0) / j.sum()
    actual = j[1].sum() / j.sum()
    if mode == 'bilateral':
        miss = np.maximum(lo-q, q-hi)
    elif family == 'class_conditional' or mode == 'negative':
        miss = q-hi
    else:
        miss = lo-q
    excess = max(0., float(miss[:, chosen].max())) if chosen.any() else 0.
    min_target = int(j.sum(axis=0)[chosen].min()) if chosen.any() else 0
    interval = bounds(family, mode, m, lo, hi, model['pos'], model['neg'])
    info = interval_fields(interval, actual)
    passed = chosen.any() and min_target >= MIN_CELL//2 and excess <= EPS and info['covers']
    return dict(partition=model['region'], actual=actual, active=int(chosen.sum()), min_cell=min_target,
                max_violation=excess, passed=bool(passed), **info)


def synthetic_rows(family, world, m, truth, lo, hi, pos, neg):
    for mode in MODES:
        interval = bounds(family, mode, m, lo, hi, pos, neg)
        yield dict(family=family, mode=mode, world=world, truth=truth,
                   marginal=','.join(f'{p:.9f}' for p in m), **interval_fields(interval, truth))


def analytic():
    p0, p1 = np.array([[.10, .65, .25], [.60, .15, .25]])
    pos, neg = np.array([True, False, False]), np.array([False, True, False])
    prior, truth = .20, .35
    a = np.stack([p0, p1])
    m = (1-truth)*p0 + truth*p1
    source_m = (1-prior)*p0 + prior*p1
    q = (prior*p1 / source_m)[None]
    qm = (q @ m).item()
    out = []
    out.extend(synthetic_rows('class_conditional', 'exact_label_shift', m, truth, a, a, pos, neg))
    out.extend(synthetic_rows('class_conditional', 'same_marginal_hidden_shift', m, .55, a, a, pos, neg))
    out.extend(synthetic_rows('class_conditional', 'observable_moment_break', np.array([.8, .1, .1]),
                              .35, a, a, pos, neg))
    out.extend(synthetic_rows('class_conditional', 'inconsistent_joint_mass',
                              np.array([.30, .40, .30]), .40, a, a, pos, neg))
    # All independent mixture intervals overlap, but they cannot allocate both classes
    # to distinct cells at once: exact elimination must find the joint contradiction.
    lo = np.array([[.25, 0., 0., .05], [.05, 0., .15, .25]])
    hi = np.array([[.35, .15, .55, .65], [.45, .50, .25, .30]])
    bad_m = np.array([.35, .21, .31, .13])
    independent = affine_bounds(list(zip(hi[0]-bad_m, hi[1]-hi[0])) +
                                list(zip(bad_m-lo[0], lo[0]-lo[1])))
    assert independent[0] < independent[1]
    out.extend(synthetic_rows('class_conditional', 'joint_only_break', bad_m, .20,
                              lo, hi, hi[1] > hi[0], hi[1] < hi[0]))
    out.extend(synthetic_rows('class_conditional', 'no_stable_anchor', m, truth, a, a, pos & False, neg & False))
    out.extend(synthetic_rows('posterior', 'exact_covariate_shift', m, qm, q, q, pos, neg))
    out.extend(synthetic_rows('posterior', 'same_marginal_hidden_shift', m,
                              (m @ np.minimum(q[0]+.40, 1.)), q, q, pos, neg))
    # Check known algebraic endpoints, paired worlds and falsification before history.
    vals = {(r['family'], r['world'], r['mode']): r for r in out}
    b = lambda f, w: vals[f, w, 'bilateral']
    assert abs(b('class_conditional', 'exact_label_shift')['lower']-truth) < EPS
    assert abs(b('class_conditional', 'exact_label_shift')['upper']-truth) < EPS
    assert not b('class_conditional', 'same_marginal_hidden_shift')['covers']
    assert b('class_conditional', 'observable_moment_break')['lower'] is None
    assert b('class_conditional', 'inconsistent_joint_mass')['lower'] is None
    assert b('class_conditional', 'joint_only_break')['lower'] is None
    assert b('class_conditional', 'no_stable_anchor')['width'] == 1.
    qb = b('posterior', 'exact_covariate_shift')
    assert qb['covers'] and abs(qb['width']-m[-1]) < EPS
    assert not b('posterior', 'same_marginal_hidden_shift')['covers']
    return out


def fixture_synthetic(family, model, m, reference):
    """Counterfactual joint distributions from calibration only; no outer labels."""
    lo, hi = model['env'][PAD]
    j = model['cal'].sum(axis=0)[None]
    q = div(*moments(j, family))
    if family == 'posterior':
        cond = q[0, 0]
        truth, hidden = m @ cond, m @ np.minimum(cond+.12, 1.)
    else:
        truth = min(.9, reference + .10)
        m = (1-truth)*q[0, 0] + truth*q[0, 1]
        cond = div(truth*q[0, 1], m)
        hidden = m @ np.minimum(cond+.12, 1.)
    yield from synthetic_rows(family, 'transport_by_construction', m, truth, lo, hi,
                              model['pos'], model['neg'])
    yield from synthetic_rows(family, 'same_marginal_hidden_shift', m, hidden, lo, hi,
                              model['pos'], model['neg'])


def paired(y, bank, reference, frozen, private, key):
    k = frozen['competition']['lots']
    panels = [('frozen', frozen['partition_seeds']),
              ('historical14', range(private['seed_start'], private['seed_start']+private['partitions']))]
    rows = []
    for panel, seeds in panels:
        for seed, lot, order in partitions(len(y), k, seeds):
            truth = aggregate(y, lot, k)
            n = np.bincount(lot, minlength=k)
            cmp = reference.loc[(key['protocol'], key['month'], panel, seed)]
            require(int(cmp.actual_total) == round(truth.sum()), 'Archive pairing mismatch')
            errs = {label: abs(round_counts(n*rate, n)-truth) for label, rate in bank.items()}
            for arm, e in errs.items():
                loss = e.mean(), e[order[:14]].mean(), e[order[14:]].mean()
                rows.append(key | dict(panel=panel, seed=seed, arm=arm, mae20=loss[0], mae14=loss[1],
                                       mae6=loss[2], delta20_champion=loss[0]-cmp.mae20,
                                       delta14_champion=loss[1]-cmp.mae14,
                                       delta20_median=(e-errs['median_uniform']).mean(),
                                       delta14_median=(e-errs['median_uniform'])[order[:14]].mean(),
                                       predicted_total=round(len(y)*bank[arm]), actual_total=int(truth.sum()),
                                       champion_total=int(cmp.predicted_total)))
    return rows


def peak_mib():
    if sys.platform != 'win32':
        import resource
        scale = 1024 if sys.platform != 'darwin' else 1024**2
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / scale
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ('PeakWorkingSetSize', 'WorkingSetSize',
                                                'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage',
                                                'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage',
                                                'PagefileUsage', 'PeakPagefileUsage')]

    c = Counters()
    c.cb = ctypes.sizeof(c)
    process = ctypes.windll.kernel32.GetCurrentProcess
    process.restype = wintypes.HANDLE
    req = ctypes.windll.psapi.GetProcessMemoryInfo
    req.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    require(req(process(), ctypes.byref(c), c.cb), 'Failed to measure memory')
    return c.PeakWorkingSetSize / 1024**2


def run(out):
    before_fit()
    start = perf_counter()
    synthetic = analytic()
    frozen, private = (json.loads(p.read_text()) for p in (FROZEN, PRIVATE))
    frame = pd.read_csv(HISTORY, usecols=[DATE, Y, *COLS], dtype={k: 'float32' for k in COLS},
                        keep_default_na=False, na_values=['', 'NA'])
    dates = pd.to_datetime(frame[DATE], format='%Y-%m-%d', errors='raise')
    domains = dates.dt.strftime('%Y-%m').to_numpy()
    require(tuple(sorted(set(domains))) == MONTHS and dates.dt.is_month_end.all(), 'Unexpected history')
    require(frame[Y].isin([0, 1]).all(), 'Invalid TARGET')
    y = frame[Y].to_numpy('int8')
    codes = {r: encode(frame, rule) for r, rule in REGIONS.items()}
    del frame
    grid = {(p, m): (tr.to_numpy(), te.to_numpy()) for p in ('rolling', 'embargo')
            for m, tr, te in splits(dates, p)}
    require(set(grid) == EXPECTED, 'Frozen grid changed')
    ref = (pd.read_csv(CHAMP).query("method == 'ebm_cap' and mode == 'operational'")
           .set_index(['protocol', 'month', 'panel', 'seed'], verify_integrity=True))
    ref_fold = pd.read_csv(CHAMP_FOLD).query("method == 'ebm_cap'")
    require(set(zip(ref_fold.protocol, ref_fold.month)) == EXPECTED, 'Unexpected archived folds')
    champion = pd.read_csv(CHAMP_HISTORY).iloc[-1]
    require(champion.champion == 'ebm_cap' and abs(champion['rolling'] -
            ref_fold.query("protocol=='rolling'").mae.mean()) < EPS and abs(champion['embargo'] -
            ref_fold.query("protocol=='embargo'").mae.mean()) < EPS, 'Champion archive discrepancy')

    folds, results, controls, outer_checks, discovered, moments_out, pair_rows = [], [], [], [], [], [], []
    for (protocol, month), (tr, te) in grid.items():
        key = dict(protocol=protocol, month=month)
        hist = sorted(set(domains[tr]))
        groups = split_source(domains, tr, frozen['seed'])
        reference = float(np.median([y[tr & (domains == source)].mean() for source in hist]))
        model = fit(codes, y, groups, key | dict(stage='outer', source_holdout=''), discovered)
        inner_key = protocol, hist[-1]
        temporal = {}
        if inner_key in grid:
            it, iv = grid[inner_key]
            require(not ((it | iv) & ~tr).any() and not (it & iv).any(), 'Outer-source isolation failed')
            inner = fit(codes, y, split_source(domains, it, frozen['seed']),
                        key | dict(stage='source_temporal', source_holdout=hist[-1]), discovered)
            for family, model_in in inner.items():
                j = joint(codes[model_in['region']][iv], y[iv])
                for mode in MODES:
                    row = control(family, mode, model_in, j)
                    temporal[family, mode] = row['passed']
                    controls.append(key | dict(stage='source_temporal', source_holdout=hist[-1],
                                               source_train=','.join(sorted(set(domains[it]))),
                                               family=family, mode=mode) | row)

        bank = {'median_uniform': reference}
        pending = []
        for family, spec in model.items():
            code = codes[spec['region']][te]  # target marginal only
            m = np.bincount(code, minlength=K) / len(code)
            synthetic.extend(key | row for row in fixture_synthetic(family, spec, m, reference))
            for pad, (lo, hi) in spec['env'].items():
                moments_out.extend(key | dict(family=family, pad=pad, partition=spec['region'], cell=i,
                                               moment=moment, lower=lo[j, i], upper=hi[j, i],
                                               target_mass=m[i], positive=bool(spec['pos'][i]),
                                               negative=bool(spec['neg'][i]))
                                   for i in range(K) for j, moment in enumerate(
                                       ('P(Y=1|cell)',) if family == 'posterior' else
                                       ('P(cell|Y=0)', 'P(cell|Y=1)')))
            for mode in MODES:
                checks = []
                for h, j in zip(hist, spec['internal']):
                    row = control(family, mode, spec, j)
                    checks.append(row['passed'])
                    controls.append(key | dict(stage='source_internal', source_holdout=h,
                                               source_train=','.join(hist), family=family, mode=mode) | row)
                tail = temporal.get((family, mode))
                for pad, (lo, hi) in spec['env'].items():
                    interval = bounds(family, mode, m, lo, hi, spec['pos'], spec['neg'])
                    gate = ('empty' if interval is None else 'uninformative'
                            if not interval_fields(interval, reference)['informative'] else 'no_temporal_control'
                            if tail is None else 'failed_temporal_control' if not tail else 'failed_internal_control'
                            if not all(checks) else 'passed')
                    projected = reference if interval is None else float(np.clip(reference, *interval))
                    guarded = projected if gate == 'passed' else reference
                    pending.append((key | dict(family=family, mode=mode, partition=spec['region'], pad=pad,
                                               status=gate, internal_pass=all(checks), temporal_pass=tail,
                                               reference=reference, projected=projected, guarded=guarded), interval))
                    if pad == PAD:
                        bank[f'{family}_{mode}'] = guarded
                        bank[f'{family}_{mode}_diagnostic'] = projected

        # Labels of this outer target first enter diagnostics after fixing the bank.
        truth = y[te]
        rate = truth.mean()
        champ_rate = ref_fold.loc[(ref_fold.protocol == protocol) & (ref_fold.month == month), 'rate'].item()
        for row, interval in pending:
            results.append(row | interval_fields(interval, rate) |
                           dict(actual=rate, champion=champ_rate,
                                contains_champion=interval_fields(interval, champ_rate)['covers']))
        for family, spec in model.items():
            j = joint(codes[spec['region']][te], truth)
            outer_checks.extend(key | dict(family=family, mode=mode) | control(family, mode, spec, j)
                                for mode in MODES)
        pair_rows.extend(paired(truth, bank, ref, frozen, private, key))
        folds.append(key | dict(sources=','.join(hist), n_source=int(tr.sum()), n_target=int(te.sum()),
                                actual=rate, median=reference,
                                temporal_fit=(','.join(sorted(set(domains[grid[inner_key][0]])))
                                              if inner_key in grid else ''),
                                temporal_holdout=hist[-1] if inner_key in grid else ''))
        print(f'{protocol} {month}: {len(hist)} source month(s)', flush=True)

    pair = pd.DataFrame(pair_rows)
    summary = (pair.groupby(['protocol', 'month', 'arm', 'panel'])[
        ['mae20', 'mae14', 'mae6', 'delta20_champion', 'delta14_champion',
         'delta20_median', 'delta14_median']].mean().reset_index())
    tables = {'folds': folds, 'bounds': results, 'source_controls': controls, 'outer_diagnostics': outer_checks,
              'stability': discovered, 'moments': moments_out, 'synthetic': synthetic,
              'lot_scores': pair, 'paired_summary': summary}
    out.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        pd.DataFrame(table).to_csv(out/f'{name}.csv', index=False, mode='x')
    paths = [Path(__file__), HISTORY, FROZEN, PRIVATE, CHAMP, CHAMP_FOLD, CHAMP_HISTORY, *AUDITS,
             OUT/'PROTOCOL.md', Path('src/tadq/evaluation.py'), *(out/f'{name}.csv' for name in tables)]
    peak = peak_mib()
    require(peak <= 450, f'Memory budget exceeded: {peak:.1f} MiB')
    with (out/'manifest.json').open('x', encoding='utf-8') as f:
        json.dump(dict(threads=1, peak_mib=peak, seconds=perf_counter()-start,
                       cutoff=STOP.isoformat(), completed_lima=datetime.now(LIMA).isoformat(),
                       columns=[DATE, Y, *COLS], partitions=REGIONS,
                       sha256={p.as_posix(): sha(p) for p in paths}), f, indent=2)
    print(f'Complete; peak {peak:.1f} MiB', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    with threadpool_limits(limits=1):
        run(parser.parse_args().out)
