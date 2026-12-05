"""Analytic binary quantification and finite-population composition tools."""
import numpy as np


def project_mixture(f0, f1, target):
    """Euclidean moment matching; caller chooses scaling/embedding."""
    delta, displacement = f1-f0, target-f0
    separation = np.linalg.norm(delta)
    raw = float(displacement @ delta / separation**2) if separation > 1e-10 else None
    rate = float(np.clip(raw, 0, 1)) if raw is not None else None
    return dict(rate=rate, raw=raw, separation=float(separation),
                orthogonal=float(np.linalg.norm(displacement-raw*delta)) if raw is not None else None)


def contamination_interval(f0, f1, target, eps):
    """Exact histogram feasibility h=(1-eps)[(1-r)f0+r f1]+eps*g.

    r is the clean mixture fraction, not the full target prevalence. The latter
    can lie anywhere from (1-eps)r to (1-eps)r+eps.
    """
    if not 0 <= eps < 1:
        raise ValueError('eps must belong to [0,1)')
    delta, upper = f1-f0, target/(1-eps)-f0
    pos, neg = delta > 1e-12, delta < -1e-12
    if np.any(upper[~(pos | neg)] < -1e-12):
        return None
    lo = max(0., np.max(upper[neg]/delta[neg], initial=-np.inf))
    hi = min(1., np.min(upper[pos]/delta[pos], initial=np.inf))
    return [float(lo), float(max(lo, hi))] if lo <= hi+1e-12 else None


def minimum_contamination(views, rate):
    """Necessary contamination for all marginal constraints at fixed clean rate."""
    values = []
    for f0, f1, h in views:
        m = (1-rate)*f0+rate*f1
        mask = m > 0
        values.append(float(np.clip(1-np.min(h[mask]/m[mask]), 0, 1)))
    return max(values)


def centered_ridge(x, y, g, penalty):
    """Ridge on centered probability residuals, one free mean per training month."""
    xc, yc = x.copy(), y.astype(float).copy()
    for month in np.unique(g):
        mask = g == month
        xc[mask] -= xc[mask].mean(axis=0)
        yc[mask] -= yc[mask].mean()
    gram = xc.T @ xc / len(y)
    return np.linalg.solve(gram + penalty*np.eye(x.shape[1]), xc.T @ yc / len(y))
