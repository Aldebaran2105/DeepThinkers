"""Paired retrospective research; no official inference or product integration."""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import ndtr, xlogy
from sklearn.mixture import GaussianMixture

from final_portfolio import CONFIGS, DATA
from competitive import load
from run_v8 import evaluate
from tadq.data import CATS, DATE, Y
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits
from tadq.research.final_portfolio import fit, infer
from tadq.research.v7 import matrix


RESEARCH = Path('configs/grand_final/research.json')


def profile(obs, refs, grid, contamination):
    """Profile multinomial deviance per row over arbitrary contamination mass."""
    mix = (1-grid[:, None])*refs[0] + grid[:, None]*refs[1]
    lower = (1-contamination)*mix
    if contamination == 0:
        q = lower
    else:
        lo, hi = np.zeros((len(grid), 1)), np.ones((len(grid), 1))
        for _ in range(42):
            mid = (lo+hi)/2
            over = np.maximum(lower, mid*obs).sum(axis=1, keepdims=True) > 1
            lo, hi = np.where(over, lo, mid), np.where(over, mid, hi)
        q = np.maximum(lower, (lo+hi)/2*obs)
    return np.maximum(0, 2*(xlogy(obs, obs)-xlogy(obs, q)).sum(axis=1))


def family_rate(bundle, val, anchor, w, screen, cfg):
    x = np.column_stack(matrix(bundle['d'], val))
    estimates = []
    for i, (_, ix, mapper) in enumerate(bundle['mappers']):
        mu = bundle['mu'][:, :, i*32:(i+1)*32]
        d = mu[:, 1]-mu[:, 0]
        norm = np.linalg.norm(d, axis=1)
        keep = norm >= cfg['family_min_norm']
        if keep.any():
            obs = mapper.transform(x[:, ix]).mean(axis=0)
            rates = np.einsum('ij,ij->i', (obs-mu[:, 0])[keep], d[keep])/norm[keep]**2
            estimates.append(np.median(np.clip(rates, 0, 1)))
    delta = np.median(estimates)-anchor if estimates else 0.
    return anchor+w*np.clip(screen['weight']*delta, -screen['cap'], screen['cap'])


def mixture_median_counts(means, variances, weights, sizes):
    """Smallest integer with approximate continuity-corrected mixture CDF >= .5."""
    lo, hi = np.zeros_like(sizes), sizes.copy()
    while np.any(lo < hi):
        active = lo < hi
        mid = (lo+hi)//2
        delta = mid+.5-means
        cdf = np.where(variances > 0, ndtr(delta/np.sqrt(np.maximum(variances, 1e-12))), delta >= 0)
        above = (np.asarray(weights) @ cdf) >= .5
        lo, hi = np.where(active & ~above, mid+1, lo), np.where(active & above, mid, hi)
    return lo


def generalization(bundle, va, screen, base):
    rows = []
    def run(name, frame, invariant=False, rejects=False):
        try:
            p, d = infer(bundle, frame, screen)
        except (ValueError, TypeError, KeyError) as exc:
            if not rejects: raise
            rows.append(dict(case=name, status='rejected', reason=type(exc).__name__))
            return
        assert not rejects
        p = p['ebm_cap']
        assert np.isfinite(p).all() and ((p >= 0)&(p <= 1)).all()
        if invariant: np.testing.assert_allclose(p, base, rtol=0, atol=1e-10)
        for k in (1, 7, 31):
            ids = np.floor(k*(np.arange(len(p))/len(p))**2).astype(int)
            sizes = np.bincount(ids, minlength=k)
            counts = round_counts(aggregate(p, ids, k), sizes)
            assert (counts >= 0).all() and (counts <= sizes).all() and counts.sum() == round(p.sum())
        rows.append(dict(case=name, status='ok', n=len(p), rate=p.mean(), quality=d['quality']))

    run('reorder_columns', va[va.columns[::-1]], invariant=True)
    run('new_dataframe_index', va.set_axis(np.arange(len(va))+900000), invariant=True)
    run('new_reserved_ids', va.assign(ID_REGISTRO=np.arange(len(va))+900000, ID_LOTE='NEW'), invariant=True)
    run('small_portfolio', va.sample(137, random_state=721))
    run('shifted_composition', va.loc[base >= np.quantile(base, .7)])
    run('rescaled_income', va.assign(INGRESO=va.INGRESO*100))
    run('structural_missing', va.assign(INGRESO=np.nan))
    run('new_category', va.assign(**{next(iter(CATS)): 'NEW_LEVEL'}))
    run('missing_column', va.drop(columns='INGRESO'), rejects=True)
    run('bad_numeric_type', va.assign(INGRESO='bad'), rejects=True)
    return rows


def benchmark(out):
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    screen, v7, frozen, views, ebm = [json.loads(p.read_text()) for p in CONFIGS]
    cfg = json.loads(RESEARCH.read_text())
    grid = np.linspace(0, 1, round(1/cfg['profile_grid_step'])+1)
    seed = frozen['seed']
    frame, fields = load(DATA)
    folds, profiles, decisions = [], [], []
    for proto in ('rolling', 'embargo'):
        for month, i, j in splits(frame[DATE], proto):
            key = dict(protocol=proto, month=month)
            tr, va = frame.loc[i], frame.loc[j].drop(columns=Y)
            labels = frame.loc[j, Y].to_numpy()
            bundle = fit(tr, fields, v7, views['views'], ebm, seed)
            bank, diag = infer(bundle, va, screen)
            p, w, anchor = bank['ebm_cap'], diag['quality'], diag['anchor']
            f_rate = family_rate(bundle, va, anchor, w, screen, cfg)
            if abs(f_rate-anchor)>screen['cap']+1e-12: raise AssertionError('cap')
            # Freeze preprocessing on history; learn soft state regions, then classify into hard bins.
            ix = [bundle['d']['nums'].index(c) for c in cfg['latent_fields']]
            hx, tx = (matrix(bundle['d'], f)[0][:, ix] for f in (tr, va))
            rng = np.random.default_rng(seed)
            states = GaussianMixture(cfg['latent_states'], covariance_type='diag', reg_covar=.03,
                                     random_state=seed, n_init=2).fit(hx[rng.choice(len(hx), min(len(hx), cfg['max_fit_rows']), replace=False)])
            hs, ts = states.predict(hx), states.predict(tx)
            n = states.n_components
            freq = lambda a: (lambda c: c/c.sum())(np.bincount(a, minlength=n)+.5)
            obs = freq(ts)
            y = tr[Y].to_numpy()
            by_month = np.array([[freq(hs[m & (y==c)]) for c in (0,1)]
                                 for date in sorted(tr[DATE].unique()) for m in [tr[DATE].eq(date).to_numpy()]])
            pooled = np.array([freq(hs[y==c]) for c in (0,1)])
            parts = list(partitions(len(va), 20, frozen['partition_seeds']))
            scored = {'v7': bank['v7'], 'ebm_cap': p, 'family_cap': reconcile(bank['ebm'], f_rate, 1)}
            for name, refs in [('pooled', pooled), ('month_equal', by_month.mean(axis=0))]:
                for e in cfg['contamination']:
                    loss = profile(obs, refs, grid, e)
                    profiles.extend(key|dict(reference=name, contamination=e, rate=r, deviance_per_row=l)
                                    for r, l in zip(grid, loss))
                    if e==0:
                        r = grid[loss.argmin()]
                        scored['latent_'+name] = reconcile(bank['ebm'], r, 1)
                        if name=='month_equal':
                            posterior = r*refs[1,ts]/((1-r)*refs[0,ts]+r*refs[1,ts])
                            scored['latent_state_micro'] = reconcile(posterior, r, 1)
            scored['latent_no_adapt'] = reconcile(bank['ebm'], float(np.median(tr.groupby(DATE)[Y].mean())), 1)
            folds.extend(key|dict(method=k, **evaluate(labels, a, parts)) for k, a in scored.items())
            scenario = [reconcile(p, p.mean()+w*d, 1) for d in cfg['macro_offsets']]
            for s, lot, _ in parts:
                sizes = np.bincount(lot, minlength=20)
                agg = lambda a: aggregate(a, lot, 20)
                means = np.array([agg(a) for a in scenario]); var = np.array([agg(a*(1-a)) for a in scenario])
                truth = agg(labels)
                for name, counts in [('coherent', round_counts(agg(p), sizes)),
                                     ('conditional_normal', mixture_median_counts(means[1:2], var[1:2], [1], sizes)),
                                     ('scenario_median', mixture_median_counts(means, var, cfg['macro_weights'], sizes))]:
                    decisions.append(key|dict(seed=s, method=name, mae=np.mean(abs(truth-counts)),
                                              signed_count_error=counts.sum()-truth.sum()))
            if proto=='rolling' and month=='2025-08':
                pd.DataFrame(generalization(bundle, va, screen, p)).to_csv(out/'generalization_cases.csv', index=False)
            print(proto, month, flush=True)
    for name, rows in [('fold_metrics', folds), ('likelihood_profiles', profiles), ('decision_metrics', decisions)]:
        pd.DataFrame(rows).to_csv(out/(name+'.csv'), index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    benchmark(args.out)


if __name__=='__main__':
    main()
