"""Worker B: historical matched Gaussian rank-copula versus independence."""
import os

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
             'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[name] = '1'

from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter
import json
import sys

import numpy as np
import pandas as pd
from scipy.optimize import brentq, minimize
from scipy.special import expit, ndtr, ndtri
from scipy.stats import qmc
from sklearn.model_selection import train_test_split
from threadpoolctl import threadpool_limits

from competitive import load
from final_portfolio import CONFIGS
from run_v7 import stress_cases
from tadq.data import DATE, Y, sha
from tadq.evaluation import metrics, partitions, reconcile, splits
from tadq.research.final_portfolio import fit, infer
from tadq.research.v7 import matrix


OUT = Path('experiments/ultimate_final/b')
CHAMPION = Path('experiments/final_competitive_research/portfolio/fold_metrics.csv')
PRIOR = Path('experiments/predictive_breakthrough/gm/folds.csv')
GM_AUDIT = Path('experiments/final_predictive_attack/gm-audit/folds.csv')
FEATURES = ('INGRESO', 'SALCAP_TOT_RCC', 'MTOUSO_TARJETA_RCC', 'RATIOSALDO_RCC_3M')
FOLDS = [('rolling', m) for m in ('2025-06', '2025-07', '2025-08')] + [
    ('embargo', m) for m in ('2025-07', '2025-08')]
SHRINK = .15
SOBOL_POWER = 18
INDEPENDENT_MASS = .02
PROFILE_SLACK = .0001  # mean log-likelihood loss, sensitivity scale only; not a CI
LIMA = timezone(timedelta(hours=-5))


def guard():
    if datetime.now(LIMA).hour >= 17:
        raise RuntimeError('No new training at or after 17:00 Lima')


def rank_edges(x):
    """Shared history-only quartile bins on nonzero values; preserve a zero atom."""
    edges = []
    for col in x.T:
        nz = col[np.isfinite(col) & (col != 0)]
        if not len(nz):
            raise ValueError('No support for rank field')
        cuts = np.quantile(nz, [.25, .5, .75])
        if (col == 0).any():
            cuts = np.r_[cuts, 0., np.nextafter(0., 1.)]
        edges.append(np.unique(cuts))
    return edges


def bin_rows(x, edges):
    return np.column_stack([np.where(np.isfinite(col), np.searchsorted(cuts, col, side='right'),
                                    len(cuts) + 1) for col, cuts in zip(x.T, edges)])


def product(p):
    table = np.array(1.)
    for v in p:
        table = np.multiply.outer(table, v)
    return table


def table_margin(table, j):
    return table.sum(axis=tuple(k for k in range(table.ndim) if j != k))


def gaussian_table(p, corr, nodes):
    """Sobol approximation to latent Gaussian rectangles; rake to exact rank margins."""
    indep = product(p)
    if np.array_equal(corr, np.eye(len(p))):
        return indep.copy()
    u = ndtr(nodes @ np.linalg.cholesky(corr).T)
    b = [np.searchsorted(np.cumsum(v)[:-1], col) for v, col in zip(p, u.T)]
    cnt = np.bincount(np.ravel_multi_index(b, indep.shape), minlength=indep.size)
    tab = (1 - INDEPENDENT_MASS) * cnt.reshape(indep.shape) / len(nodes) + INDEPENDENT_MASS * indep
    for _ in range(300):
        for j, v in enumerate(p):
            shape = [1] * len(p)
            shape[j] = len(v)
            tab *= (v / table_margin(tab, j)).reshape(shape)
        if max(np.max(abs(table_margin(tab, j) - v)) for j, v in enumerate(p)) < 1e-10:
            break
    else:
        raise RuntimeError('Copula raking failed')
    return tab


def component(b, shape, nodes):
    """Class/source margins from fixed bins; missingness independent in both arms."""
    m, missing, scores = [], [], []
    for col, n in zip(b.T, shape):
        f = np.bincount(col, minlength=n) + .5
        p = f[:-1] / sum(f[:-1])
        m.append(p)
        missing.append(f[-1] / sum(f))
        mid = ndtri(np.cumsum(p) - p / 2)
        scores.append(np.r_[mid, np.nan][col])
    d = len(shape)
    corr = np.eye(d)
    for j in range(d):
        for k in range(j):
            ok = np.isfinite(scores[j]) & np.isfinite(scores[k])
            a, z = scores[j][ok], scores[k][ok]
            if ok.sum() >= 30 and min(a.std(), z.std()) > 1e-9:
                corr[j, k] = corr[k, j] = np.corrcoef(a, z)[0, 1]
    val, vec = np.linalg.eigh(corr)
    cov = (vec * np.maximum(val, 1e-5)) @ vec.T
    sd = np.sqrt(cov.diagonal())
    corr = (1 - SHRINK) * cov / (sd[:, None] * sd) + SHRINK * np.eye(d)
    joint = gaussian_table(m, corr, nodes)
    for j, prob in enumerate(missing):
        joint = np.concatenate([(1 - prob) * joint, prob * joint.sum(axis=j, keepdims=True)], axis=j)
    indep = product([np.r_[(1 - q) * p, q] for p, q in zip(m, missing)])
    np.testing.assert_allclose(joint.sum(), 1, atol=1e-10)
    for j in range(d):
        np.testing.assert_allclose(table_margin(joint, j), table_margin(indep, j), atol=1e-10)
    return np.stack([indep.ravel(), joint.ravel()]), corr


def fit_bank(b, g, y, shape, nodes):
    by_source = [[component(b[(g == month) & (y == c)], shape, nodes) for c in (0, 1)]
                 for month in np.unique(g)]
    return np.array([[item[0] for item in pair] for pair in by_source]).transpose(2, 0, 1, 3), np.array(
        [[item[1] for item in pair] for pair in by_source])


def pair_fit(f, h):
    """Exact concave mixture MLE, including endpoints; no rate clamp."""
    f0, f1 = f
    gap = f1 - f0
    if np.max(abs(gap)) < 1e-14:
        p = .5  # label unidentifiable, point is just the center of a flat likelihood
    else:
        score = lambda p: h @ (gap / ((1 - p) * f0 + p * f1))
        p = 0. if score(0.) <= 0 else 1. if score(1.) >= 0 else brentq(score, 0., 1.)
    dens = (1 - p) * f0 + p * f1
    return float(p), float(-h @ np.log(dens)), float(h @ (gap / dens)**2)


def profile(sources, h):
    """Allow arbitrary simplex weights per (source,class); profile total positive weight."""
    m = len(sources)
    if m == 1:
        rate, loss, _ = pair_fit(sources[0], h)
        def fixed(p):
            return float(-h @ np.log((1 - p) * sources[0, 0] + p * sources[0, 1]))
        weights = np.array([[1 - rate, rate]])
    else:
        f = sources.transpose(1, 0, 2).reshape(2 * m, -1)
        f0, f1 = sources.transpose(1, 0, 2)

        def obj(x, components):
            z = np.maximum(x @ components, 1e-200)
            return -h @ np.log(z), -components @ (h / z)

        def simplex(components, groups):
            A = np.repeat(np.eye(groups), len(components) // groups, axis=1)
            r = minimize(obj, np.full(len(components), groups / len(components)), args=(components,),
                         jac=True, method='SLSQP', bounds=[(0., 1.)] * len(components),
                         constraints={'type': 'eq', 'fun': lambda x: A @ x - 1, 'jac': lambda _: A},
                         options={'ftol': 1e-12, 'maxiter': 100})
            if not r.success or np.max(abs(A @ r.x - 1)) > 1e-8:
                raise RuntimeError(f'Source likelihood optimization failed: {r.message}')
            return r

        fit0 = simplex(f, 1)
        weights = fit0.x.reshape(2, m).T
        rate, loss = float(weights[:, 1].sum()), float(fit0.fun)

        def fixed(p):
            if p <= 0. or p >= 1.:
                return float(simplex(f0 if p <= 0. else f1, 1).fun)
            return float(simplex(np.vstack([(1 - p) * f0, p * f1]), 2).fun)

    exceed = lambda p: fixed(p) - loss - PROFILE_SLACK
    assert exceed(rate) < 1e-8
    lo = 0. if exceed(0.) <= 0 else brentq(exceed, 0., rate, xtol=1e-6)
    hi = 1. if exceed(1.) <= 0 else brentq(exceed, rate, 1., xtol=1e-6)
    return dict(rate=rate, nll=loss, profile_lo=lo, profile_hi=hi, weights=weights.tolist())


def histogram(b, shape):
    h = np.bincount(np.ravel_multi_index(b.T, shape), minlength=np.prod(shape))
    return h / h.sum()


def target_rates(bank, h, with_profile):
    mask = h > 0
    h = h[mask]
    res = []
    for b in bank:
        f = b[..., mask]
        paired = np.array([pair_fit(pair, h) for pair in f])
        equal = pair_fit(f.mean(axis=0), h)
        extra = profile(f, h) if with_profile else {}
        res.append((paired, equal, extra))
    return res


def synthetic(nodes):
    """Exact population control: dependence-only recovery and observational equivalence."""
    pi = .3
    marginal = [np.array([.25, .25, .25, .25])] * len(FEATURES)
    r = np.eye(len(marginal))
    r[0, 1] = r[1, 0] = .7
    a = gaussian_table(marginal, r, nodes).ravel()
    r[0, 1] = r[1, 0] = -.7
    b = gaussian_table(marginal, r, nodes).ravel()
    same = product(marginal).ravel()
    h = (1 - pi) * a + pi * b
    shifted_positive = .4 * a + .6 * b
    np.testing.assert_allclose(.5 * a + .5 * shifted_positive, h)
    rows = []
    for world, table, truth in (
        ('opposite_dependence', np.array([[a, b]]), pi),
        ('matched_marginals_only', np.array([[same, same]]), pi),
        ('source_class_alias', np.array([[a, b], [b, a]]), pi),
        ('invisible_conditional_drift', np.array([[a, b]]), .50),
    ):
        p = profile(table, h)
        rows.append(dict(world=world, actual_rate=truth, **p))
    assert abs(rows[0]['rate'] - pi) < 1e-8
    assert all(rows[j]['profile_hi'] - rows[j]['profile_lo'] == 1 for j in (1, 2))
    assert rows[0]['rate'] == rows[3]['rate'] and rows[3]['profile_hi'] < rows[3]['actual_rate']
    return rows


def app_controls(raw, g, y, nodes, seed):
    """Fit on disjoint 80%; compare same-source versus across-source class-stable rebags."""
    i, j = train_test_split(np.arange(len(g)), test_size=.2, random_state=seed, stratify=g * 2 + y)
    edges = rank_edges(raw[i])
    shape = tuple(len(x) + 2 for x in edges)
    b = bin_rows(raw, edges)
    bank, _ = fit_bank(b[i], g[i], y[i], shape, nodes)
    out = []
    for target in np.unique(g):
        h0, h1 = (histogram(b[j][(g[j] == target) & (y[j] == c)], shape) for c in (0, 1))
        for pi in (.10, .20, .35):
            h = (1 - pi) * h0 + pi * h1
            for arm, (paired, _, _) in zip(('independent', 'copula'), target_rates(bank, h, False)):
                for source, (p, nll, _) in enumerate(paired):
                    out.append(dict(source=source, target_source=int(target), same_source=source == target,
                                    truth=pi, arm=arm, estimate=p, abs_error=abs(p - pi), nll=nll))
    return out


def count_metrics(y, p, parts):
    row = metrics(y, p, parts, 20, probability=False)
    detail = row.pop('partitions')
    for k in ('rounded_mae', 'mae6', 'mae14'):
        row[k] = np.mean([v[k] for v in detail])
    row['estimated_count_float'] = p.sum()
    row['actual_count'] = int(y.sum())
    return row


def run():
    guard()
    started = perf_counter()
    OUT.mkdir(parents=True, exist_ok=False)
    screen, v7, frozen, views, ebm = [json.loads(p.read_text()) for p in CONFIGS]
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    seed = frozen['seed']
    old = pd.read_csv(CHAMPION).query("method == 'ebm_cap'").set_index(['protocol', 'month'])
    pd.concat([pd.read_csv(PRIOR).assign(archive='compact'), pd.read_csv(GM_AUDIT).assign(archive='audit')],
              ignore_index=True).to_csv(OUT / 'archived_gmnet.csv', index=False)
    nodes = ndtri(qmc.Sobol(len(FEATURES), scramble=True, seed=seed).random_base2(SOBOL_POWER))
    pd.DataFrame(synthetic(nodes)).to_csv(OUT / 'synthetic.csv', index=False)
    frame, fields = load(Path('datos'))
    assert set(frame[DATE].dt.strftime('%Y-%m')) == {'2025-05', '2025-06', '2025-07', '2025-08'}
    rows, likelihood, controls, correlations, seen = [], [], [], [], []

    for protocol in ('rolling', 'embargo'):
        for month, i, j in splits(frame[DATE], protocol):
            guard()
            tick = perf_counter()
            seen.append((protocol, month))
            key = dict(protocol=protocol, month=month)
            train, val = frame.loc[i], frame.loc[j]
            out_y = val[Y].to_numpy()
            g, sources = pd.factorize(train[DATE].dt.strftime('%Y-%m'), sort=True)
            y = train[Y].to_numpy()
            raw = train[list(FEATURES)].to_numpy()
            edges = rank_edges(raw)
            shape = tuple(len(x) + 2 for x in edges)
            b = bin_rows(raw, edges)
            guard()
            bank, corr = fit_bank(b, g, y, shape, nodes)
            for source, per_class in zip(sources, corr):
                for c, cor in enumerate(per_class):
                    for a in range(len(FEATURES)):
                        for z in range(a):
                            correlations.append(key | dict(source=source, label=c, i=FEATURES[a], j=FEATURES[z],
                                                           correlation=cor[a, z]))
            guard()
            controls.extend(key | row | dict(source_month=sources[row['source']],
                                             target_source_month=sources[row['target_source']])
                            for row in app_controls(raw, g, y, nodes, seed))
            guard()
            model = fit(train, fields, v7, views['views'], ebm | {'threads': 1}, seed)

            def predict(x, diagnose):
                h = histogram(bin_rows(x[list(FEATURES)].to_numpy(), edges), shape)
                fit_rate = target_rates(bank, h, diagnose)
                base, di = infer(model, x, screen)
                p = base['ebm_cap']
                w, a = di['quality'], di['anchor']
                composition = expit(model['ebm'].decision_function(np.column_stack(matrix(model['d'], x)))) if w else p
                clip = lambda d: np.clip(d, -screen['cap'], screen['cap'])
                pred = {'ebm_cap': p, 'ebm_anchor': base['ebm']}
                raw_rates = {}
                for idx, (name, (paired, pooled, free)) in enumerate(zip(('independent', 'copula'), fit_rate)):
                    med = float(np.median(paired[:, 0]))
                    raw_rates[name] = med
                    pred[f'{name}_source_median'] = reconcile(composition, med, w)
                    pred[f'{name}_equal_source'] = reconcile(composition, pooled[0], w)
                    pred[f'{name}_cap'] = reconcile(composition, a + w * clip(screen['weight'] * (med - a)), w)
                    if not diagnose:
                        continue
                    pred[f'{name}_free_source'] = reconcile(composition, free['rate'], w)
                    f0, f1 = bank[idx].mean(axis=0)
                    source_nll_at_median = -h @ np.log((1 - med) * f0 + med * f1)
                    for src, (rate, nll, curvature) in zip(sources, paired):
                        likelihood.append(key | dict(arm=name, estimator='per_source', source=src,
                                                     rate=rate, nll=nll, curvature=curvature,
                                                     anchor=a, quality=w))
                    likelihood.extend([key | dict(arm=name, estimator='equal_source', rate=pooled[0],
                                                  nll=pooled[1], curvature=pooled[2], anchor=a, quality=w),
                                       key | dict(arm=name, estimator='equal_source_at_source_median', rate=med,
                                                  nll=source_nll_at_median, anchor=a, quality=w),
                                       key | dict(arm=name, estimator='free_source', anchor=a, quality=w, **free)])
                offset = (p.mean() - a) / w if w else 0.
                incremental = screen['weight'] * (raw_rates['copula'] - raw_rates['independent'])
                pred['champion_plus_dependence_cap'] = reconcile(composition, a + w * clip(offset + incremental), w)
                return pred

            val_x = val.drop(columns=Y)
            observed = predict(val_x, True)
            parts = list(partitions(len(out_y), 20, frozen['partition_seeds']))

            def record(scenario, truth, pred):
                for arm, p in pred.items():
                    rows.append(key | dict(scenario=scenario, method=arm, **count_metrics(truth, p, parts)))

            record('observed', out_y, observed)
            replay = rows[-len(observed)]
            assert replay['method'] == 'ebm_cap'
            for k in ('rate', 'actual_rate', 'mae'):
                np.testing.assert_allclose(replay[k], old.loc[protocol, month][k], rtol=0, atol=1e-8)
            if protocol == 'rolling':
                for kind, x, truth, _, _ in stress_cases(val, out_y, observed['ebm_cap'], fields, seed):
                    if kind in ('covariate_mix', 'mask6_exact', 'low_demand', 'shock_intercept'):
                        pred = (predict(x.drop(columns=Y), False) if kind in ('covariate_mix', 'mask6_exact')
                                else {k: p for k, p in observed.items() if not k.endswith('free_source')})
                        record(kind, truth, pred)

            for n, r in [('fold_metrics', rows), ('likelihood', likelihood), ('app_controls', controls),
                         ('correlations', correlations)]:
                pd.DataFrame(r).to_csv(OUT / f'{n}.csv', index=False)
            print(protocol, month, round(perf_counter() - tick, 2), flush=True)

    assert seen == FOLDS
    df = pd.DataFrame(rows)
    summary = []
    observed = df.query("scenario == 'observed'")
    for reg, block in [('rolling', observed.query("protocol == 'rolling'")),
                       ('embargo', observed.query("protocol == 'embargo'")),
                       ('normal', observed.query("protocol == 'rolling' and month != '2025-07'")),
                       ('july', observed.query("protocol == 'rolling' and month == '2025-07'"))]:
        summary.append(block.groupby('method')[['mae', 'rounded_mae', 'mae14', 'abs_count_error']].mean()
                       .reset_index().assign(regime=reg))
    pd.concat(summary).to_csv(OUT / 'summary.csv', index=False)
    stress = df.query("scenario != 'observed'").pivot(index=['protocol', 'month', 'scenario'], columns='method', values='mae')
    stress.subtract(stress['ebm_cap'], axis=0).to_csv(OUT / 'stress_delta.csv')
    inputs = [*CONFIGS, Path(__file__), CHAMPION, PRIOR, GM_AUDIT,
              Path('datos/entrenamiento.csv'), Path('datos/diccionario.xlsx'),
              Path('src/tadq/research/final_portfolio.py'), *OUT.glob('*.csv')]
    manifest = dict(folds=FOLDS, features=FEATURES, threads=1, cap=screen['cap'], weight=screen['weight'],
                    profile_slack=PROFILE_SLACK, sobol_power=SOBOL_POWER, shrink=SHRINK,
                    independent_mass=INDEPENDENT_MASS, end_lima=datetime.now(LIMA).isoformat(),
                    seconds=perf_counter() - started, hashes={p.as_posix(): sha(p) for p in inputs})
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    with threadpool_limits(limits=1):
        run()
