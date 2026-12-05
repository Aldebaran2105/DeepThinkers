"""Historical-only source-by-source DEDPUL-style mixture-proportion audit."""
import os

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
             'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS'):
    os.environ[name] = '1'

import argparse
import ctypes
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import brentq
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from threadpoolctl import threadpool_limits

sys.path.insert(0, str(Path('src').resolve()))
from tadq.data import DATE, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits


OUT = Path('experiments/last90/b')
TRAIN = Path('datos/entrenamiento.csv')
FROZEN = Path('configs/frozen.json')
PRIVATE = Path('configs/final_predictive_attack/research.json')
ARCHIVE = Path('experiments/final_predictive_attack/panel/folds.csv')
INTEGER = Path('experiments/autonomous_final_loop/integer/integer.csv')
HISTORY = ('2025-05', '2025-06', '2025-07', '2025-08')
PLAN = {('rolling', m) for m in HISTORY[1:]} | {('embargo', m) for m in HISTORY[2:]}
COLS = ('INGRESO', 'SALCAP_TOT_RCC', 'MTOUSO_TARJETA_RCC', 'RATIOSALDO_RCC_3M',
        'MESES_PENDIENTES_MAX', 'NRO_CUO_PAG_MIN', 'NRO_MESES_ACTIVO_ENT_ULT60M',
        'SALDO_VIGENTE', 'PLAZO_PROM_MESES_ENT', 'PEOR_ATRASO_RCC',
        'NROENT_TOT_RCC', 'MONTO_DESEMBOLSADO_ENT')
LIMA = timezone(timedelta(hours=-5))
STOP = datetime(2026, 12, 4, 17, tzinfo=LIMA)
SEED, NCV, REF_N, U_N = 2026, 3, 6000, 12000
NTC = dict(max_iter=65, max_leaf_nodes=12, min_samples_leaf=70,
           l2_regularization=3., early_stopping=False, random_state=SEED)
SLOPE_STEP = .001
DELTAS = (0., .005, .01, .02)
GRID_SIZE, BW_MULT = 192, .90
CAP, WEIGHT, CAP_SLACK = .003, .25, .01
def working_mib():
    if os.name != 'nt':
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**20 if sys.platform == 'darwin' else 1024)
    from ctypes import wintypes
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('page_faults', wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ('peak_wset','wset','peak_paged','paged',
                                          'peak_nonpaged','nonpaged','pagefile','peak_pagefile')]
    counters = Counters(cb=ctypes.sizeof(Counters))
    process = ctypes.windll.kernel32.GetCurrentProcess
    process.restype = wintypes.HANDLE
    read = ctypes.windll.psapi.GetProcessMemoryInfo
    read.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
    require(read(process(), ctypes.byref(counters), counters.cb), 'Cannot read peak working set')
    return counters.peak_wset / 2**20


def guard():
    require(datetime.now(LIMA) < STOP, 'No new fits at or after 17:00 Lima')
    require(working_mib() < 500, 'Exceeded 500 MiB working-set budget')


def sample(n, max_n, rng):
    return rng.permutation(n)[:max_n]


def cv_scores(ref, u, u_fit, u_fold, seed):
    """Ref vs U membership, not Y. Every density and evaluation score is OOF."""
    rng = np.random.default_rng(seed)
    ref = ref[sample(len(ref), REF_N, rng)]
    ref_fold = np.empty(len(ref), dtype=int)
    ref_fold[rng.permutation(len(ref))] = np.arange(len(ref)) % NCV
    ref_score, u_score = np.full(len(ref), np.nan), np.full(len(u), np.nan)
    for k in range(NCV):
        r_train = ref_fold != k
        u_train = u_fit[u_fold[u_fit] != k]
        r_n, u_n = r_train.sum(), len(u_train)
        require(min(r_n, u_n) > 100, 'Insufficient domain sample')
        groups = np.repeat([1, 0], [r_n, u_n])
        weights = np.repeat([.5 * (r_n + u_n) / r_n, .5 * (r_n + u_n) / u_n], [r_n, u_n])
        r_test, u_test = ref_fold == k, u_fold == k
        require(not (u_fold[u_train] == k).any() and not (r_train & r_test).any(), 'CV overlap')
        guard()
        clf = HistGradientBoostingClassifier(**NTC)
        clf.fit(np.vstack((ref[r_train], u[u_train])), groups, sample_weight=weights)
        ref_score[r_test] = clf.decision_function(ref[r_test])
        u_score[u_test] = clf.decision_function(u[u_test])
    require(np.isfinite(ref_score).all() and np.isfinite(u_score).all(), 'Missing OOF scores')
    return ref_score, u_score


def target_cv(u, seed):
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(u))
    fold = np.empty(len(u), dtype=int)
    fold[order] = np.arange(len(u)) % NCV
    return order[:U_N], fold


def densities(ref_score, u_score, bandwidth_scale=1.):
    """Fast common-bandwidth Gaussian KDE via regular logit histogram + convolution."""
    pooled = np.r_[ref_score, u_score]
    iqr = np.diff(np.quantile(pooled, [.25, .75]))[0]
    robust_sd = min(pooled.std(), iqr / 1.349) if iqr > 0 else pooled.std()
    bandwidth = bandwidth_scale * max(.04, BW_MULT * robust_sd * min(len(ref_score), len(u_score))**(-.2))
    edges = np.linspace(pooled.min() - 5 * bandwidth, pooled.max() + 5 * bandwidth, GRID_SIZE + 1)
    def mass(z):
        counts = np.histogram(z, edges)[0].astype(float)
        smooth = gaussian_filter1d(counts, bandwidth / (edges[1] - edges[0]), mode='constant', truncate=4.)
        return smooth / smooth.sum()
    return (edges[1:] + edges[:-1]) / 2, mass(ref_score), mass(u_score), bandwidth


def deficit(a, r, q):
    """D(a): prior minus clipped posterior mean, with common normalized masses."""
    return np.maximum(a * r - q, 0.).sum(axis=-1)


def endpoint(r, q, slack):
    if slack == 0:
        return float(min(1., np.min(q[r > 0] / r[r > 0])))
    if deficit(1., r, q) <= slack:
        return 1.
    return float(brentq(lambda a: deficit(a, r, q) - slack, 0., 1.))


def slope_endpoint(r, q):
    """Ivanov's MAX_SLOPE on the mass-weighted D curve, not an exact bound."""
    grid = np.linspace(0, 1, round(1 / SLOPE_STEP) + 1)
    d = deficit(grid[:, None], r, q)
    curvature = np.diff(d, n=2)
    valid = d[1:-1] < .05
    score = np.where(valid, curvature, -np.inf)
    if score.max() < 1e-10:  # identical / flat, no interior elbow
        return endpoint(r, q, 0.), 'flat_or_no_valid_peak'
    return float(grid[1:-1][np.argmax(score)]), 'max_slope'


def combine_intervals(lo, hi):
    return float(np.max(lo)), float(np.min(hi))


def audit_channel(ref, u, u_fit, u_fold, seed):
    rs, us = cv_scores(ref, u, u_fit, u_fold, seed)
    x, r, q, bandwidth = densities(rs, us[u_fit])
    slope, flag = slope_endpoint(r, q)
    # Use only the non-negligible reference or target density grid for interpolation.
    # At truly empty KDE cells the ratio is undefined; target scores outside the
    # fit-subsample grid use the boundary ratio and are counted separately.
    support = r + q > 1e-12
    ratio = r[support] / np.maximum(q[support], 1e-12)
    posterior = np.clip(slope * np.interp(us, x[support], ratio), 0, 1)
    sensitivity = []
    for factor in (.65, 1.50):
        _, rf, qf, _ = densities(rs, us[u_fit], factor)
        sensitivity.append(slope_endpoint(rf, qf)[0])
    auc = roc_auc_score(np.repeat([1, 0], [len(rs), len(u_fit)]), np.r_[rs, us[u_fit]])
    diag = dict(ref_n=len(rs), u_density_n=len(u_fit), u_scored_n=len(us), bandwidth=bandwidth,
                domain_auc=auc, slope=slope, slope_flag=flag, deficit_at_slope=float(deficit(slope, r, q)),
                slope_bw065=sensitivity[0], slope_bw150=sensitivity[1], posterior_mean=posterior.mean(),
                posterior_sd=posterior.std(), outside_support=np.mean((us < x[support].min()) | (us > x[support].max())))
    bounds = [endpoint(r, q, d) for d in DELTAS]
    return diag, bounds, posterior


def controls():
    out = []
    cases = [
        ('separated', [.0, 1.], [1., .0], [.72, .28], (.28, .28)),
        ('overlap', [.2, .8], [.8, .2], [.632, .368], (.21, .46)),
        ('mismatch', [.25, .75, 0.], [.25, 0., .75], [.8, .10, .10], (1-.10/.75, .10/.75)),
        ('indistinguishable', [.5, .5], [.5, .5], [.5, .5], (0., 1.)),
    ]
    for name, p, n, q, expected in cases:
        p, n, q = map(np.asarray, (p, n, q))
        hi, lo = endpoint(p, q, 0), 1 - endpoint(n, q, 0)
        np.testing.assert_allclose([lo, hi], expected, atol=1e-10)
        np.testing.assert_allclose([slope_endpoint(p, q)[0], 1 - slope_endpoint(n, q)[0]], [hi, lo], atol=.00101)
        assert all(endpoint(p, q, d) <= endpoint(p, q, e) for d, e in zip(DELTAS, DELTAS[1:]))
        assert combine_intervals([lo, 0], [hi, 1]) == (lo, hi)
        if name == 'overlap':
            # Two distinct prevalences produce identical U with the same positive
            # density when the unspecified negative residual is allowed to vary.
            for a in (.23, .40):
                residual = (q - a * p) / (1 - a)
                assert np.min(residual) >= 0
                np.testing.assert_allclose(a*p + (1-a)*residual, q)
        out.append(dict(case=name, lo=lo, hi=hi, discrepancy=max(lo-hi, 0), passed=True))

    # Continuous separable population with irrelevant noise; exercises actual
    # domain fits, independent reference polarity, KDE, and OOF scoring end to end.
    rng = np.random.default_rng(SEED)
    p = rng.normal([3, 0], [.3, 1.], (2500, 2))
    n = rng.normal([-3, 0], [.3, 1.], (2500, 2))
    u = np.vstack((rng.normal([3, 0], [.3, 1.], (2100, 2)),
                   rng.normal([-3, 0], [.3, 1.], (5400, 2))))
    u_fit, u_fold = target_cv(u, SEED)
    pdg, _, _ = audit_channel(p, u, u_fit, u_fold, SEED)
    ndg, _, _ = audit_channel(n, u, u_fit, u_fold, SEED+1)
    lo, hi = 1-ndg['slope'], pdg['slope']
    np.testing.assert_allclose([lo, hi], [.28, .28], atol=.055, rtol=0)
    out.append(dict(case='end_to_end_separable', lo=lo, hi=hi, discrepancy=max(lo-hi, 0), passed=True))
    return out


def predict(u, sources, anchor):
    """Target labels cannot be passed: only U feature matrix and historical ref banks."""
    u_fit, u_fold = target_cv(u, SEED)
    source_rows, interval_rows, arms = [], [], {}
    positive, negative = [], []
    for j, (source, p, n) in enumerate(sources):
        pdg, pub, ps = audit_channel(p, u, u_fit, u_fold, SEED + 2*j)
        ndg, nub, ns = audit_channel(n, u, u_fit, u_fold, SEED + 2*j + 1)
        positive.append(ps)
        negative.append(1 - ns)
        for label, diag in (('positive', pdg), ('negative', ndg)):
            source_rows.append(dict(source=source, channel=label, **diag))
        lo, hi = 1 - ndg['slope'], pdg['slope']
        interval_rows.append(dict(source=source, estimator='max_slope', slack=None, lo=lo, hi=hi,
                                  gap=max(0., lo-hi), contains_anchor=lo <= anchor <= hi))
        for d, pmax, nmax in zip(DELTAS, pub, nub):
            lo, hi = 1 - nmax, pmax
            interval_rows.append(dict(source=source, estimator='mass_deficit', slack=d, lo=lo, hi=hi,
                                      gap=max(0., lo-hi), contains_anchor=lo <= anchor <= hi))

    for method, d in [('max_slope', None), *[('mass_deficit', d) for d in DELTAS]]:
        rows = [r for r in interval_rows if r['estimator'] == method and r['slack'] == d]
        lo, hi = combine_intervals([r['lo'] for r in rows], [r['hi'] for r in rows])
        interval_rows.append(dict(source='intersection', estimator=method, slack=d, lo=lo, hi=hi,
                                  gap=max(0., lo-hi), contains_anchor=lo <= anchor <= hi))

    p, n = [np.mean(v, axis=0) for v in (positive, negative)]
    micro = (p+n)/2  # heuristic score, no claim of calibrated class posterior
    slope_intervals = [r for r in interval_rows if r['source'] != 'intersection' and r['estimator'] == 'max_slope']
    lo = float(np.median([r['lo'] for r in slope_intervals]))
    hi = float(np.median([r['hi'] for r in slope_intervals]))
    arms['pu_pos_endpoint'] = reconcile(p, hi, 1)
    arms['pu_neg_complement'] = reconcile(n, lo, 1)
    arms['pu_endpoint_midpoint'] = reconcile(micro, (lo+hi)/2, 1)
    mass = next(r for r in interval_rows if r['source'] == 'intersection' and r['slack'] == CAP_SLACK)
    projected = float(np.clip(anchor, mass['lo'], mass['hi'])) if mass['lo'] <= mass['hi'] else anchor
    adjustment = float(np.clip(WEIGHT * (projected-anchor), -CAP, CAP))
    arms['pu_anchor_score'] = reconcile(micro, anchor, 1)
    arms['pu_interval_cap'] = reconcile(micro, anchor + adjustment, 1)
    arms['uniform_anchor'] = np.full(len(u), anchor)
    arms['uniform_cap'] = np.full(len(u), anchor + adjustment)
    return arms, source_rows, interval_rows, dict(projection=projected, adjustment=adjustment,
                                                lo_median=lo, hi_median=hi, projection_abstain=mass['gap'] > 0)


def evaluate_fold(key, arms, y, frozen, private, reference):
    paired, scores = [], []
    sets = {'fold': frozen['partition_seeds'],
            'paired': range(private['seed_start'], private['seed_start'] + private['partitions'])}
    k = frozen['competition']['lots']
    oracle = {m: reconcile(v, float(y.mean()), 1) for m, v in arms.items()}
    for panel, seeds in sets.items():
        for seed, lot, order in partitions(len(y), k, seeds):
            truth = aggregate(y, lot, k)
            sizes = np.bincount(lot, minlength=k)
            base = reference.loc[(*key.values(), panel, seed)]
            require(round(base.signed_counts*k+truth.sum()) == int(np.rint(reference.attrs['anchor']*len(y))),
                    'Champion archive not aligned with target count')
            for m, p in arms.items():
                count = aggregate(p, lot, k)
                ae = abs(round_counts(count, sizes)-truth)
                scores.append(dict(method=m, sample=panel, mae=abs(count-truth).mean(),
                                   oracle_mae=abs(aggregate(oracle[m],lot,k)-truth).mean()))
                paired.append(key | dict(method=m, sample=panel, seed=seed, mae20=ae.mean(),
                                         mae14=ae[order[:14]].mean(),
                                         delta20_ebm=ae.mean()-base.mae,
                                         delta14_ebm=ae[order[:14]].mean()-base.mae14))
    pair = pd.DataFrame(paired)
    pairmean = pair.groupby(['method','sample'])[ ['mae20','mae14','delta20_ebm','delta14_ebm'] ].mean()
    means = pd.DataFrame(scores).groupby(['method','sample'])[['mae','oracle_mae']].mean()
    rows = [key | dict(method=m, rate=float(p.mean()), actual=float(y.mean()),
                       signed_pp=100 * float((p-y).mean()), mae=means.loc[(m,'fold'),'mae'],
                       oracle_mae=means.loc[(m,'fold'),'oracle_mae'], auc=roc_auc_score(y,p),
                       mae14=pairmean.loc[(m,'paired'),'mae14'], mae20_integer=pairmean.loc[(m,'paired'),'mae20'],
                       delta20_ebm=pairmean.loc[(m,'paired'),'delta20_ebm'],
                       delta14_ebm=pairmean.loc[(m,'paired'),'delta14_ebm']) for m,p in arms.items()]
    return rows, paired


def run(out):
    guard()
    out.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    frozen, private = [json.loads(p.read_text()) for p in (FROZEN, PRIVATE)]
    comparators = ('ebm_cap','v7','v6','seg_cap','global_elsa','global_elsa_cap',
                   'global_elsa_robust_cap','seg_elsa','seg_elsa_cap')
    old = pd.read_csv(ARCHIVE).query("scenario == 'observed' and method in @comparators").drop(columns='scenario')
    require(len(old) == len(PLAN)*len(comparators), 'Missing comparison rows')
    baseline = old.query("method == 'ebm_cap'").set_index(['protocol','month'])
    integer = pd.read_csv(INTEGER).query("scenario == 'observed' and method == 'restos'").set_index(
        ['protocol','month','sample','seed'], verify_integrity=True)
    manifest = dict(features=COLS, seed=SEED, historical_only=True, threads=1, cv=NCV, ref_max=REF_N, u_max=U_N,
                    ntc=NTC, slacks=DELTAS, kde_grid=GRID_SIZE, bandwidth_rule=BW_MULT, cap=CAP, weight=WEIGHT,
                    cap_slack=CAP_SLACK, deadline=STOP.isoformat(), started=datetime.now(LIMA).isoformat(),
                    packages={x: version(x) for x in ('numpy','scipy','pandas','scikit-learn')},
                    sha256={p.as_posix():sha(p) for p in (Path(__file__),TRAIN,FROZEN,PRIVATE,ARCHIVE,INTEGER,
                                                         Path('src/tadq/evaluation.py'))})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    pd.DataFrame(controls()).to_csv(out/'controls.csv', index=False)
    data = pd.read_csv(TRAIN, usecols=[DATE,Y,*COLS], dtype={Y:'int8',**dict.fromkeys(COLS,'float32')},
                       parse_dates=[DATE], keep_default_na=False, na_values=['','NA'])
    period = data[DATE].dt.strftime('%Y-%m').to_numpy()
    require(tuple(np.unique(period)) == HISTORY and data[Y].isin([0,1]).all(), 'Invalid history data contract')
    fold_grid = {(protocol, month): (i.to_numpy(),j.to_numpy()) for protocol in ('rolling','embargo')
                 for month,i,j in splits(data[DATE],protocol)}
    require(set(fold_grid) == PLAN == set(baseline.index), 'Frozen fold grid changed')
    x = data.loc[:,COLS].to_numpy(); y = data[Y].to_numpy()
    require(not np.isinf(x).any(), 'Inf in selected X')
    del data
    metrics, paired, estimates, bounds, runtime = [], [], [], [], []
    for (proto, month), (i, j) in fold_grid.items():
        start = perf_counter()
        key = dict(protocol=proto,month=month)
        anchor = float(baseline.loc[(proto,month),'rate'])
        # Isolate labels: use source Y only to select historical P or N references;
        # target Y is sliced for evaluation strictly after every prediction is fixed.
        sources = []
        for source in np.unique(period[i]):
            ix = np.flatnonzero(i & (period == source))
            sources.append((source,x[ix[y[ix]==1]],x[ix[y[ix]==0]]))
        p, e, b, adjustment = predict(x[j], sources, anchor)
        estimates.extend(key | r for r in e)
        bounds.extend(key | r for r in b)
        integer.attrs['anchor'] = anchor
        y_eval = y[j]
        require(np.isclose(y_eval.mean(),baseline.loc[(proto,month),'actual'], rtol=0, atol=1e-13), 'Archive fold mismatch')
        m, pairs = evaluate_fold(key, p, y_eval, frozen, private, integer)
        metrics.extend(m)
        paired.extend(pairs)
        runtime.append(key | dict(**adjustment, anchor=anchor, seconds=perf_counter()-start,
                                  peak_working_mib=working_mib(), source_months='+'.join(s[0] for s in sources)))
        require(working_mib() < 500, 'Exceeded 500 MiB working-set budget')
        for name, rows in [('folds',metrics),('paired',paired),('channels',estimates),('intervals',bounds),('runtime',runtime)]:
            pd.DataFrame(rows).to_csv(out/(name+'.csv'),index=False)
        print(proto, month, round(runtime[-1]['seconds'], 2), round(working_mib(), 1), flush=True)
    summary = pd.concat([pd.DataFrame(metrics),old.assign(archive=True)],ignore_index=True)
    summary['archive'] = summary.archive.eq(True)
    summary.to_csv(out/'comparison.csv', index=False)
    summary['regime'] = np.where(summary.protocol.eq('embargo'),'embargo',
                                 np.where(summary.month.eq('2025-07'),'shock_rolling','normal_rolling'))
    metrics_for_summary = ['mae','mae14','oracle_mae','delta20_ebm','delta14_ebm']
    groups = ['method','archive']
    pd.concat([summary.groupby(['regime',*groups])[metrics_for_summary].mean().reset_index(),
               summary.query("protocol == 'rolling'").groupby(groups)[metrics_for_summary].mean().reset_index().assign(regime='rolling')]
              ).to_csv(out/'summary.csv', index=False)
    manifest.update(completed=datetime.now(LIMA).isoformat(), peak_working_mib=working_mib(), seconds=perf_counter()-started)
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    with threadpool_limits(limits=1):
        run(parser.parse_args().out)
