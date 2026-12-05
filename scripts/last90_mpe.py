"""Historical-only histogram SuMPE (Zhu et al. 2023, §3–4); aggregate results only."""
import os
import sys

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
             'BLIS_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[name] = '1'
sys.dont_write_bytecode = True

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit, rel_entr
from threadpoolctl import threadpool_info, threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from tadq.data import DATE, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits


OUT = ROOT / 'experiments/last90/a'
TRAIN = ROOT / 'datos/entrenamiento.csv'
ARCHIVE = ROOT / 'experiments/autonomous_final_loop/integer/integer.csv'
RATES = ROOT / 'experiments/final_predictive_attack/panel/folds.csv'
CONFIGS = [ROOT / 'configs' / p for p in ('frozen.json', 'final_predictive_attack/research.json',
                                          'final_competitive_research/screen.json')]
VIEWS = {'rcc': ('MTOUSO_TARJETA_RCC', 'SALCAP_TOT_RCC'),
         'ent': ('SALDO_VIGENTE', 'NRO_DESEMBOLSOS_ENT_ULT60M')}
FIELDS = tuple(c for view in VIEWS.values() for c in view)
HISTORY = ('2025-05', '2025-06', '2025-07', '2025-08')
FOLDS = {('rolling', m) for m in HISTORY[1:]} | {('embargo', m) for m in HISTORY[2:]}
CELLS = 16
MIN_REF = 50
MIN_POST = 100
SLACK = .05
ALPHA = .05
REPS = 64
SYNTH_REPS = 128
LIMA = timezone(-timedelta(hours=5))
STOP = datetime(2026, 12, 4, 17, tzinfo=LIMA)
MEM_LIMIT = 450


def peak_mib():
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
        info.cb = ct.sizeof(info)
        require(query(process(), ct.byref(info), info.cb), 'Cannot read working set')
        return info.peak_ws / 2**20
    import resource

    unit = 1 if sys.platform == 'darwin' else 1024
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit / 2**20


def check_budget(fitting=False):
    if fitting and datetime.now(LIMA) >= STOP:
        raise SystemExit('No new fits at or after 17:00 Lima')
    require(peak_mib() <= MEM_LIMIT, 'Process peak working set exceeds 450 MiB')


def history():
    # Chunking caps CSV parser transients. No ID, other feature, test or lot file is read.
    types = {DATE: 'string', Y: 'int8', **dict.fromkeys(FIELDS, 'float64')}
    chunks = []
    for part in pd.read_csv(TRAIN, usecols=[DATE, Y, *FIELDS], dtype=types,
                            chunksize=16384, keep_default_na=False, na_values=['', 'NA']):
        part[DATE] = pd.to_datetime(part[DATE], format='%Y-%m-%d', errors='raise')
        require(part[DATE].notna().all() and part[DATE].dt.is_month_end.all()
                and part[DATE].dt.strftime('%Y-%m').isin(HISTORY).all(), 'Non-historical date')
        require(part[Y].isin([0, 1]).all(), 'Nonbinary label')
        require(not np.isinf(part[list(FIELDS)].to_numpy()).any(), 'Infinite feature')
        check_budget()
        chunks.append(part)
    result = pd.concat(chunks, ignore_index=True)
    require(tuple(sorted(result[DATE].dt.strftime('%Y-%m').unique())) == HISTORY, 'Missing historical month')
    return result


def independent_parts(months, tr, seed):
    """Same historical month always has the same disjoint role allocation."""
    groups = [[], [], []]
    for i, m in enumerate(HISTORY):
        rows = np.flatnonzero(tr & (months == m))
        rows = np.random.default_rng(seed + i).permutation(rows)
        for g, indices in zip(groups, np.split(rows, [len(rows) // 5, 3 * len(rows) // 5])):
            g.append(indices)
    out = tuple(np.concatenate(g) for g in groups)
    require(np.array_equal(np.sort(np.concatenate(out)), np.flatnonzero(tr)), 'Broken split')
    return out


def make_cells(frame, names, fit, rows):
    codes, cuts = [], []
    for name in names:
        x = frame[name].to_numpy()
        seed = x[fit]
        positive = seed[np.isfinite(seed) & (seed > 0)]
        cut = float(np.median(positive)) if len(positive) else 0.
        a = x[rows]
        code = np.where(np.isnan(a), 0, np.where(a <= 0, 1, np.where(a <= cut, 2, 3)))
        cuts.append(cut)
        codes.append(code)
    return 4 * codes[0] + codes[1], cuts


def histogram(ix, lab=None, cells=CELLS):
    if lab is None:
        return np.bincount(ix, minlength=cells)
    return np.bincount(ix + cells * lab, minlength=2 * cells).reshape(2, cells)


def bernoulli_kl_limit(successes, n, tail, upper):
    """Chernoff/KL inversion for mean of independent Bernoullis, not necessarily iid."""
    total = np.maximum(n, 1)
    prop = successes / total
    lo, hi = (prop.copy(), np.ones_like(prop)) if upper else (np.zeros_like(prop), prop.copy())
    bound = np.log(1 / tail) / total
    for _ in range(42):
        mid = (lo + hi) / 2
        kl = rel_entr(prop, mid) + rel_entr(1 - prop, 1 - mid)
        keep = kl <= bound
        go_up = keep if upper else ~keep
        lo, hi = np.where(go_up, mid, lo), np.where(go_up, hi, mid)
    return np.where(n > 0, hi if upper else lo, 1. if upper else 0.)


def max_mixture(mass, ref, active=None):
    """On finite regions, kappa(F||H) is the smallest F(A)/H(A), capped by mass sum.

    `mass` may be unnormalised accepted mass: multiplying kappa by c cancels its
    normalisation. With confidence-expanded masses, clipping to 1 is appropriate.
    """
    include = (ref > 0) if active is None else ((ref > 0) & active)
    ratios = np.divide(mass, ref, out=np.full_like(ref, np.inf, dtype=float), where=include)
    j = int(np.argmin(ratios))
    max_total = min(1., float(mass.sum()))
    if ratios[j] > max_total:
        return max_total, -1
    return float(ratios[j]), j


def side_estimates(counts, refs, acceptance, rng, reps=REPS, min_ref=MIN_REF):
    """Ref and acceptance order is [negative, positive]; kappa denotes component mass."""
    n = counts.sum()
    f = counts / n
    h = refs / refs.sum(axis=1, keepdims=True)
    active = refs >= min_ref
    kappa, binding = zip(*(max_mixture(f, h[j], active[j]) for j in (0, 1)))
    out = {'plain': (np.array(kappa), binding)}
    for name, a in acceptance.items():
        # Deterministic expected retained cell counts and true rejection sampling.
        q, b = zip(*(max_mixture(f * a[j], h[j], active[j]) for j in (0, 1)))
        retained = rng.binomial(counts, a, size=(reps, *refs.shape)) / n
        draws = np.stack([[max_mixture(z[j], h[j], active[j])[0] for j in (0, 1)] for z in retained])
        out[name] = (np.array(q), b, a @ f, np.quantile(draws, (.05, .5, .95), axis=0))
    return out


def expanded_bound(target, refs, acceptance=None, min_ref=MIN_REF):
    """Simultaneous correction over 2 views × 16 cells × (F, H-, H+).

    The same F,H confidence event works with any elementwise multiplier in [0,1].
    It cannot fix violations of the population transport or posterior assumptions.
    """
    tail = ALPHA / (len(VIEWS) * CELLS * 3)
    hi_f = bernoulli_kl_limit(target, target.sum(), tail, upper=True)
    lo_h = bernoulli_kl_limit(refs, refs.sum(axis=1, keepdims=True), tail, upper=False)
    a = np.ones_like(refs) if acceptance is None else acceptance
    mass, binding = zip(*(max_mixture(hi_f*a[j], lo_h[j], refs[j] >= min_ref) for j in (0, 1)))
    return np.array(mass), binding


def ceilings(cal_by_month):
    pool = cal_by_month.sum(axis=0)
    totals = pool.sum(axis=0)
    # Each occupied supported cell is an a priori region, NOT a chosen stable anchor.
    tight = np.divide(pool, totals, where=totals >= MIN_POST,
                      out=np.ones(pool.shape, dtype=float))
    n = cal_by_month.sum(axis=1, keepdims=True)
    tail = ALPHA / (len(VIEWS) * CELLS * 2 * len(cal_by_month))
    upper = bernoulli_kl_limit(cal_by_month, n, tail, upper=True)
    upper = np.where(n >= MIN_POST, upper, 1.)
    slack = np.minimum(1., upper.max(axis=0) + SLACK)
    return {'tight_proxy': tight, 'slack_proxy': slack}


def interval(k):
    return 1 - float(k[0]), float(k[1])


def fitted_view(frame, names, design, calibrate, references, te, months, source_months, rng):
    check_budget(fitting=True)
    # No access to evaluation outcomes in this function.
    rows = np.concatenate([calibrate, references, te])
    code, cuts = make_cells(frame, names, design, rows)
    zcal, zref, zte = np.split(code, [len(calibrate), len(calibrate) + len(references)])
    ycal, yref = frame[Y].iloc[calibrate].to_numpy(), frame[Y].iloc[references].to_numpy()
    cal_months = months[calibrate]
    cal = np.stack([histogram(zcal[cal_months == m], ycal[cal_months == m]) for m in source_months])
    refs = histogram(zref, yref)
    target = histogram(zte)
    alpha = ceilings(cal)
    est = side_estimates(target, refs, alpha, rng)
    for m, a in {'plain': None, **alpha}.items():
        est[f'{m}_expanded95'] = expanded_bound(target, refs, a)
        lo, hi = interval(est[m][0])
        lo_x, hi_x = interval(est[f'{m}_expanded95'][0])
        require(lo_x <= lo+1e-12 and hi_x >= hi-1e-12, 'Sampling expansion narrowed interval')
    # The fixed micro allocation is NOT used by MPE. Equal-view mean log density ratio.
    density = (refs + 1) / (refs.sum(axis=1, keepdims=True) + CELLS)
    log_ratio = np.log(density[1] / density[0])[zte]
    return zte, target, refs, alpha, est, log_ratio, cuts


def diagnostics(key, view, payload, y):
    z, counts, refs, acceptance, est, _, _ = payload
    real = histogram(z, y)
    truth = float(y.mean())
    tpost = np.divide(real, counts, out=np.zeros_like(real, dtype=float), where=counts > 0)
    cells = counts >= MIN_POST
    r = []
    for method, values in est.items():
        k, binding = values[:2]
        lo, hi = interval(k)
        item = key | dict(view=view, method=method, lower=lo, upper=hi,
                          kappa_negative=k[0], kappa_positive=k[1], empty=lo > hi,
                          truth_in_interval=lo-1e-12 <= truth <= hi+1e-12, truth=truth,
                          width=hi-lo, binding_neg=binding[0], binding_pos=binding[1],
                          supported_cells_neg=int((refs[0] >= MIN_REF).sum()),
                          supported_cells_pos=int((refs[1] >= MIN_REF).sum()))
        for j, side in enumerate(('neg', 'pos')):
            b = binding[j]
            if b >= 0:
                item[f'binding_ref_n_{side}'] = refs[j, b]
                item[f'binding_target_n_{side}'] = counts[b]
        if method in acceptance:
            a = acceptance[method]
            for j, side in enumerate(('neg', 'pos')):
                gap = tpost[j] - a[j]
                b = binding[j]
                item |= {f'violation_mass_{side}': counts[cells & (gap > 0)].sum() / counts.sum(),
                         f'max_posterior_violation_{side}': float(max(0, gap[cells].max(initial=0))),
                         f'binding_posterior_gap_{side}': gap[b] if b >= 0 and cells[b] else np.nan,
                         f'acceptance_mass_{side}': values[2][j]}
                for q, value in zip(('p05', 'p50', 'p95'), values[3][:, j]):
                    item[f'mc_kappa_{q}_{side}'] = value
        r.append(item)
    # Post-label distance to transported class references, not used for rates.
    tv = .5 * np.abs(real / real.sum(axis=1, keepdims=True) - refs / refs.sum(axis=1, keepdims=True)).sum(axis=1)
    return r, key | dict(view=view, class_tv_neg=tv[0], class_tv_pos=tv[1],
                         target_supported_mass=float(counts[cells].sum()/counts.sum()))


def estimate_points(views, anchor, weight, cap):
    joint = {m: np.min([v[4][m][0] for v in views.values()], axis=0) for m in next(iter(views.values()))[4]}
    def mid(m):
        lo, hi = interval(joint[m])
        # For empty intervals, no midpoint of a feasible set exists. Keep this rule explicit.
        return (lo + hi) / 2 if lo <= hi else anchor

    lo, hi = interval(joint['tight_proxy'])
    raw = {'plain_mid_heuristic': mid('plain'), 'tight_pos_point': hi, 'tight_neg_point': lo,
           # Fixed arithmetic reconciliation of two candidate points, even if they disagree.
           'tight_two_side_point': (lo + hi) / 2}
    for view, obj in views.items():
        lo, hi = interval(obj[4]['tight_proxy'][0])
        raw[f'tight_{view}_point'] = (lo + hi) / 2
    s_lo, s_hi = interval(joint['slack_proxy'])
    # Decision rule contingent on an uncertified envelope; no identified point asserted.
    raw['slack_project_heuristic'] = float(np.clip(anchor, s_lo, s_hi)) if s_lo <= s_hi else anchor
    points = {'v7_rate_compact_micro': (anchor, anchor, False)}
    for name, p in raw.items():
        change = weight * (p - anchor)
        points[name + '_raw'] = (p, p, False)
        points[name + '_capped'] = (p, anchor + float(np.clip(change, -cap, cap)), abs(change) >= cap)
    return joint, points


def paired_scores(key, pdict, y, k, sets, archive):
    out = []
    for sample, seeds in sets.items():
        for seed, lots, order in partitions(len(y), k, seeds):
            c = archive.loc[sample, seed]
            actual = aggregate(y, lots, k)
            sizes = np.bincount(lots, minlength=k)
            scores = {'champion_archive': (c.mae, c.mae14)}
            for name, p in pdict.items():
                ae = np.abs(round_counts(aggregate(p, lots, k), sizes) - actual)
                scores[name] = float(ae.mean()), float(ae[order[:14]].mean())
            base = scores['v7_rate_compact_micro']
            for name, (mae20, mae14) in scores.items():
                out.append(key | dict(sample=sample, seed=seed, method=name,
                                      mae20=mae20, mae14=mae14, delta20_champ=mae20-c.mae,
                                      delta14_champ=mae14-c.mae14, delta20_same_micro=mae20-base[0],
                                      delta14_same_micro=mae14-base[1]))
    return out


def synthetics(seed):
    """Exact worlds and sampled populations through the same MPE/acceptance engine."""
    check_budget(fitting=True)
    r = .28
    pure = np.array([[.7, .3, 0], [0, .3, .7]])
    overlap = np.array([[.60, .35, .05], [.10, .30, .60]])
    f0 = np.array([1-r, r]) @ overlap
    # Same mixture, exact same stale observed H references + prior information, two truths.
    # The negative target distribution absorbs the rate shift while H+ is unchanged.
    r2 = .12
    drift_n = np.stack([(f0-r2*overlap[1])/(1-r2), overlap[1]])
    shifted = np.array([[.40, .35, .25], [.80, .15, .05]])
    scenarios = [('pure_support', r, pure, pure, 'none'),
                 ('overlap_tight', r, overlap, overlap, 'tight'),
                 ('overlap_slack', r, overlap, overlap, 'slack'),
                 ('overlap_invalid', r, overlap, overlap, 'invalid'),
                 ('same_observables_rate_12', r2, drift_n, overlap, 'stale'),
                 ('class_shift', r, shifted, overlap, 'tight')]
    out = []
    rng = np.random.default_rng(seed)
    for scenario, truth, actual, refs, mode in scenarios:
        w = np.array([1-truth, truth])
        f = w @ actual
        np.testing.assert_allclose(f.sum(), 1.)
        post = w[:, None] * actual / f
        a = {'none': np.ones_like(actual), 'tight': post, 'slack': np.minimum(1., post+.05),
             'invalid': np.maximum(0., post-.08), 'stale': np.array([1-r, r])[:, None]*overlap/f0}[mode]
        for method, accept in [('plain', np.ones_like(a)), ('sumpe', a)]:
            k = [max_mixture(accept[j]*f, refs[j])[0] for j in (0, 1)]
            lo, hi = interval(k)
            if scenario in ('pure_support', 'overlap_tight') and method == 'sumpe':
                np.testing.assert_allclose([lo, hi], [truth, truth], atol=1e-12)
            if scenario in ('overlap_tight', 'overlap_slack') and method == 'plain':
                assert lo < truth < hi
            if scenario == 'overlap_slack' and method == 'sumpe':
                assert interval([max_mixture(f, row)[0] for row in refs])[0] < lo < truth < hi < max_mixture(f, refs[1])[0]
            if scenario == 'overlap_invalid' and method == 'sumpe':
                assert hi < truth < lo
            if scenario == 'same_observables_rate_12':
                np.testing.assert_allclose(f, f0, atol=1e-12)
                if method == 'sumpe':
                    np.testing.assert_allclose([lo, hi], [r, r], atol=1e-12)
            estimates, sampled, expanded = [], [], []
            # Same sample sizes in every world: only assumptions change.
            np_rand = np.random.default_rng(seed)
            for _ in range(SYNTH_REPS):
                x = np_rand.multinomial(6000, f)
                h = np.stack([np_rand.multinomial(3000, p) for p in refs])
                result = side_estimates(x, h, {'check': accept}, rng, reps=1, min_ref=1)['check']
                estimates.append(interval(result[0]))
                sampled.append(interval(result[3][1]))
                expanded.append(interval(expanded_bound(x, h, accept, min_ref=1)[0]))
            e, s, ex = np.asarray(estimates), np.asarray(sampled), np.asarray(expanded)
            out.append(dict(scenario=scenario, method=method, truth=truth,
                            posterior_upper_valid=bool(np.all(accept >= post-1e-12)),
                            transported_refs_exact=bool(np.array_equal(actual, refs)),
                            exact_lower=lo, exact_upper=hi,
                            exact_truth_in_set=lo-1e-12 <= truth <= hi+1e-12, exact_empty=lo > hi+1e-12,
                            sample_lower_mean=e[:, 0].mean(), sample_upper_mean=e[:, 1].mean(),
                            sample_empirical_containment=np.mean((e[:, 0] <= truth)&(truth <= e[:, 1])),
                            sample_expanded_containment=np.mean((ex[:, 0] <= truth)&(truth <= ex[:, 1])),
                            sample_midpoint_point_mae=np.abs(e.mean(axis=1)-truth).mean(),
                            sample_lower_mc_mae=np.abs(e[:, 0]-s[:, 0]).mean(),
                            sample_upper_mc_mae=np.abs(e[:, 1]-s[:, 1]).mean()))
    return out


def run(out):
    check_budget(fitting=True)
    require(out.resolve().is_relative_to(OUT.resolve()), 'Output must stay inside experiments/last90/a')
    out.mkdir(parents=True, exist_ok=True)
    require(not (out / 'manifest.json').exists(), 'Use a fresh subdirectory for another run')
    started = datetime.now(LIMA)
    timer = perf_counter()
    fr, lots_config, cap = [json.loads(p.read_text()) for p in CONFIGS]
    seed = fr['seed']
    k = fr['competition']['lots']
    sets = {'fold': fr['partition_seeds'], 'paired': list(range(lots_config['seed_start'],
           lots_config['seed_start'] + lots_config['partitions']))}
    a = pd.read_csv(ARCHIVE, usecols=['protocol', 'month', 'scenario', 'method', 'sample',
                                    'seed', 'mae', 'mae14']).query("scenario == 'observed' and method == 'restos'")
    a = a.set_index(['protocol', 'month', 'sample', 'seed'], verify_integrity=True).sort_index()
    b = pd.read_csv(RATES, usecols=['protocol', 'month', 'scenario', 'method', 'rate', 'actual', 'mae14'])
    b = b.query("scenario == 'observed' and method in ('ebm_cap', 'v7')")
    b = b.set_index(['protocol', 'month', 'method'], verify_integrity=True)
    frame = history()
    months = frame[DATE].dt.strftime('%Y-%m').to_numpy()
    plan = [(p, m, i.to_numpy(), np.flatnonzero(j)) for p in ('rolling', 'embargo')
            for m, i, j in splits(frame[DATE], p)]
    require(len(plan) == 5 and {(p, m) for p, m, _, _ in plan} == FOLDS, 'Frozen folds mismatch')
    bounds, ratings, paired, transport, meta = [], [], [], [], []
    for i, (p, m, tr, te) in enumerate(plan):
        start = perf_counter()
        key = dict(protocol=p, month=m)
        design, calibrate, references = independent_parts(months, tr, seed)
        src = sorted(set(months[tr]))
        rng = np.random.default_rng(seed + 100 + i)
        fit = {n: fitted_view(frame, names, design, calibrate, references, te, months, src, rng)
               for n, names in VIEWS.items()}
        anchor = float(b.loc[(p, m, 'v7'), 'rate'])
        joint, points = estimate_points(fit, anchor, cap['weight'], cap['cap'])
        alloc = expit(np.mean([v[5] for v in fit.values()], axis=0))
        pdict = {name: reconcile(alloc, vals[1], 1) for name, vals in points.items()}
        # Only now unseal target labels for evaluation.
        y = frame[Y].iloc[te].to_numpy()
        truth = float(y.mean())
        champion = b.loc[p, m, 'ebm_cap']
        ref = a.loc[p, m]
        require(set(ref.index) == {(s, j) for s, seeds in sets.items() for j in seeds}, 'Archive seed mismatch')
        require(abs(champion.actual-truth) < 1e-12, 'Archive truth mismatch')
        require(abs(ref.xs('paired').mae14.mean()-champion.mae14) < 1e-12, 'Champion MAE14 archive mismatch')
        for n, payload in fit.items():
            rb, rt = diagnostics(key, n, payload, y)
            bounds.extend(rb)
            transport.append(rt)
        for name, kappa in joint.items():
            lo, hi = interval(kappa)
            bounds.append(key | dict(view='intersect', method=name, lower=lo, upper=hi,
                                     kappa_negative=kappa[0], kappa_positive=kappa[1],
                                     truth=truth, empty=lo > hi, width=hi-lo,
                                     truth_in_interval=lo-1e-12 <= truth <= hi+1e-12))
        for n, (raw, final, at_cap) in points.items():
            ratings.append(key | dict(method=n, raw_point=raw, final_point=final, anchor=anchor,
                                      anchor_change_pp=100*(final-anchor), cap_saturated=at_cap,
                                      truth=truth, signed_pp=100*(final-truth)))
        ratings.append(key | dict(method='champion_archive', raw_point=np.nan, final_point=champion.rate,
                                  anchor=anchor, truth=truth, signed_pp=100*(champion.rate-truth)))
        paired.extend(paired_scores(key, pdict, y, k, sets, ref))
        meta.append(key | dict(n_target=len(te), source_months=src, n_design=len(design),
                              n_calibrate=len(calibrate), n_reference=len(references),
                              cuts={view: fit[view][-1] for view in VIEWS}, seconds=perf_counter()-start))
        check_budget()
        print(p, m, f'{meta[-1]["seconds"]:.2f}s', flush=True)
    synth = synthetics(seed + 999)
    pairs = pd.DataFrame(paired)
    measures = ['mae20', 'mae14', 'delta20_champ', 'delta14_champ', 'delta20_same_micro', 'delta14_same_micro']
    fold = pairs.groupby(['protocol', 'month', 'sample', 'method'], as_index=False)[measures].mean()
    panel = fold.query("sample == 'paired'")
    blocks = {'rolling': "protocol == 'rolling'", 'embargo': "protocol == 'embargo'",
              'normal': "protocol == 'rolling' and month != '2025-07'",
              'july': "protocol == 'rolling' and month == '2025-07'"}
    summary = pd.concat([panel.query(q).groupby('method', as_index=False)[measures].mean().assign(block=n)
                         for n, q in blocks.items()], ignore_index=True)
    tables = {'bounds': bounds, 'points': ratings, 'transport': transport, 'paired_integer': pairs,
              'fold_metrics': fold, 'summary': summary, 'synthetic': synth}
    for name, rows in tables.items():
        pd.DataFrame(rows).to_csv(out / f'{name}.csv', index=False)
    paths = [Path(__file__).resolve(), ARCHIVE, RATES, *CONFIGS, ROOT/'src/tadq/evaluation.py']
    manifest = dict(started_lima=started.isoformat(), completed_lima=datetime.now(LIMA).isoformat(),
                    hard_stop_new_fits=STOP.isoformat(), seconds=perf_counter()-timer, peak_mib=peak_mib(),
                    blas_threads=threadpool_info(), numpy=np.__version__, pandas=pd.__version__,
                    python=sys.version, view_fields=VIEWS, history=HISTORY, seed=seed, folds=meta,
                    partitions=sets, cap=dict(weight=cap['weight'], absolute=cap['cap'], quality_multiplier=1),
                    min_ref=MIN_REF, min_calibrate=MIN_POST, historical_slack=SLACK,
                    sampling_alpha=ALPHA, thinning_draws=REPS, synthetic_draws=SYNTH_REPS,
                    historical_usecols=(DATE, Y, *FIELDS),
                    selected_history_sha256=sha256(pd.util.hash_pandas_object(
                        frame[[DATE, Y, *FIELDS]], index=True).to_numpy(dtype='<u8').tobytes()).hexdigest(),
                    sha256={p.relative_to(ROOT).as_posix(): sha(p) for p in paths})
    check_budget()
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    with threadpool_limits(limits=1):
        run(parser.parse_args().out)
