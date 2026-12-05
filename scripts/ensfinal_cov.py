"""Historical-only uncertainty audit of the centered EBM→v7 micro direction."""
import argparse
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
from itertools import combinations
import json
import os
from pathlib import Path
import sys
from time import perf_counter

for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'BLIS_NUM_THREADS',
            'NUMEXPR_NUM_THREADS'):
    os.environ[key] = '1'
sys.path.insert(0, str(Path('src').resolve()))
sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))

import numpy as np
import pandas as pd
from scipy.stats import t
from threadpoolctl import threadpool_limits

from competitive import load
from final_portfolio import CONFIGS, DATA
from tadq.data import DATE, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits
from tadq.research.final_portfolio import fit, infer

OUT = Path('experiments/ensfinal/c/run-v1')
PLAN = Path('experiments/ensfinal/c/design.md')
PRIVATE = Path('configs/final_predictive_attack/research.json')
REF = Path('experiments/final_competitive_research/portfolio/fold_metrics.csv')
REF_PAIRED = Path('experiments/ultimate_final/c/lot_scores.csv')
LIMA = timezone(timedelta(hours=-5))
STOP = datetime(2026, 12, 4, 17, 10, tzinfo=LIMA)
HISTORY = ('2025-05', '2025-06', '2025-07', '2025-08')
W = .25


def exact_moments(e, d, sizes):
    """Center once at the row level; return mean marginal lot moments."""
    n = len(e)
    z = np.column_stack((e, d))
    z -= z.mean(axis=0)
    factor = np.mean(sizes * (n - sizes) / (n - 1))
    return factor * (z.T @ z) / n


def clipped_l1_optimum(e, d):
    """Unrounded paired absolute-error optimum: weighted median of the knots."""
    use = d != 0
    if not np.any(use):
        return 0.
    knots = -e[use] / d[use]
    weights = abs(d[use])
    order = np.argsort(knots)
    cumulative = np.cumsum(weights[order])
    return float(np.clip(knots[order[np.searchsorted(cumulative, cumulative[-1] / 2)]], 0, 1))


def interval(x):
    """Random-partition Monte Carlo interval, conditional on these rows and labels."""
    average = x.mean()
    half = t.ppf(.975, len(x)-1) * x.std(ddof=1) / np.sqrt(len(x))
    return average, average-half, average+half


def paired_panel(y, banks, k, seeds):
    rows, oracle14 = [], []
    fixed = {mode: (a, b, (1-W)*a + W*b) for mode, (a, b) in banks.items()}
    for seed, lots, order in partitions(len(y), k, seeds):
        sizes = np.bincount(lots, minlength=k)
        truth = aggregate(y, lots, k)
        subset = order[:14]
        for mode, predictions in fixed.items():
            a, b, blend = [aggregate(p, lots, k) for p in predictions]
            e, d = a-truth, b-a
            err = [abs(round_counts(q, sizes)-truth) for q in (a, b, blend)]
            row = dict(seed=seed, mode=mode)
            for name, r in zip(('ebm', 'v7', 'blend25'), err):
                row.update({f'{name}_mae20': r.mean(), f'{name}_mae14': r[subset].mean()})
            if mode == 'oracle_macro':
                oracle14.append((e[subset], d[subset]))
                row.update(c_ed=np.mean(e*d), v_d=np.mean(d*d), mse_ebm=np.mean(e*e))
            rows.append(row)
    return pd.DataFrame(rows), np.asarray(oracle14).transpose(1, 0, 2).reshape(2, -1)


def summarize(panel, exact, oracle14):
    v_e, c, v_d = exact[0, 0], exact[0, 1], exact[1, 1]
    w_l2 = float(np.clip(-c/v_d, 0, 1)) if v_d > 0 else 0.
    m = panel.query("mode == 'oracle_macro'")
    c_mc, c_lo, c_hi = interval(m.c_ed)
    l1_e, l1_d = oracle14
    w_l1 = clipped_l1_optimum(l1_e, l1_d)
    diag = dict(mse_ebm=v_e, c_ed_exact=c, v_d_exact=v_d, c_ed_mc=c_mc, c_ed_mc_lo=c_lo,
                c_ed_mc_hi=c_hi, v_d_mc=m.v_d.mean(), w_l2_oracle=w_l2,
                mse_change_l2_oracle=2*w_l2*c+w_l2*w_l2*v_d,
                mse_change_blend25=2*W*c+W*W*v_d, w_l1_oracle=w_l1,
                mae14_unrounded_change_l1_oracle=np.mean(abs(l1_e+w_l1*l1_d)-abs(l1_e)),
                mae14_unrounded_change_blend25=np.mean(abs(l1_e+W*l1_d)-abs(l1_e)))
    scores = []
    for mode, rows in panel.groupby('mode', sort=False):
        summary = {'mode': mode}
        for k in (14, 20):
            label = f'mae{k}'
            for name in ('ebm', 'v7', 'blend25'):
                summary[f'{name}_{label}'] = rows[f'{name}_{label}'].mean()
            delta = rows[f'blend25_{label}'] - rows[f'ebm_{label}']
            mu, lo, hi = interval(delta)
            summary.update({f'delta_{label}': mu, f'delta_{label}_mc_lo': lo,
                            f'delta_{label}_mc_hi': hi, f'win_{label}': np.mean(delta < 0)})
        scores.append(summary)
    return diag, scores


def self_check():
    e = np.array([-3, -1, 0, 1, 5.], dtype=float)
    d = np.array([0, 2, -1, 4, -3.], dtype=float)
    x = np.column_stack((e-e.mean(), d-d.mean()))
    sizes = np.array([2, 3])
    sums = np.array([x[list(ix)].sum(axis=0) for s in sizes for ix in combinations(range(len(e)), s)])
    np.testing.assert_allclose(exact_moments(e, d, sizes), sums.T @ sums / len(sums))
    e = np.array([-1., -1., 2.])
    d = np.array([5., 2., -1.])
    np.testing.assert_allclose(clipped_l1_optimum(e, d), .2)
    assert clipped_l1_optimum(e, 0*d) == 0


def run(out):
    self_check()
    out.mkdir(parents=True, exist_ok=False)
    screen, v7, frozen, views, ebm = [json.loads(p.read_text()) for p in CONFIGS]
    packages = {p: version(p) for p in ('interpret-core', 'numpy', 'pandas', 'scipy', 'scikit-learn')}
    require(packages['interpret-core'] == ebm['ebm_version'], 'EBM version mismatch')
    private = json.loads(PRIVATE.read_text())
    seeds = list(range(private['seed_start'], private['seed_start']+private['partitions']))
    k = frozen['competition']['lots']
    require(k == 20 and len(seeds) == 128, 'Unexpected common partition panel')
    ebm['threads'] = 1
    paths = [Path(__file__), PLAN, *CONFIGS, PRIVATE, REF, REF_PAIRED,
             DATA/'entrenamiento.csv', DATA/'diccionario.xlsx',
             Path('src/tadq/research/final_portfolio.py'), Path('src/tadq/evaluation.py')]
    manifest = dict(threads=1, training_cutoff=STOP.isoformat(), packages=packages,
                    seeds=seeds, lots=k, preset_v7_share=W, history=HISTORY,
                    sha256={p.as_posix(): sha(p) for p in paths})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    ref = pd.read_csv(REF).set_index(['protocol', 'month', 'method'])
    ref_paired = pd.read_csv(REF_PAIRED).query("panel == 'historical14' and method == 'ebm_cap'")
    ref_paired = ref_paired.set_index(['protocol', 'month', 'mode', 'seed'])
    frame, fields = load(DATA)
    frame = frame[[*fields, DATE, Y]]
    months = frame[DATE].dt.strftime('%Y-%m')
    require(tuple(sorted(months.unique())) == HISTORY, 'Unexpected input months')
    plan = [(p, m, tr, te) for p in ('rolling', 'embargo') for m, tr, te in splits(frame[DATE], p)]
    require(len(plan) == 5 and {(p, m) for p, m, _, _ in plan} == set(ref.index.droplevel('method')),
            'Unexpected historical folds')
    diagnostics, scores, panels = [], [], []
    fitted = {}
    for protocol, month, tr, te in plan:
        start = perf_counter()
        key = dict(protocol=protocol, month=month)
        hist = tuple(sorted(months[tr].unique()))
        reused = hist in fitted
        if not reused:
            require(datetime.now(LIMA) < STOP, 'No new training after 17:10 Lima')
            print('Fit', hist, datetime.now(LIMA).isoformat(), flush=True)
            fitted[hist] = fit(frame.loc[tr], fields, v7, views['views'], ebm, frozen['seed'])
        bank, quality = infer(fitted[hist], frame.loc[te, list(fields)], screen)
        a, b = bank['ebm_cap'], bank['cap']
        require(abs(a.mean()-b.mean()) < 1e-10, 'Unequal operational macro')
        y = frame.loc[te, Y].to_numpy()
        modes = {'operational': (a, b), 'oracle_macro': tuple(reconcile(p, y.mean(), 1) for p in (a, b))}
        for mode, (aa, bb) in modes.items():
            for method, pred in [('ebm_cap', aa), ('cap', bb)]:
                results = [np.mean(abs(aggregate(pred-y, lots, k)))
                           for _, lots, _ in partitions(len(y), k, frozen['partition_seeds'])]
                col = 'mae' if mode == 'operational' else 'oracle_mae'
                np.testing.assert_allclose(np.mean(results), ref.loc[(protocol, month, method), col],
                                           atol=1e-7, rtol=0)
        aa, bb = modes['oracle_macro']
        sizes = np.bincount(np.arange(len(y)) % k, minlength=k)
        exact = exact_moments(aa-y, bb-aa, sizes)
        panel, oracle14 = paired_panel(y, modes, k, seeds)
        indexed = panel.set_index(['mode', 'seed'])
        archived = ref_paired.loc[(protocol, month)].loc[indexed.index, ['mae14', 'mae20']]
        np.testing.assert_allclose(indexed[['ebm_mae14', 'ebm_mae20']], archived, rtol=0, atol=1e-12)
        diagnostic, fold_scores = summarize(panel, exact, oracle14)
        diagnostics.append(key | diagnostic | dict(quality=quality['quality'], training_months=','.join(hist),
                                                    replay_reused=reused, seconds=perf_counter()-start))
        scores.extend(key | row for row in fold_scores)
        panels.append(panel.assign(**key))
        for name, table in [('covariance', pd.DataFrame(diagnostics)), ('fold_scores', pd.DataFrame(scores)),
                            ('seed_panel', pd.concat(panels, ignore_index=True))]:
            table.to_csv(out/f'{name}.csv', index=False)
        print(protocol, month, 'c_ed', round(diagnostic['c_ed_exact'], 4),
              'delta MAE14', round(fold_scores[0]['delta_mae14'], 4), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--self-check', action='store_true')
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        if args.self_check:
            self_check()
        else:
            run(args.out)
