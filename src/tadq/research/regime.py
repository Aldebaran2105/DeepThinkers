"""Exploratory shared slopes and prior-shift diagnostics for T002."""
import numpy as np
from scipy.optimize import minimize, minimize_scalar, brentq
from scipy.special import expit, logit
from sklearn.linear_model import LogisticRegression

from .mixture import compatible_prevalence


def logits(p):
    return logit(np.clip(p, 1e-9, 1 - 1e-9))


def fit_shared(x, y, groups, c=1., max_iter=800):
    """L2 on shared coefficients only; separate unpenalized monthly intercepts."""
    groups = np.asarray(groups, dtype=int)
    k = groups.max() + 1
    n = np.bincount(groups)
    pos = np.bincount(groups, weights=y, minlength=k)
    if len(n) != k or ((pos == 0) | (pos == n)).any():
        raise ValueError('Cada mes debe contener ambas clases')
    init = np.r_[np.zeros(x.shape[1]), logits(pos / n)]

    def objective(theta):
        beta, offsets = theta[:-k], theta[-k:]
        z = x @ beta + offsets[groups]
        residual = expit(z) - y
        loss = (np.logaddexp(0, z) - y * z).sum() + np.dot(beta, beta) / (2 * c)
        return loss / len(y), np.r_[x.T @ residual + beta / c,
                                     np.bincount(groups, weights=residual, minlength=k)] / len(y)

    def hessp(theta, vector):
        p = expit(x @ theta[:-k] + theta[-k:][groups])
        w = p * (1 - p) * (x @ vector[:-k] + vector[-k:][groups])
        return np.r_[x.T @ w + vector[:-k] / c,
                     np.bincount(groups, weights=w, minlength=k)] / len(y)

    fit = minimize(objective, init, jac=True, hessp=hessp, method='trust-ncg',
                   options={'maxiter': max_iter, 'gtol': 1e-8})
    if (not np.isfinite(fit.x).all() or
            np.max(np.abs(objective(fit.x)[1])) > 1e-7):
        raise RuntimeError(f'Logística por mes no convergió: {fit.message}')
    return fit.x[:-k], fit.x[-k:]


def calibration(p, y):
    # These coefficients use the labels being described. Never used in predictions.
    m = LogisticRegression(penalty=None, solver='lbfgs', max_iter=500, tol=1e-9)
    m.fit(logits(p)[:, None], y)
    return float(m.intercept_[0]), float(m.coef_[0, 0])


def change(p, q, form):
    if form == 'additive':
        return q - p
    if form == 'multiplicative':
        return np.log(q / p)
    if form == 'logistic':
        return logits(q) - logits(p)
    raise ValueError(form)


def common_factor_comparison(ref, target, weights):
    """Leave one segment out; contemporaneous labels from the other segments.

    This tests restriction across segments, not ex-ante forecasting.
    """
    ref, target, weights = map(np.asarray, (ref, target, weights))
    result = {}
    for form in ('additive', 'multiplicative', 'logistic'):
        def shifted(values, t):
            if form == 'additive':
                return np.clip(values + t, 0, 1)
            if form == 'multiplicative':
                return np.clip(values * np.exp(t), 0, 1)
            return expit(logits(values) + t)

        def estimate(mask):
            def loss(t):
                return np.average((shifted(ref[mask], t) - target[mask]) ** 2, weights=weights[mask])
            def score(t):
                return float(np.average(shifted(ref[mask], t) - target[mask], weights=weights[mask]))
            # Match the contemporaneous rate on other segments (identical objective across links).
            bounds = (-1, 1) if form == 'additive' else (-20, 20)
            if score(bounds[0]) * score(bounds[1]) > 0:
                return minimize_scalar(loss, bounds=bounds, method='bounded').x
            return brentq(score, *bounds)

        ix = np.arange(len(ref))
        predicted = [float(shifted(ref[i], estimate(ix != i))) for i in ix]
        result[form] = dict(parameter=float(estimate(np.ones(len(ix), bool))),
                            loso_rmse=float(np.sqrt(np.average((predicted-target)**2, weights=weights))),
                            loso_mae=float(np.average(abs(predicted-target), weights=weights)),
                            loso_predictions=predicted)
    return result


def quantifiers(ref, y, target, edges, tolerances, domains):
    """All arrays must be scored out of sample with one common model."""
    prior = float(y.mean())
    if not 0 < prior < 1:
        raise ValueError('Referencia sin ambas clases')

    def hist(p):
        h = np.histogram(p, edges)[0].astype(float)
        return h / h.sum()

    h0, h1, ht = hist(ref[y == 0]), hist(ref[y == 1]), hist(target)
    gap = float(ref[y == 1].mean() - ref[y == 0].mean())
    raw_pacc = float((target.mean() - ref[y == 0].mean()) / gap) if abs(gap) > 1e-6 else None
    # Iterative prior correction (Saerens); needs calibrated source posteriors.
    r = prior
    z = logits(target) - logit(prior)
    for i in range(5000):
        nxt = float(expit(z + logits(r)).mean())
        if abs(nxt - r) < 1e-9:
            break
        r = nxt

    def hellinger(pi):
        return float(np.square(np.sqrt(ht) - np.sqrt((1 - pi) * h0 + pi * h1)).sum() / 2)

    opt = minimize_scalar(hellinger, bounds=(0, 1), method='bounded')
    hdy = min((0., float(opt.x), 1.), key=hellinger)
    hs, classes = [], []
    for d in np.unique(domains):
        for c in [0, 1]:
            use = (domains == d) & (y == c)
            if use.any():
                hs.append(hist(ref[use]))
                classes.append(c)
    lp = {str(t): compatible_prevalence(hs, classes, ht, t) for t in tolerances}
    return dict(pacc=float(np.clip(raw_pacc, 0, 1)) if raw_pacc is not None else None,
                pacc_unclipped=raw_pacc, pacc_gap=gap, em=nxt, em_iterations=i+1,
                em_converged=i < 4999, hdy=hdy, hdy_h2=hellinger(hdy), lp=lp)
