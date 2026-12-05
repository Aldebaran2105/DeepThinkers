"""Line B: disjoint bag-level QuantCal screen on the five frozen history cuts."""
import os

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
             'BLIS_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[name] = '1'

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from sklearn.impute import SimpleImputer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from tadq.data import DATE, RESERVED, Y, sha
from tadq.evaluation import aggregate, partitions, round_counts


OUT = Path('experiments/heuristic_attack/b')
TRAIN = Path('datos/entrenamiento.csv')
ARCHIVE = Path('experiments/last_optimization/run/paired.csv')
ANCHORS = Path('experiments/final_competitive_research/portfolio/fold_metrics.csv')
ROBUST = Path('experiments/final_predictive_attack/panel/folds.csv')
CAP_CONFIG = Path('configs/final_competitive_research/screen.json')
PAPER = 'https://qcds-2026.github.io/proceedings/11Sachini.pdf'
LIMA = timezone(timedelta(hours=-5))
CUTOFF = datetime(2026, 12, 4, 18, 30, tzinfo=LIMA)
MONTHS = ('2025-05', '2025-06', '2025-07', '2025-08')
FOLDS = (('rolling', MONTHS[1], MONTHS[:1]), ('rolling', MONTHS[2], MONTHS[:2]),
         ('rolling', MONTHS[3], MONTHS[:3]), ('embargo', MONTHS[2], MONTHS[:1]),
         ('embargo', MONTHS[3], MONTHS[:2]))
ROLES = ('fit_scorer', 'fit_pacc', 'calibrate_bags', 'check_bags')
SPLITS = (0.60, 0.75, 0.875)
FIELDS = ('MESES_PENDIENTES_MAX', 'AVANCE_MONTO_MAX', 'NRO_CUO_PAG_MIN',
          'ANTIGUEDAD_PRIMER_DESEM_ENT', 'MONTO_DESEMBOLSADO_ENT',
          'NRO_CREDITOS_ACTUAL_ENT', 'SALDO_VIGENTE', 'NROENT_USO_TARJ_RCC',
          'MTOUSO_TARJETA_RCC', 'PEOR_ATRASO_RCC', 'SALDO_CONVENIO_PROM_RCC_ULT12M',
          'SALDO_CONSUMO_PROM_RCC_ULT3M')
GRID = np.linspace(.05, .45, 21)
CAL_REPETITIONS = 24
TEST_REPETITIONS = 12
SEED = 821933
PARTITIONS = range(81927, 82055)
K = 20
SCENARIOS = ('prior_only', 'card_mix', 'score_tilt')
ARCHIVE_CONTROLS = ('ebm_cap', 'v6', 'v7', 'seg_cap', 'global_elsa_robust_cap')


def resources(pin=False):
    """Use one allowed CPU and report OS peak resident memory."""
    if sys.platform == 'win32':
        from ctypes import Structure, WinDLL, byref, c_size_t, c_ulong, c_void_p, sizeof

        class Counters(Structure):
            _fields_ = [('cb', c_ulong), ('faults', c_ulong)] + [
                (x, c_size_t) for x in ('peak_rss', 'rss', 'peak_paged', 'paged',
                                         'peak_nonpaged', 'nonpaged', 'commit', 'peak_commit')]

        kernel, process = WinDLL('kernel32'), c_void_p(-1)
        if pin:
            allowed, system = c_size_t(), c_size_t()
            if not kernel.GetProcessAffinityMask(process, byref(allowed), byref(system)):
                raise RuntimeError('Cannot read CPU affinity')
            if not kernel.SetProcessAffinityMask(process, c_size_t(1 << (allowed.value.bit_length() - 1))):
                raise RuntimeError('Cannot bind to one CPU')
        stats = Counters()
        if not WinDLL('psapi').GetProcessMemoryInfo(process, byref(stats), sizeof(stats)):
            raise RuntimeError('Cannot read peak resident memory')
        return stats.peak_rss / 2**20
    import resource
    if pin and hasattr(os, 'sched_setaffinity'):
        os.sched_setaffinity(0, {max(os.sched_getaffinity(0))})
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**20 if sys.platform == 'darwin' else 2**10)


def isotonic_l1(x, y):
    """L1 generalized PAVA, using the lower median and equality for tied predictors."""
    order = np.argsort(x, kind='stable')
    knots, starts = np.unique(x[order], return_index=True)
    blocks = []

    def lower_median(labels):
        j = (len(labels) - 1) // 2
        return np.partition(labels, j)[j]

    for j, labels in enumerate(np.split(y[order], starts[1:])):
        blocks.append((j, j + 1, labels, lower_median(labels)))
        while len(blocks) > 1 and blocks[-2][3] > blocks[-1][3]:
            _, end, right, _ = blocks.pop()
            start, _, left, _ = blocks.pop()
            labels = np.concatenate((left, right))
            blocks.append((start, end, labels, lower_median(labels)))
    values = np.empty(len(knots))
    for start, end, labels, median in blocks:
        values[start:end] = median
    return knots, np.clip(values, 0, 1)


def checks():
    """Compare generalized PAVA to independently specified L1 linear programs."""
    r = np.random.default_rng(SEED)
    for _ in range(24):
        n = 12
        x, y = np.sort(r.integers(0, 7, n)), r.integers(0, 11, n) / 10
        knots, v = isotonic_l1(x, y)
        f = np.interp(x, knots, v)
        d = np.eye(n)[:-1] - np.eye(n)[1:]
        tied = x[:-1] == x[1:]
        i, z = np.eye(n), np.zeros((n - 1, n))
        lp = linprog(np.r_[np.zeros(n), np.ones(n)],
                     A_ub=np.vstack([np.c_[d, z], np.c_[i, -i], np.c_[-i, -i]]),
                     b_ub=np.r_[np.zeros(n - 1), y, -y], A_eq=np.c_[d, z][tied],
                     b_eq=np.zeros(tied.sum()), bounds=[(0, 1)] * n + [(0, None)] * n)
        assert lp.success and np.all(np.diff(f) >= 0) and np.all((0 <= f) & (f <= 1))
        np.testing.assert_allclose(abs(f - y).sum(), lp.fun, atol=1e-10)
    x, y = np.array([0., .5, .5, .5, 1.]), np.array([0., .1, .1, .9, 1.])
    np.testing.assert_allclose(isotonic_l1(x, y)[1], [0., .1, 1.])
    np.testing.assert_allclose(IsotonicRegression().fit(x, y).predict([.5]), [1.1 / 3])


def split_roles(month, labels, mask):
    rng = np.random.default_rng(SEED)
    groups = [[] for _ in ROLES]
    for source in np.unique(month[mask]):
        for klass in (0, 1):
            ix = rng.permutation(np.flatnonzero(mask & (month == source) & (labels == klass)))
            for g, ids in zip(groups, np.split(ix, (len(ix) * np.asarray(SPLITS)).astype(int))):
                g.append(ids)
    groups = [np.concatenate(g) for g in groups]
    np.testing.assert_array_equal(np.sort(np.concatenate(groups)), np.flatnonzero(mask))
    return groups


def conditional_means(score, labels):
    result = np.array([score[labels == c].mean() for c in (0, 1)])
    assert np.isfinite(result).all() and np.diff(result)[0] > .01
    return result


def pacc(p, ref):
    lo, hi = ref
    return np.clip((p - lo) / (hi - lo), 0, 1)


def app(pool, size, repeats, seed, scenario):
    """Sample actual scores with replacement, with an exact class count in each bag."""
    rng = np.random.default_rng(seed)
    means, truths = [], []
    for source in sorted(pool):
        weights = []
        if scenario != 'prior_only':
            for p, card in pool[source]:
                z = 1.30 * card if scenario == 'card_mix' else .35 * np.clip((p - p.mean()) / p.std(), -3, 3)
                w = np.exp(np.stack([-z, z]))
                weights.append(w / w.sum(axis=1, keepdims=True))
        for prev in GRID:
            n1 = int(np.rint(prev * size))
            for _ in range(repeats):
                score_sum = 0.
                # Stresses change score distributions within each class, not the bag prevalence.
                signs = rng.integers(2, size=2) if weights else None
                for klass, n in enumerate((size - n1, n1)):
                    p = pool[source][klass][0]
                    if scenario == 'prior_only':
                        score_sum += p[rng.integers(len(p), size=n)].sum()
                    else:
                        score_sum += p @ rng.multinomial(n, weights[klass][signs[klass]])
                means.append(score_sum / size)
                truths.append(n1 / size)
    return np.asarray(means), np.asarray(truths)


def fit_maps(raw_pcc, truth, ref):
    maps = {}
    for base, raw in {'pcc': raw_pcc, 'pacc': pacc(raw_pcc, ref)}.items():
        model = IsotonicRegression(y_min=0, y_max=1, out_of_bounds='clip').fit(raw, truth)
        maps[base, 'l2'] = model.X_thresholds_, model.y_thresholds_
        maps[base, 'l1'] = isotonic_l1(raw, truth)
    return maps


def prediction_bank(pcc, maps, ref, by_month, prior):
    pcc = np.asarray(pcc)
    bank = {'pcc': pcc, 'pacc': pacc(pcc, ref), 'history_median': np.full_like(pcc, prior),
            'pacc_month_median': np.median([pacc(pcc, q) for q in by_month], axis=0)}
    for (base, loss), (x, y) in maps.items():
        bank[f'{base}_qcal_{loss}'] = np.interp(bank[base], x, y)
    return bank


def score_pool(score, labels, month, card, ix):
    return {m: [(score[j], card[j]) for k in (0, 1)
                for j in [ix[(month[ix] == m) & (labels[ix] == k)]]]
            for m in np.unique(month[ix])}


def with_shared_composition(lot_pcc, sizes, macro):
    """Add centered raw-PCC lot deviations to the macro, preserving its total."""
    delta = lot_pcc - np.average(lot_pcc, weights=sizes)
    scale = min(1., macro / max(1e-12, -delta.min()),
                (1 - macro) / max(1e-12, delta.max()))
    counts = sizes * (macro + scale * delta)
    np.testing.assert_allclose(counts.sum(), macro * sizes.sum(), atol=1e-8, rtol=0)
    return counts


def evaluate_partitions(score, truth, macro, lot_maps, ref, by_month, prior, key, champion):
    rows = []
    for seed, lots, order in partitions(len(truth), K, PARTITIONS):
        actual = aggregate(truth, lots, K)
        sizes = np.bincount(lots, minlength=K)
        lot_pcc = aggregate(score, lots, K) / sizes
        base = champion.loc[seed]
        assert base.actual_total == actual.sum()
        direct_lots = prediction_bank(lot_pcc, lot_maps, ref, by_month, prior)
        for mode, bag_counts in (
            ('shared_composition', {m: with_shared_composition(lot_pcc, sizes, p) for m, p in macro.items()}),
            ('direct_lots', {m: sizes * p for m, p in direct_lots.items()}),
        ):
            for method, counts in bag_counts.items():
                integer = round_counts(counts, sizes)
                error = abs(integer - actual)
                mae14, mae20 = error[order[:14]].mean(), error.mean()
                rows.append(key | dict(mode=mode, seed=seed, method=method, mae14=mae14, mae20=mae20,
                                       delta14_ebm=mae14 - base.mae14, delta20_ebm=mae20 - base.mae20,
                                       predicted_total=integer.sum(), actual_total=actual.sum()))
        rows.append(key | dict(mode='frozen_archive', seed=seed, method='ebm_cap', mae14=base.mae14,
                               mae20=base.mae20, delta14_ebm=0, delta20_ebm=0,
                               predicted_total=base.predicted_total, actual_total=base.actual_total))
    return rows


def run(out):
    start = perf_counter()
    checks()
    assert not set(FIELDS) & RESERVED
    data = pd.read_csv(TRAIN, usecols=[DATE, Y, *FIELDS], dtype={Y: np.int8} | {k: np.float32 for k in FIELDS})
    month = data.pop(DATE).str.slice(0, 7).to_numpy()
    labels = data.pop(Y).to_numpy()
    features = data[list(FIELDS)].to_numpy(copy=False)
    card = np.asarray(data['MTOUSO_TARJETA_RCC'] > 0, dtype=float)
    assert tuple(sorted(set(month))) == MONTHS and set(labels) == {0, 1}
    anchor = pd.read_csv(ANCHORS).query('method == "v7"').set_index(['protocol', 'month'], verify_integrity=True)
    champion = pd.read_csv(ARCHIVE).query('method == "ebm_cap" and mode == "operational"')
    champion = champion.set_index(['protocol', 'month', 'seed'], verify_integrity=True)
    robust = pd.read_csv(ROBUST).query('scenario == "observed"').loc[lambda f: f.method.isin(ARCHIVE_CONTROLS)].copy()
    assert len(champion) == len(FOLDS) * len(PARTITIONS) and len(robust) == len(FOLDS) * len(ARCHIVE_CONTROLS)
    cap_cfg = json.loads(CAP_CONFIG.read_text())
    out.mkdir(parents=True, exist_ok=False)
    paired, synth, rates, info, knots = [], [], [], [], []
    for history in dict.fromkeys(h for _, _, h in FOLDS):
        if datetime.now(LIMA) >= CUTOFF:
            raise SystemExit('Line B runtime cutoff 18:30 Lima')
        allowed = np.isin(month, history)
        fit, ref_rows, cal, holdout = split_roles(month, labels, allowed)
        # All predictor transformations are fitted on fit only. Do not refit on calibration rows.
        model = make_pipeline(SimpleImputer(strategy='median', add_indicator=True), StandardScaler(),
                              LogisticRegression(C=1., solver='lbfgs', max_iter=200))
        model.fit(features[fit], labels[fit])
        scores = np.full(len(labels), np.nan)
        scores[allowed] = model.predict_proba(features[allowed])[:, 1]
        ref = conditional_means(scores[ref_rows], labels[ref_rows])
        by_month = [conditional_means(scores[j], labels[j])
                    for m in history for j in [ref_rows[month[ref_rows] == m]]]
        prior = np.median([labels[ref_rows[month[ref_rows] == m]].mean() for m in history])
        cal_pool = score_pool(scores, labels, month, card, cal)
        check_pool = score_pool(scores, labels, month, card, holdout)
        for protocol, m, h in FOLDS:
            if h != history:
                continue
            key = dict(protocol=protocol, month=m)
            target = month == m
            assert not (allowed & target).any() and max(h) < m
            target_score = model.predict_proba(features[target])[:, 1]
            meta = key | dict(history='+'.join(h), target_n=len(target_score), pacc_separation=np.diff(ref)[0],
                              **{name: len(j) for name, j in zip(ROLES, (fit, ref_rows, cal, holdout))})
            info.append(meta)
            bank = {}
            for bag_kind, size in [('macro', len(target_score)), ('lot', int(np.rint(len(target_score) / K)))]:
                pcc_cal, true = app(cal_pool, size, CAL_REPETITIONS, SEED + 1, 'prior_only')
                maps = fit_maps(pcc_cal, true, ref)
                bank[bag_kind] = maps
                for base, loss in maps:
                    x, y = maps[base, loss]
                    knots.extend(key | dict(bag_kind=bag_kind, size=size, base=base, loss=loss, x=a, y=b)
                                 for a, b in zip(x, y))
                for scenario in SCENARIOS:
                    pcc_test, actual = app(check_pool, size, TEST_REPETITIONS, SEED + 2, scenario)
                    for method, p in prediction_bank(pcc_test, maps, ref, by_month, prior).items():
                        e = p - actual
                        # Equation 5 conditions on the true prevalence, not on the prediction.
                        conditional = [e[actual == x].mean() for x in np.unique(actual)]
                        synth.append(key | dict(bag_kind=bag_kind, size=size, scenario=scenario, method=method,
                                                bags=len(e), mae_pp=100 * abs(e).mean(), bias_pp=100 * e.mean(),
                                                conditional_abs_bias_pp=100 * np.mean(np.abs(conditional))))
            pcc_target = target_score.mean()
            macro = {k: float(v) for k, v in prediction_bank(pcc_target, bank['macro'], ref, by_month, prior).items()}
            source_anchor = float(anchor.loc[(protocol, m), 'rate'])
            macro['same_alloc_v7_anchor'] = source_anchor
            capped = {}
            for method, raw in macro.copy().items():
                if method == 'same_alloc_v7_anchor':
                    continue
                name = method + '_cap'
                offset = cap_cfg['weight'] * (raw - source_anchor)
                macro[name] = source_anchor + np.clip(offset, -cap_cfg['cap'], cap_cfg['cap'])
                capped[name] = abs(offset) >= cap_cfg['cap']
            # First use of target labels for this fold: scoring only.
            truth = labels[target]
            actual = float(truth.mean())
            np.testing.assert_allclose(actual, anchor.loc[(protocol, m), 'actual_rate'], rtol=0, atol=1e-12)
            for method, estimate in macro.items():
                rates.append(key | dict(method=method, rate=estimate, actual=actual, signed_pp=100 * (estimate - actual),
                                        cap_bound=capped.get(method), anchor=source_anchor))
            paired.extend(evaluate_partitions(target_score, truth, macro, bank['lot'], ref, by_month, prior, key,
                                              champion.loc[(protocol, m)]))
            print(protocol, m, 'done; peak MiB', round(resources(), 1), flush=True)
    p = pd.DataFrame(paired).sort_values(['protocol', 'month', 'mode', 'method', 'seed'])
    s = pd.DataFrame(synth)
    r = pd.DataFrame(rates)
    f = p.groupby(['protocol', 'month', 'mode', 'method'], as_index=False).mean(numeric_only=True).drop(columns='seed')
    pd.testing.assert_series_equal(f.query('mode == "frozen_archive"').set_index(['protocol', 'month']).mae14,
                                   robust.query('method == "ebm_cap"').set_index(['protocol', 'month']).mae14.sort_index(),
                                   check_exact=False, rtol=0, atol=1e-11)
    robust = robust.rename(columns={'mae': 'mae20'}).assign(mode='frozen_robust_fold')
    baseline = f.query('mode == "frozen_archive"').set_index(['protocol', 'month']).mae14
    robust['delta14_ebm'] = robust.mae14 - baseline.reindex(pd.MultiIndex.from_frame(robust[['protocol', 'month']])).to_numpy()
    expanded = pd.concat([f, robust.reindex(columns=f.columns).query('method != "ebm_cap"')], ignore_index=True)
    blocks = pd.concat([expanded.assign(block=expanded.protocol),
                        expanded.query('protocol == "rolling" and month != "2025-07"').assign(block='normal')])
    summary = blocks.groupby(['mode', 'method', 'block'], as_index=False)[['mae14', 'mae20', 'delta14_ebm']].mean()
    for name, table in [('paired', p), ('folds', expanded), ('summary', summary), ('synthetic', s),
                        ('rates', r), ('design', pd.DataFrame(info)), ('knots', pd.DataFrame(knots))]:
        table.to_csv(out / (name + '.csv'), index=False)
    peak = resources()
    assert peak < 450, f'Peak RSS exceeded budget: {peak} MiB'
    paths = (Path(__file__), TRAIN, ARCHIVE, ANCHORS, ROBUST, CAP_CONFIG)
    (out / 'manifest.json').write_text(json.dumps(dict(
        reference=PAPER, threads=1, peak_rss_mib=peak, seconds=perf_counter() - start,
        exact_frozen_rff=False, features=FIELDS, seeds=dict(split=SEED, cal=SEED + 1, check=SEED + 2,
        partitions=list(PARTITIONS)), app_grid=GRID.tolist(), app_repetitions=[CAL_REPETITIONS, TEST_REPETITIONS],
        hashes={str(path.as_posix()): sha(path) for path in (*paths, *sorted(out.glob('*.csv')))},
    ), indent=2), encoding='utf-8')
    print(summary.pivot(index=['mode', 'method'], columns='block', values='mae14').round(3), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    resources(pin=True)
    with threadpool_limits(limits=1):
        run(args.out)
