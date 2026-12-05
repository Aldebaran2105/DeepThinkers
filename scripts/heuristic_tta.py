"""Line D: five-fold semantic TTA on historical data, without wide refits."""
import argparse
import ctypes as ct
from pathlib import Path
import json
import os
import sys

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
             'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[name] = '1'
sys.path.insert(0, str(Path('src').resolve()))

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit, logit
from threadpoolctl import threadpool_info, threadpool_limits

from tadq.data import DATE, Y, RESERVED, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits

ROOT = Path('experiments/heuristic_attack')
DATA = Path('datos/entrenamiento.csv')
BOOK = Path('datos/diccionario.xlsx')
GUIDE = Path('GUIAS/02-base-de-datos.pdf')
ARCHIVE = Path('experiments/last_optimization/run/paired.csv')
RATEFILE = Path('experiments/final_competitive_research/portfolio/fold_metrics.csv')
FOLDS = (('rolling', '2025-06'), ('rolling', '2025-07'), ('rolling', '2025-08'),
         ('embargo', '2025-07'), ('embargo', '2025-08'))
KEYS = ['protocol', 'month', 'mode', 'seed']
AGE = 'ANTIGÜEDAD_SF'
ADV = 'AVANCE_MONTO_MAX'
FIELDS = (AGE, ADV, 'NRO_MESES_ACTIVO_ENT_ULT60M', 'ANTIGUEDAD_PRIMER_DESEM_ENT',
          'SALCAP_TOT_RCC', 'NROENT_TOT_RCC', 'MTOUSO_TARJETA_RCC', 'MESES_PENDIENTES_MAX',
          'NRO_CUO_PAG_MIN', 'AVANCE_CUO_TOT', 'SALDO_VIGENTE', 'TASA_MAX_ENT',
          'TASA_MAXIMA_ACTUAL_ENT')
PARAMS = dict(learning_rate=.06, num_leaves=23, min_data_in_leaf=150, lambda_l2=2.,
              max_bin=127, num_threads=1, verbosity=-1, deterministic=True,
              force_col_wise=True, feature_fraction=1., seed=1729, use_missing=True,
              zero_as_missing=False)
ROUNDS = 120
SEEDS = range(81927, 82055)


def peak_rss():
    if sys.platform != 'win32':
        import resource
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss *
                   (1 if sys.platform == 'darwin' else 1024))
    class Counters(ct.Structure):
        _fields_ = [('cb', ct.c_uint32), ('faults', ct.c_uint32)] + [
            (key, ct.c_size_t) for key in ('peak', 'working', 'q_peak_paged', 'q_paged',
                                          'q_peak_nonpaged', 'q_nonpaged', 'page', 'peak_page')]
    mem = Counters()
    mem.cb = ct.sizeof(mem)
    process = ct.windll.kernel32.GetCurrentProcess
    process.restype = ct.c_void_p
    get = ct.windll.psapi.GetProcessMemoryInfo
    get.argtypes = [ct.c_void_p, ct.POINTER(Counters), ct.c_uint32]
    if not get(process(), ct.byref(mem), mem.cb):
        raise OSError('GetProcessMemoryInfo failed')
    return int(mem.peak)


def history_rules(source, groups):
    checks = []
    for month in sorted(set(groups)):
        x = source.loc[groups == month, AGE].dropna().to_numpy()
        adv = source.loc[groups == month, ADV].to_numpy()
        top = float(np.max(x)) if len(x) else None
        ntop = int(np.sum(x == top)) if len(x) else 0
        below = int(np.sum(x == top - 1)) if len(x) else 0
        supported = top is not None and top > 0 and top.is_integer() and (
            ntop >= max(.05 * len(x), 10 * below))
        checks.append(dict(month=month, age_max=top, age_atom_n=ntop, age_below_n=below,
                           finite_age_n=len(x), age_supported=bool(supported),
                           amortization_zero_n=int((adv == 0).sum())))
    cap = min(v['age_max'] for v in checks) if all(v['age_supported'] for v in checks) else None
    zero = 0. if all(v['amortization_zero_n'] > 0 for v in checks) else None
    return {'tenure': (AGE, cap), 'amortization': (ADV, zero)}, checks


def alternative_rows(target, name, col, bound):
    x = target[col].to_numpy()
    mask = np.zeros(len(x), dtype=bool)
    if bound is not None:
        mask = np.isfinite(x) & ((x > bound) if name == 'tenure' else (x < bound))
    view = target.loc[mask].copy()
    view[col] = np.full(len(view), bound if bound is not None else 0., dtype=x.dtype)
    return view, mask


def fit_proxy(x, y, groups):
    cells = [(i, float(y[i].mean())) for m in sorted(set(groups))
             if len(i := np.flatnonzero(groups == m))]

    def fixed_effects(z, _):
        p = np.empty_like(z)
        for i, rate in cells:
            s = z[i]
            offset = brentq(lambda b: expit(s + b).mean() - rate,
                            -s.max() - 45., -s.min() + 45., xtol=1e-10)
            p[i] = expit(s + offset)
        return p - y, np.maximum(p * (1 - p), 1e-8)

    # ASCII NumPy feature names; the ordered columns are explicit in FIELDS.
    return lgb.train(PARAMS | {'objective': fixed_effects},
                     lgb.Dataset(x.to_numpy(), label=y, params=PARAMS), num_boost_round=ROUNDS)


def variants(p, rate, quality, delta, mask):
    if quality == 0 or not np.any(delta):
        return {'alternate': p, 'tta': p, 'group_control': p}
    raw = np.clip((p - (1 - quality) * rate) / quality, 1e-12, 1 - 1e-12)
    z = logit(raw)
    alt = reconcile(expit(z + delta), rate, quality)
    group = reconcile(expit(z + mask * delta[mask].mean()), rate, quality)
    return {'alternate': alt, 'tta': (p + alt) * .5, 'group_control': (p + group) * .5}


def load_cache(meta, protocol, month, indices, y, rate):
    name = f'{protocol}-{month}.npz'
    path = ROOT/'oot'/name
    assert len(indices) == meta[name]['n'] and sha(path) == meta[name]['sha256']
    with np.load(path, allow_pickle=False) as file:
        np.testing.assert_array_equal(indices, file['row'])
        np.testing.assert_array_equal(y, file['y'])
        np.testing.assert_allclose(rate, file['rate'], rtol=0, atol=1e-12)
        np.testing.assert_allclose(file['blend'], .5 * (file['ebm'] + file['fe']), atol=1e-13, rtol=0)
        return {'ebm_cap': (file['ebm'], float(file['quality'])),
                'blend50': (file['blend'], 1.)}


def paired_scores(y, bank, rate):
    modes = {'operational': bank, 'oracle_macro': {
        k: reconcile(p, float(y.mean()), 1.) for k, p in bank.items()}}
    metrics = []
    proper = []
    for mode, predictions in modes.items():
        r = rate if mode == 'operational' else float(y.mean())
        for (base, method), p in predictions.items():
            np.testing.assert_allclose(p.mean(), r, atol=1e-12, rtol=0)
            proper.append(dict(mode=mode, base=base, method=method, rate=p.mean(),
                               brier=np.mean((p - y) ** 2)))
    for seed, lots, order in partitions(len(y), 20, SEEDS):
        actual = aggregate(y, lots, 20)
        sizes = np.bincount(lots, minlength=20)
        for mode, predictions in modes.items():
            for (base, method), p in predictions.items():
                count = round_counts(aggregate(p, lots, 20), sizes)
                e = np.abs(count - actual)
                metrics.append(dict(seed=seed, mode=mode, base=base, method=method,
                                    mae14=e[order[:14]].mean(), mae20=e.mean(),
                                    predicted_total=count.sum(), actual_total=actual.sum()))
    return pd.DataFrame(metrics), pd.DataFrame(proper)


def selftest():
    src = pd.DataFrame({AGE: np.repeat([225., 226., 227.], [1, 101, 100]),
                        ADV: np.zeros(202)})
    # Second source excludes the first top atom except one near-boundary reading.
    groups = np.repeat(['May', 'June'], [101, 101])
    a, _ = history_rules(src, groups)
    assert a == {'tenure': (AGE, 226.), 'amortization': (ADV, 0.)}
    t = pd.DataFrame({AGE: [226., 227., np.nan, 230.], ADV: [-3., np.nan, 0., 4.]})
    aa, m = alternative_rows(t, 'tenure', *a['tenure'])
    np.testing.assert_array_equal(m, [False, True, False, True])
    np.testing.assert_array_equal(aa[AGE], [226., 226.])
    bb, n = alternative_rows(t, 'amortization', *a['amortization'])
    np.testing.assert_array_equal(n, [True, False, False, False])
    assert bb[ADV].iloc[0] == 0 and t[ADV].iloc[0] == -3.
    assert alternative_rows(t, 'tenure', AGE, None)[0].empty
    p = np.array([.11, .14, .22, .33]); rate = p.mean()
    delta = np.array([0., .3, 0., -.1])
    arms = variants(p, rate, .5, delta, m)
    np.testing.assert_allclose([v.mean() for v in arms.values()], rate, atol=1e-12)
    np.testing.assert_array_equal(arms['tta'], (p + arms['alternate']) * .5)
    np.testing.assert_array_equal(variants(p, rate, 0., delta, m)['tta'], p)
    for n, v in variants(p[::-1], rate, .5, delta[::-1], m[::-1]).items():
        np.testing.assert_allclose(v[::-1], arms[n], atol=1e-12, rtol=0)
    for v in variants(p, rate, 1., np.zeros_like(delta), m).values():
        np.testing.assert_array_equal(v, p)


def run(use_cache):
    out = ROOT/'d'/('cache_overlay' if use_cache else 'proxy')
    assert not out.exists(), f'Refusing to overwrite: {out}'
    data_hash = sha(DATA)
    manifest = ROOT/'oot'/'manifest.json'
    cache = None
    if use_cache:
        record = json.loads(manifest.read_text())
        assert record['inputs'][DATA.as_posix()] == data_hash
        cache = {fold['file']: fold for fold in record['folds']}
        assert set(cache) == {f'{p}-{m}.npz' for p, m in FOLDS}
    allowed = set(pd.read_excel(BOOK, sheet_name='Diccionario', skiprows=5)['Variable'])
    assert set(FIELDS) <= allowed - RESERVED
    f = pd.read_csv(DATA, usecols=[DATE, Y, *FIELDS], keep_default_na=False,
                    na_values=['', 'NA'], dtype={Y: 'int8', **{c: 'float32' for c in FIELDS}})
    dates = pd.to_datetime(f.pop(DATE), format='%Y-%m-%d')
    y = f.pop(Y).to_numpy()
    months = dates.dt.strftime('%Y-%m').to_numpy()
    assert dates.dt.is_month_end.all() and set(months) == {'2025-05', '2025-06', '2025-07', '2025-08'}
    assert set(y) == {0, 1} and not np.isinf(f.to_numpy()).any()
    grid = [(p, m, tr.to_numpy(), te.to_numpy()) for p in ('rolling', 'embargo')
            for m, tr, te in splits(dates, p)]
    assert tuple((p, m) for p, m, _, _ in grid) == FOLDS
    rates = pd.read_csv(RATEFILE).query('method == "ebm_cap"').set_index(['protocol', 'month']).rate
    reference = pd.read_csv(ARCHIVE).set_index([*KEYS, 'method'])
    cols = ['mae14', 'mae20', 'predicted_total', 'actual_total']
    score_frames, proper_frames, diagnostics, source_checks = [], [], [], []

    for history in dict.fromkeys(tuple(sorted(set(months[tr]))) for _, _, tr, _ in grid):
        jobs = [(p, m, tr, te) for p, m, tr, te in grid if tuple(sorted(set(months[tr]))) == history]
        train = jobs[0][2]
        assert all(np.array_equal(train, tr) and not (tr & te).any() for _, _, tr, te in jobs)
        source = f.loc[train, list(FIELDS)]
        groups = months[train]
        rules, checks = history_rules(source, groups)
        source_checks.extend(dict(history='+'.join(history), **value) for value in checks)
        model = fit_proxy(source, y[train], groups)
        del source
        for p, m, _, te in jobs:
            source_rate = float(rates.loc[p, m])
            target = f.loc[te, list(FIELDS)]
            z = model.predict(target.to_numpy(), raw_score=True, num_threads=1)
            baselines = {'proxy': (reconcile(expit(z), source_rate, 1.), 1.)}
            if cache is not None:
                baselines.update(load_cache(cache, p, m, target.index.to_numpy(), y[te], source_rate))
            bank = {(key, 'unchanged'): q for key, (q, _) in baselines.items()}
            for test, (col, bound) in rules.items():
                view, mask = alternative_rows(target, test, col, bound)
                delta = np.zeros(len(target))
                if len(view):
                    delta[mask] = model.predict(view.to_numpy(), raw_score=True, num_threads=1) - z[mask]
                diagnostics.append(dict(protocol=p, month=m, view=test, field=col, bound=bound,
                                        support=bound is not None, n=len(target), changed=int(mask.sum()),
                                        raw_model_changed=int(np.count_nonzero(delta)),
                                        mean_delta_changed=delta[mask].mean() if mask.any() else 0.,
                                        rms_delta_changed=np.sqrt(np.mean(delta[mask]**2)) if mask.any() else 0.,
                                        missing=int(target[col].isna().sum())))
                for key, (q, quality) in baselines.items():
                    bank.update({(key, f'{test}_{arm}'): v for arm, v in
                                 variants(q, source_rate, quality, delta, mask).items()})
            score, proper = paired_scores(y[te], bank, source_rate)
            score = score.assign(protocol=p, month=m)
            if cache is not None:
                exact = score.query('method == "unchanged" and base != "proxy"').drop(columns='method')
                exact = exact.rename(columns={'base': 'method'}).set_index([*KEYS, 'method'])
                assert exact.index.is_unique and len(exact) == 2 * 2 * len(SEEDS)
                np.testing.assert_allclose(exact[cols], reference.loc[exact.index, cols], rtol=0, atol=1e-11)
            score_frames.append(score)
            proper_frames.append(proper.assign(protocol=p, month=m))
            assert peak_rss() < 650_000_000, 'Line D exceeded its 650 MB process peak RSS budget'
            print(f'{p}/{m}: {len(target)} rows; peak RSS {peak_rss()/1e6:.1f} MB', flush=True)
        del model

    panel = pd.concat(score_frames, ignore_index=True)
    keys = [*KEYS, 'base']
    base = panel.query('method == "unchanged"').set_index(keys)[cols]
    paired = panel.join(base.add_prefix('base_'), on=keys, validate='many_to_one')
    assert len(paired) == len(FOLDS) * len(SEEDS) * 2 * 7 * (3 if use_cache else 1)
    for col in ('predicted_total', 'actual_total'):
        np.testing.assert_array_equal(paired[col], paired[f'base_{col}'])
    paired['delta14'] = paired.mae14 - paired.base_mae14
    paired['delta20'] = paired.mae20 - paired.base_mae20
    paired['win'] = paired.delta14 < -1e-12
    paired['loss'] = paired.delta14 > 1e-12
    paired['tie'] = ~(paired.win | paired.loss)
    scores = ['mae14', 'mae20', 'delta14', 'delta20', 'win', 'loss', 'tie']
    fields = ['protocol', 'month', 'mode', 'base', 'method']
    folding = paired.groupby(fields)[scores].mean().join(
        pd.concat(proper_frames).set_index(fields)[['rate', 'brier']]).reset_index()
    summary = pd.concat([folding.assign(block=folding.protocol),
                         folding.query('protocol == "rolling" and month != "2025-07"').assign(block='normal')])
    summary = summary.groupby(['block', *fields[2:]])[scores + ['brier']].mean().reset_index()
    out.mkdir()
    for name, frame in [('paired', paired), ('folds', folding), ('summary', summary),
                        ('activation', pd.DataFrame(diagnostics)), ('source_support', pd.DataFrame(source_checks))]:
        frame.to_csv(out/f'{name}.csv', index=False)
    files = [DATA, BOOK, GUIDE, ARCHIVE, RATEFILE, Path(__file__), ROOT/'d'/'PROTOCOL.md',
             Path('src/tadq/evaluation.py'), *out.glob('*.csv')]
    if use_cache:
        files.append(manifest)
    rss = peak_rss()
    assert rss < 650_000_000
    (out/'manifest.json').write_text(json.dumps(dict(fields=FIELDS, params=PARAMS, rounds=ROUNDS,
        seeds=list(SEEDS), memory_peak_bytes=rss, pools=threadpool_info(),
        hashes={p.as_posix(): data_hash if p == DATA else sha(p) for p in files}), indent=2), encoding='utf-8')
    print(summary.query('mode == "operational" and method.str.endswith("_tta")').round(6).to_string(index=False))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--self-test', action='store_true')
    cli.add_argument('--with-cache', action='store_true')
    args = cli.parse_args()
    with threadpool_limits(limits=1):
        assert all(e['num_threads'] == 1 for e in threadpool_info())
        selftest()
        if args.self_test:
            print('Line D semantic and macro checks passed')
        else:
            run(args.with_cache)
