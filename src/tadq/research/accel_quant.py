"""Binary quantification on scores from matched, independently held-out sources."""

from time import perf_counter
import warnings

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from scipy.signal import fftconvolve
from scipy.special import expit, logit
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.mixture import GaussianMixture
from sklearn.model_selection import StratifiedKFold

from tadq.data import CATS, DATE, RESERVED, Y
from tadq.delivery import design
from tadq.evaluation import aggregate, partitions, reconcile
from tadq.models import prepare


METHODS = {
    'B01_kdey_ml': 'kdey', 'B02_kdey_hd': 'kdey', 'B03_kdey_cs': 'kdey',
    'B04_friedman': 'adjusted_count', 'B05_median_sweep': 'adjusted_count',
    'B06_tsmax': 'adjusted_count', 'B07_joint_rff': 'kernel',
    'B08_gmm_ml': 'gmm', 'B09_ot_w1': 'ot',
}


class UndefinedEstimate(Exception):
    """Expected data/numerical limitation, recoverable by the documented fallback."""


def bounded_minimum(loss):
    result = minimize_scalar(loss, bounds=(0, 1), method='bounded', options={'xatol': 1e-8})
    if not result.success or not np.isfinite(result.fun):
        raise UndefinedEstimate('optimizer_failed')
    return min((0., 1., float(result.x)), key=loss)


def ml(f0, f1):
    return bounded_minimum(lambda p: -np.log((1-p)*f0 + p*f1).mean())


def kde_inputs(a, b, target, cfg):
    # Linear binning on a padded grid, then convolution with a Gaussian sampled at grid offsets.
    n = cfg['kde_intervals_per_unit']
    h = cfg['kde_bandwidth']
    pad = int(np.ceil(8*h*n)) + 1
    size = n + 2*pad + 1
    grid = (np.arange(size) - pad)/n
    offsets = np.arange(-pad, pad+1)/n
    kernel = np.exp(-0.5*(offsets/h)**2)
    kernel /= kernel.sum()/n

    def density(scores):
        bins = scores*n + pad
        left = np.floor(bins).astype(int)
        frac = bins - left
        mass = np.bincount(left, 1-frac, size) + np.bincount(left+1, frac, size)
        return np.maximum(fftconvolve(mass/len(scores), kernel, mode='same'), 1e-15)

    f0, f1, q = map(density, (a, b, target))
    if np.linalg.norm(f1-f0)/np.sqrt(n) < cfg['separation_floor']:
        raise UndefinedEstimate('indistinguishable_kdes')
    return grid, f0, f1, q


def kde_cs(f0, f1, q):
    # One stationary point at most: derivative of cos(angle(q, f0+p*d)).
    d = f1-f0
    a, b, c = f0@f0, f0@d, d@d
    u, v = q@f0, q@d
    denom = v*b - u*c
    candidates = [0., 1.]
    if denom:
        candidates.append(float(np.clip((u*b-v*a)/denom, 0, 1)))
    return max(candidates, key=lambda p: (u+p*v)/np.sqrt(a+2*p*b+p*p*c))


def friedman(a, b, target, prior, gap):
    def moments(x):
        return np.array([(x < prior).mean(), (x > prior).mean()])

    mu0, mu1, q = map(moments, (a, b, target))
    d = mu1-mu0
    if np.max(abs(d)) < gap:
        raise UndefinedEstimate('weak_friedman_separation')
    return (q-mu0)@d/(d@d)


def sweep_inputs(a, b, target):
    thresholds = np.union1d(a, b)
    # >= is applied consistently to all three samples, including tied scores.
    return [1 - np.searchsorted(np.sort(x), thresholds)/len(x) for x in (a, b, target)]


def median_sweep(fpr, tpr, q, gap):
    delta = tpr-fpr
    keep = delta > gap
    if not keep.any():
        raise UndefinedEstimate('no_sweep_threshold_above_gap')
    return np.median(np.clip((q[keep]-fpr[keep])/delta[keep], 0, 1))


def tsmax(fpr, tpr, q, gap):
    delta = tpr-fpr
    j = np.argmax(delta)
    if delta[j] < gap:
        raise UndefinedEstimate('weak_tsmax_separation')
    return (q[j]-fpr[j])/delta[j]


def joint_rff(x0, x1, xt, cfg):
    # Concatenate across bands: average of three joint Gaussian kernels, not marginal matching.
    rng = np.random.default_rng(cfg['seed'])
    n = cfg['rff_components']
    w0 = rng.normal(size=(xt.shape[1], n))/np.sqrt(xt.shape[1])
    phase = rng.uniform(0, 2*np.pi, n)

    def embedding(x):
        out = []
        for bandwidth in cfg['rff_bandwidths']:
            total = np.zeros(n)
            w = w0/bandwidth
            for i in range(0, len(x), cfg['rff_batch']):
                total += np.cos(x[i:i+cfg['rff_batch']]@w + phase).sum(axis=0)
            out.append(total/len(x))
        return np.concatenate(out)*np.sqrt(2/(n*len(out)))

    mu0, mu1, q = map(embedding, (x0, x1, xt))
    d = mu1-mu0
    if np.linalg.norm(d) < cfg['separation_floor']:
        raise UndefinedEstimate('indistinguishable_rff_means')
    return (q-mu0)@d/(d@d)


def gmm_ml(a, b, target, cfg):
    logs = []
    target = logit(np.clip(target, 1e-12, 1-1e-12))[:, None]
    for scores in (a, b):
        model = GaussianMixture(n_components=cfg['gmm_components'], random_state=cfg['seed'],
                                max_iter=cfg['gmm_max_iter'], reg_covar=cfg['gmm_reg_covar'])
        if np.unique(scores).size < model.n_components:
            raise UndefinedEstimate('too_few_distinct_gmm_scores')
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', ConvergenceWarning)
            model.fit(logit(np.clip(scores, 1e-12, 1-1e-12))[:, None])
        if not model.converged_:
            raise UndefinedEstimate('gmm_nonconvergence')
        logs.append(model.score_samples(target))
    l0, l1 = logs
    if np.max(abs(l1-l0)) < cfg['separation_floor']:
        raise UndefinedEstimate('indistinguishable_gmms')
    # Common per-row factor drops out of the likelihood optimand.
    m = np.maximum(l0, l1)
    return ml(np.exp(np.maximum(l0-m, -700)), np.exp(np.maximum(l1-m, -700)))


def ot_w1(a, b, target, floor):
    """Exact one-dimensional OT on empirical scores, with no histogram or Sinkhorn."""
    grid = np.unique(np.concatenate((a, b, target)))
    f0, f1, q = [np.searchsorted(np.sort(x), grid[:-1], side='right')/len(x)
                 for x in (a, b, target)]
    delta = f1-f0
    weight = np.diff(grid)*abs(delta)
    if weight.sum() < floor:
        raise UndefinedEstimate('indistinguishable_ot_cdfs')
    keep = weight > 0
    ratios = (q[keep]-f0[keep])/delta[keep]
    order = np.argsort(ratios)
    cumulative = np.cumsum(weight[keep][order])
    return ratios[order[np.searchsorted(cumulative, cumulative[-1]/2)]]


def estimates(source, y, target, joint_source, joint_target, prior, cfg, run):
    """Estimate from one score pair; target labels cannot enter this interface."""
    a, b = source[y == 0], source[y == 1]
    k = run('shared_kde_grid', lambda: kde_inputs(a, b, target, cfg))

    def kde_ml():
        grid, f0, f1, _ = k
        return ml(np.interp(target, grid, f0), np.interp(target, grid, f1))

    def kde_hd():
        _, f0, f1, q = k
        return bounded_minimum(lambda p: np.square(np.sqrt((1-p)*f0 + p*f1)-np.sqrt(q)).sum())

    def kde_cs_run():
        _, f0, f1, q = k
        return kde_cs(f0, f1, q)

    sweep = run('shared_sweep', lambda: sweep_inputs(a, b, target))
    results = {}
    for method, fn in zip(METHODS, (
        kde_ml, kde_hd, kde_cs_run,
        lambda: friedman(a, b, target, prior, cfg['threshold_gap']),
        lambda: median_sweep(*sweep, cfg['sweep_gap']),
        lambda: tsmax(*sweep, cfg['threshold_gap']),
        lambda: joint_rff(joint_source[y == 0], joint_source[y == 1], joint_target, cfg),
        lambda: gmm_ml(a, b, target, cfg),
        lambda: ot_w1(a, b, target, cfg['separation_floor']),
    ), strict=True):
        results[method] = k if method.startswith(('B01', 'B02', 'B03')) and isinstance(k, str) else run(method, fn)
    return results


def fold_estimates(train, target, fields, cfg):
    """Three independent-within-pair holdouts; aggregate only after quantification."""
    if set(fields) & RESERVED or not set(cfg['joint_columns']) <= set(fields) - set(CATS):
        raise ValueError('Invalid predictor fields')
    y = train[Y].to_numpy()
    strata = 2*pd.factorize(train[DATE], sort=True)[0] + y.astype(int)
    cv = StratifiedKFold(n_splits=cfg['crossfit'], shuffle=True, random_state=cfg['seed'])
    fit_x, target_x = (prepare(f[list(fields)], CATS, 'logistic') for f in (train, target))
    timings = []
    results = []
    target_scores = []

    for j, (fit, holdout) in enumerate(cv.split(fit_x, strata), 1):
        def run(method, fn):
            start = perf_counter()
            try:
                return fn()
            except UndefinedEstimate as exc:
                return str(exc)
            finally:
                timings.append(dict(stage=method, inner_fold=j, seconds=perf_counter()-start))

        def scorer():
            prep = design(fields)
            x = prep.fit_transform(fit_x.iloc[fit])
            clf = LogisticRegression(C=cfg['logistic_C'], max_iter=cfg['logistic_max_iter'])
            with warnings.catch_warnings():
                warnings.simplefilter('error', ConvergenceWarning)
                try:
                    clf.fit(x, y[fit])
                except ConvergenceWarning:
                    raise UndefinedEstimate('logistic_nonconvergence') from None
            zfit = clf.decision_function(x)
            center, scale = zfit.mean(), max(zfit.std(), 1e-8)
            names = list(prep.get_feature_names_out())
            indices = [names.index('num__'+col) for col in cfg['joint_columns']]
            indices += [names.index('num__missingindicator_'+col) for col in cfg['joint_columns']
                        if 'num__missingindicator_'+col in names]

            def transform(frame):
                zmat = prep.transform(frame)
                z = clf.decision_function(zmat)
                covariates = zmat[:, indices]
                if hasattr(covariates, 'toarray'):
                    covariates = covariates.toarray()
                joint = np.column_stack(((z-center)/scale, covariates))
                return expit(z), np.clip(joint, -5, 5)

            return *transform(fit_x.iloc[holdout]), *transform(target_x)

        pair = run('scorer', scorer)
        if isinstance(pair, str):
            results.append({method: pair for method in METHODS})
            continue
        source, joint_source, te, joint_target = pair
        target_scores.append(te)
        results.append(estimates(source, y[holdout], te, joint_source, joint_target, float(y[fit].mean()), cfg, run))

    return results, target_scores, timings


def combine_rates(entries, cfg, historical):
    valid = [float(v) for v in entries if not isinstance(v, str) and np.isfinite(v)]
    reasons = [v if isinstance(v, str) else 'nonfinite' for v in entries
               if isinstance(v, str) or not np.isfinite(v)]
    rate = float(np.median(np.clip(valid, 0, 1))) if len(valid) >= cfg['min_valid'] else historical
    status = 'historical_median' if len(valid) < cfg['min_valid'] else 'partial' if reasons else 'none'
    return rate, status, reasons, sum(v <= 0 or v >= 1 for v in valid)


def evaluate(train, validation, fields, cfg, frozen):
    started = perf_counter()
    inner, target_scores, timings = fold_estimates(train, validation[list(fields)], fields, cfg)
    hist = float(train.groupby(DATE)[Y].mean().median())
    common = np.mean(target_scores, axis=0) if target_scores else np.full(len(validation), hist)
    rates = {method: combine_rates([r[method] for r in inner], cfg, hist) for method in METHODS}
    # Evaluation only: target labels cannot affect scores or inferred rates.
    y = validation[Y].to_numpy()
    actual = float(y.mean())
    k = frozen['competition']['lots']
    lots = [l for _, l, _ in partitions(len(y), k, frozen['partition_seeds'])]
    actual_counts = np.stack([aggregate(y, l, k) for l in lots])

    def mae(p):
        return float(np.abs(np.stack([aggregate(p, l, k) for l in lots])-actual_counts).mean())

    oracle = mae(reconcile(common, actual, 1))
    rows, diagnostics = [], []
    for method, (rate, status, reasons, boundaries) in rates.items():
        rows.append(dict(method=method, family=METHODS[method], mae=mae(reconcile(common, rate, 1)),
                         rate=rate, actual_rate=actual, oracle_mae=oracle))
        diagnostics.append(dict(method=method, fallback=status, valid_inner=len(inner)-len(reasons),
                                boundary_inner=boundaries, reasons=';'.join(sorted(reasons))))
    for method, prob, oracle_mae in (
        ('median_uniform', np.full(len(y), hist), mae(np.full(len(y), actual))),
        ('median_reconciled', reconcile(common, hist, 1), oracle), ('pcc_crossfit', common, oracle),
    ):
        rows.append(dict(method=method, family='baseline', mae=mae(prob), rate=float(prob.mean()),
                         actual_rate=actual, oracle_mae=oracle_mae))
    timings.append(dict(stage='fold_total', inner_fold=0, seconds=perf_counter()-started))
    return dict(rows=rows, diagnostics=diagnostics, timings=timings, n_source=len(train), n_target=len(y),
                source_months=sorted(train[DATE].dt.strftime('%Y-%m').unique().tolist()))
