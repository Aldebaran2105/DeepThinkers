"""Worker E: historical prevalence from affine-invariant marginal quantiles."""
import os

for var in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
            'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[var] = '1'

import argparse
import ctypes
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from tadq.data import DATE, Y, sha
from tadq.evaluation import aggregate, partitions, round_counts, splits


OUT = Path('experiments/last90/e')
PORT = Path('experiments/final_competitive_research/portfolio')
CHAMP = Path('experiments/ultimate_final/b/fold_metrics.csv')
TRAIN = Path('datos/entrenamiento.csv')
DICT = Path('datos/diccionario.xlsx')
SCREEN = Path('configs/final_competitive_research/screen.json')
FROZEN = Path('configs/frozen.json')
FIELDS = ('INGRESO', 'SALCAP_TOT_RCC', 'MTOUSO_TARJETA_RCC')
FOLDS = [('rolling', f'2025-{m:02}') for m in (6, 7, 8)] + [
    ('embargo', f'2025-{m:02}') for m in (7, 8)]
GRID = np.linspace(0., 1., 401)
Q = np.array([.10, .20, .35, .50, .65, .80, .90])
SLACK = .0001
SHIFT = np.array([.65, -.30, .45])[:, None]
SCALE = np.array([1.20, .85, 1.10])[:, None]
LIMA = timezone(timedelta(hours=-5))


def guard():
    if datetime.now(LIMA).hour >= 17:
        raise RuntimeError('No new training at or after 17:00 Lima')


def peak_mib():
    if os.name != 'nt':
        import resource
        import sys
        unit = 2**20 if sys.platform == 'darwin' else 1024
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / unit

    from ctypes import wintypes as win

    class Counters(ctypes.Structure):
        _fields_ = [('cb', win.DWORD), ('faults', win.DWORD)] + [
            (k, ctypes.c_size_t) for k in ('peak', 'working', 'quota_peak_paged', 'quota_paged',
                                          'quota_peak_nonpaged', 'quota_nonpaged', 'page', 'peak_page')]

    get_process = ctypes.windll.kernel32.GetCurrentProcess
    get_process.restype = win.HANDLE
    get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
    get_memory.argtypes = [win.HANDLE, ctypes.POINTER(Counters), win.DWORD]
    c = Counters()
    c.cb = ctypes.sizeof(c)
    if not get_memory(get_process(), ctypes.byref(c), c.cb):
        raise ctypes.WinError()
    return c.peak / 2**20


def log_positive(x):
    return np.sort(np.log(x[np.isfinite(x) & (x > 0)]))


def bank(x, month, y):
    support = np.unique(log_positive(x))
    components = np.zeros((2, len(support)))
    months = np.unique(month)
    for src in months:
        for c in (0, 1):
            rows = x[(month == src) & (y == c)]
            if not len(rows):
                raise ValueError('Source class absent')
            z = log_positive(rows)
            components[c] += np.searchsorted(z, support, side='right') / (len(rows) * len(months))
    if (components[:, -1] <= 0).any():
        raise ValueError('No support among positive observed amounts for a source class')
    return support, components


def curves(ref, p):
    """Binary search the inverse mixture sub-CDF without a grid × rows array."""
    support, (f0, f1) = ref
    p = np.asarray(p, dtype=float).reshape(-1, 1)
    a, b = 1 - p, p
    cut = (a * f0[-1] + b * f1[-1]) * (Q - 8 * np.finfo(float).eps)
    low, high = np.zeros_like(cut, dtype=int), np.full(cut.shape, len(support) - 1)
    while (low < high).any():
        mid = (low + high) // 2
        move = a * f0[mid] + b * f1[mid] < cut
        low = np.where((low < high) & move, mid + 1, low)
        high = np.where(move, high, mid)
    return support[low]


def observed(x):
    z = log_positive(x)
    return z[np.ceil(Q * len(z)).astype(int) - 1]


def span(z):
    width = z[..., 5:6] - z[..., 1:2]
    if (width < 1e-12).any():
        raise ValueError('Degenerate .80−.20 spans')
    return width


def shape(z):
    return (z - z[..., 3:4]) / span(z)


def losses(z, t, ref_width):
    return dict(shape=np.mean((shape(z) - shape(t))**2, axis=(-2, -1)),
                unaligned=np.mean(((z - t) / ref_width)**2, axis=(-2, -1)))


def estimate(loss):
    i = int(np.argmin(loss))
    near = loss <= loss[i] + SLACK
    return i, dict(rate=float(GRID[i]), loss=float(loss[i]),
                   near_lo=float(GRID[near][0]), near_hi=float(GRID[near][-1]),
                   near_points=int(near.sum()), boundary=i in (0, len(GRID) - 1))


def synthetic():
    u = (np.arange(20003) + .5) / 20003
    x0, x1 = np.exp(u), np.exp(1.1 + 2 * u**2)
    y = np.repeat([0, 1], len(u))
    ref = bank(np.r_[x0, x1], np.zeros(len(y)), y)
    z = curves(ref, GRID)[:, None, :]
    t = curves(ref, .30) * 1.6 + 1.7
    fit = {k: estimate(v)[1] for k, v in losses(z, t, span(curves(ref, .20))).items()}
    assert abs(fit['shape']['rate'] - .30) <= .01
    assert abs(fit['unaligned']['rate'] - .30) > .10
    fit['shape']['truth'] = fit['unaligned']['truth'] = .30

    same_ref = bank(np.r_[x0, x0], np.zeros(len(y)), y)
    same = curves(same_ref, GRID)
    np.testing.assert_array_equal(same, np.repeat(same[:1], len(GRID), axis=0))
    plateau = estimate(np.mean((shape(same) - shape(same[0]))**2, axis=-1))[1]
    assert plateau['near_points'] == len(GRID)

    # F_p(t)=(1-p)t+p*t² (mixture of uniform and Beta(2,1)). For any p,
    # applying the same monotone F_p to both classes yields a uniform target.
    witnesses = []
    for p in (.05, .30, .80):
        inv = 2 * u / (1 - p + np.sqrt((1 - p)**2 + 4 * p * u))
        err = float(np.max(abs((1 - p) * inv + p * inv**2 - u)))
        assert err < 1e-12
        witnesses.append(dict(rate=p, max_error=err))
    return dict(affine=fit, identical=plateau, arbitrary_monotone=witnesses)


def uniform_mae(parts, y, p):
    rows = []
    for _, lots, order in parts:
        size = np.bincount(lots, minlength=20)
        real = aggregate(y, lots, 20)
        pred = p * size
        error = abs(pred - real)
        rounded = abs(round_counts(pred, size) - real)
        rows.append([error.mean(), error[order[6:]].mean(), rounded.mean()])
    return dict(zip(('mae', 'mae14', 'rounded_mae'), np.mean(rows, axis=0)))


def run(out):
    guard()
    started = datetime.now(LIMA)
    timer = perf_counter()
    out.mkdir(parents=True, exist_ok=True)
    if (out / 'manifest.json').exists() or (out / 'fold_metrics.csv').exists():
        raise FileExistsError(f'Choose a new output directory: {out}')
    checks = synthetic()
    screen, frozen = (json.loads(p.read_text()) for p in (SCREEN, FROZEN))
    cols = (DATE, Y, *FIELDS)
    frame = pd.read_csv(TRAIN, usecols=cols, parse_dates=[DATE],
                        dtype={Y: 'int8', **dict.fromkeys(FIELDS, 'float64')})
    assert set(frame[DATE].dt.strftime('%Y-%m')) == {'2025-05', '2025-06', '2025-07', '2025-08'}
    assert frame[Y].isin((0, 1)).all()
    archive = pd.read_csv(CHAMP).query("scenario == 'observed' and method == 'ebm_cap'")
    archive = archive.set_index(['protocol', 'month'])
    files = [TRAIN, DICT, SCREEN, FROZEN, CHAMP, Path(__file__), OUT / 'protocol.md']
    rows, nuisance, sensitivity, profiles, seen = [], [], [], [], []
    for proto in ('rolling', 'embargo'):
        for month, i, j in splits(frame[DATE], proto):
            guard()
            seen.append((proto, month))
            key = dict(protocol=proto, month=month)
            src = frame.loc[i, DATE].to_numpy()
            ytrain = frame.loc[i, Y].to_numpy()
            refs = [bank(frame.loc[i, f].to_numpy(), src, ytrain) for f in FIELDS]
            z = np.stack([curves(ref, GRID) for ref in refs], axis=1)
            width = span(z[80])
            t = np.stack([observed(frame.loc[j, f].to_numpy()) for f in FIELDS])
            # Strictly positive affine map commutes with the inverse empirical CDF.
            observations = {'observed': t, 'common_affine': SHIFT + SCALE * t}
            assessed = {s: losses(z, v, width) for s, v in observations.items()}
            estimated = {s: {arm: estimate(loss) for arm, loss in a.items()}
                         for s, a in assessed.items()}
            np.testing.assert_allclose(assessed['observed']['shape'], assessed['common_affine']['shape'],
                                       atol=1e-13, rtol=0)
            assert estimated['observed']['shape'][0] == estimated['common_affine']['shape'][0]

            # Only now reveal holdout labels, for evaluation and oracle diagnostics.
            y = frame.loc[j, Y].to_numpy()
            truth = float(y.mean())
            z_truth = np.stack([curves(ref, truth)[0] for ref in refs])[None, ...]
            parts = list(partitions(len(y), 20, frozen['partition_seeds']))
            file = PORT / f'{proto}-{month}.json'
            files.append(file)
            diag = json.loads(file.read_text())['diagnostic']
            a, w = diag['anchor'], diag['quality']
            old = archive.loc[proto, month]
            np.testing.assert_allclose([truth, y.sum()], [old.actual_rate, old.actual_count], atol=1e-10)
            for scenario, fitted in estimated.items():
                k = key | dict(scenario=scenario, truth=truth, n=len(y), anchor=a, quality=w)
                oracle_losses = losses(z_truth, observations[scenario], width)

                def add(arm, p, **extra):
                    rows.append(k | dict(method=arm, rate=p, abs_count_error=len(y) * abs(p - truth),
                                         **uniform_mae(parts, y, p)) | extra)

                for arm, (gi, est) in fitted.items():
                    p = est['rate']
                    p0 = screen['weight'] * (p - a)
                    cap = screen['cap']
                    add(arm, p, oracle_loss=float(oracle_losses[arm][0]), **est)
                    add(arm + '_cap', float(a + w * np.clip(p0, -cap, cap)), cap_saturated=abs(p0) >= cap)
                    profiles.extend(key | dict(scenario=scenario, method=arm, prevalence=gp, loss=loss)
                                    for gp, loss in zip(GRID, assessed[scenario][arm]))
                    if arm == 'shape':
                        tq = observations[scenario]
                        scale = (span(tq) / span(z[gi]))[:, 0]
                        offset = tq[:, 3] - scale * z[gi, :, 3]
                        nuisance.extend(key | dict(scenario=scenario, field=f, offset=b, scale=c,
                                                  mass_neg=ref[1][0, -1], mass_pos=ref[1][1, -1])
                                        for f, b, c, ref in zip(FIELDS, offset, scale, refs))
                        for multiplier in (.8, 1.25):
                            implied = p / (p + multiplier * (1 - p))
                            sensitivity.append(key | dict(scenario=scenario, selection_odds=multiplier,
                                                          base_rate=p, implied_rate=implied))
                if scenario == 'observed':
                    add('champion_rate_uniform', old.rate)
                    add('anchor_uniform', a)
                    rows.append(k | dict(method='ebm_cap_archive', rate=old.rate,
                                         abs_count_error=old.abs_count_error, mae=old.mae,
                                         mae14=old.mae14, rounded_mae=old.rounded_mae))
            del refs
            print(proto, month, f'{peak_mib():.1f} MiB peak', flush=True)
    assert seen == FOLDS
    peak = peak_mib()
    assert peak < 450, peak
    df = pd.DataFrame(rows)
    observed_df = df.query("scenario == 'observed'")
    regimes = {'rolling': "protocol == 'rolling'", 'embargo': "protocol == 'embargo'",
               'normal': "protocol == 'rolling' and month != '2025-07'",
               'july': "protocol == 'rolling' and month == '2025-07'"}
    summary = pd.concat([observed_df.query(expr).groupby('method')
                         [['mae', 'mae14', 'rounded_mae', 'abs_count_error']].mean().reset_index()
                         .assign(regime=group) for group, expr in regimes.items()])
    for filename, table in [('fold_metrics', df), ('nuisance', nuisance), ('sensitivity', sensitivity),
                            ('profiles', profiles), ('summary', summary)]:
        pd.DataFrame(table).to_csv(out / f'{filename}.csv', index=False)
    (out / 'synthetic.json').write_text(json.dumps(checks, indent=2), encoding='utf-8')
    files.extend(out / name for name in ('fold_metrics.csv', 'nuisance.csv', 'sensitivity.csv',
                                         'profiles.csv', 'summary.csv', 'synthetic.json'))
    manifest = dict(start_lima=started.isoformat(), end_lima=datetime.now(LIMA).isoformat(),
                    seconds=perf_counter() - timer, peak_working_set_mib=peak, threads=1,
                    folds=seen, usecols=cols, partition_seeds=frozen['partition_seeds'],
                    quantiles=Q.tolist(), grid_step=.0025, descriptive_slack=SLACK,
                    affine_log_location=SHIFT.ravel().tolist(), affine_log_scale=SCALE.ravel().tolist(),
                    hashes={str(f): sha(f) for f in files})
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--synthetic-only', action='store_true')
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        if args.synthetic_only:
            print(json.dumps(synthetic(), indent=2))
        else:
            run(args.out)
