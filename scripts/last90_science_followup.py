"""E2: held-out class-conditional three-way rank audit; no prediction or fit."""
import os

for var in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
            'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[var] = '1'

import argparse
from datetime import datetime
from itertools import product
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from last90_science import FIELDS, FOLDS, LIMA, PORT, TRAIN, peak_mib
from tadq.data import DATE, Y, sha
from tadq.evaluation import splits


OUT = Path('experiments/last90/e2')
SEED = 9042026
REPS = 32
PRACTICAL = .02
PAIRS = ((0, 1), (0, 2), (1, 2))
SIGNS = np.array(list(product((-1, 1), repeat=3)))
BASIS = np.column_stack([*(SIGNS[:, i] * SIGNS[:, j] for i, j in PAIRS), SIGNS.prod(axis=1)])


def signed_half(x):
    """Expected sign under uniform spreading of ties in empirical rank space."""
    _, inv, counts = np.unique(x, return_inverse=True, return_counts=True)
    hi = np.cumsum(counts)
    lo = hi - counts
    below = np.clip(len(x) / 2 - lo, 0, counts)
    scores = (1 - 2 * below / counts)[inv]
    return scores, float(counts[(lo < len(x) / 2) & (hi > len(x) / 2)].sum() / len(x))


def moments(x):
    s, ties = zip(*(signed_half(col) for col in x.T))
    a, b, c = s
    assert max(abs(v.mean()) for v in s) < 1e-12
    m = np.array([(a * b).mean(), (a * c).mean(), (b * c).mean(), (a * b * c).mean()])
    assert np.min(1 + BASIS @ m) >= -1e-12
    return m, ties


def synthetic():
    m1 = moments(SIGNS[SIGNS.prod(axis=1) == 1])[0]
    m0 = moments(SIGNS[SIGNS.prod(axis=1) == -1])[0]
    np.testing.assert_array_equal(m1, [0, 0, 0, 1])
    np.testing.assert_array_equal(m0, [0, 0, 0, -1])
    rng = np.random.default_rng(SEED)
    row = rng.integers(-3, 5, size=(1001, 3))
    np.testing.assert_allclose(moments(row)[0], moments(np.exp(row[rng.permutation(len(row))]))[0], atol=1e-14)
    const = row.copy()
    const[:, 0] = 1
    t, tie = moments(const)
    np.testing.assert_array_equal(t[[0, 1, 3]], 0)
    assert tie[0] == 1
    return dict(parity_positive=m1.tolist(), parity_negative=m0.tolist(),
                monotone_and_row_permutation=True, constant_feature=True)


def split_differences(x, rng):
    out = []
    for _ in range(REPS):
        a, b = np.array_split(rng.permutation(len(x)), 2)
        out.append(moments(x[a])[0][-1] - moments(x[b])[0][-1])
    return np.array(out)


def run(out):
    out.mkdir(parents=True, exist_ok=True)
    if (out / 'manifest.json').exists() or (out / 'fold_comparisons.csv').exists():
        raise FileExistsError(out)
    started = datetime.now(LIMA)
    clock = perf_counter()
    checks = synthetic()
    cols = (DATE, Y, *FIELDS)
    df = pd.read_csv(TRAIN, usecols=cols, parse_dates=[DATE],
                     dtype={Y: 'int8', **dict.fromkeys(FIELDS, 'float64')})
    periods = df[DATE].dt.strftime('%Y-%m')
    assert sorted(periods.unique()) == [f'2025-{m:02}' for m in (5, 6, 7, 8)]
    assert df[Y].isin((0, 1)).all()
    rng = np.random.default_rng(SEED)
    states, moment_rows = {}, []
    for (month, y), g in df.groupby([periods, Y], sort=True):
        x = g[list(FIELDS)].to_numpy()
        x = x[np.isfinite(x).all(axis=1)]
        m, ties = moments(x)
        states[month, y] = (m, split_differences(x, rng))
        moment_rows.append(dict(month=month, label=y, n_total=len(g), n_complete=len(x),
                                coverage=len(x)/len(g), pair_income_balance=m[0],
                                pair_income_card=m[1], pair_balance_card=m[2], tau=m[3],
                                **{f'median_tie_{f}': v for f, v in zip(FIELDS, ties)}))

    rows, feasibility, seen, unique = [], [], [], {}
    inputs = [TRAIN, Path(__file__), Path(peak_mib.__code__.co_filename), OUT / 'protocol.md']
    for proto in ('rolling', 'embargo'):
        for target, fit, _ in splits(df[DATE], proto):
            seen.append((proto, target))
            sources = sorted(periods[fit].unique())
            available = sources[2:]
            archive = PORT / f'{proto}-{target}.json'
            inputs.append(archive)
            diag = json.loads(archive.read_text())['diagnostic']
            rates = diag['rates']
            assert len(rates) == len(sources)
            median = float(np.median(rates))
            one = len(sources) == 1
            if one:
                assert rates[0] == median
            feasibility.append(dict(protocol=proto, month=target, sources=';'.join(sources),
                                    eligible_multi_source_pseudo_targets=';'.join(available),
                                    n_eligible=len(available), one_source_fallback=one,
                                    archived_source_median=median,
                                    action='leave_original_median_untouched'))
            for src in sources:
                for y in (0, 1):
                    k = src, target, y
                    if k not in unique:
                        s, ds = states[src, y]
                        t, dt = states[target, y]
                        d = t - s
                        ref95 = float(np.quantile(abs((ds - dt) / 2), .95))
                        flag = abs(d[-1]) > max(PRACTICAL, ref95)
                        unique[k] = dict(source=src, target=target, label=y, tau_source=s[-1], tau_target=t[-1],
                                         delta_tau=d[-1], delta_pair_income_balance=d[0], delta_pair_income_card=d[1],
                                         delta_pair_balance_card=d[2], split_ref95=ref95,
                                         max_pair_tv=max(abs(d[:3])) / 2, triple_component_tv=abs(d[-1]) / 2,
                                         joint_rank_cell_tv=float(abs(BASIS @ d).sum()/16),
                                         descriptive_flag=flag, larger_than_pairwise=flag and abs(d[-1]) > max(abs(d[:3])))
                    rows.append(dict(protocol=proto, **unique[k]))

    assert seen == FOLDS
    peak = peak_mib()
    assert peak < 450, peak
    unique_df = pd.DataFrame(unique.values())
    coverage = pd.DataFrame(moment_rows)
    summary = dict(unique_comparisons=len(unique_df), repeated_fold_comparisons=len(rows),
                   flags=int(unique_df.descriptive_flag.sum()),
                   flags_larger_than_pairwise=int(unique_df.larger_than_pairwise.sum()),
                   max_triple_tv=float(unique_df.triple_component_tv.max()),
                   coverage_min=float(coverage.coverage.min()), coverage_max=float(coverage.coverage.max()),
                   n_fits=0, new_predictions=0)
    for name, table in (('fold_comparisons', rows), ('unique_comparisons', unique_df),
                        ('month_class_moments', coverage), ('selector_feasibility', feasibility)):
        p = out / f'{name}.csv'
        pd.DataFrame(table).to_csv(p, index=False)
        inputs.append(p)
    for name, obj in (('summary', summary), ('synthetic', checks)):
        p = out / f'{name}.json'
        p.write_text(json.dumps(obj, indent=2), encoding='utf-8')
        inputs.append(p)
    manifest = dict(start_lima=started.isoformat(), end_lima=datetime.now(LIMA).isoformat(),
                    seconds=perf_counter() - clock, peak_working_set_mib=peak, threads=1,
                    folds=seen, usecols=cols, seed=SEED, split_reps=REPS, practical_tau=PRACTICAL,
                    hashes={p.as_posix(): sha(p) for p in inputs})
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(json.dumps(summary, indent=2), f'\n{peak:.1f} MiB peak')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, default=OUT)
    with threadpool_limits(limits=1):
        run(ap.parse_args().out)
