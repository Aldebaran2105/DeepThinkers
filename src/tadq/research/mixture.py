"""Exploratory score-mixture identification; not part of the frozen benchmark."""
import numpy as np
from scipy.optimize import linprog


def compatible_prevalence(histograms, classes, target, tolerance):
    """L1 projection and prevalence range within `tolerance` of optimal L1.

    Histogram rows must be from class/period groups scored by the same model,
    out of sample. Tolerance is an absolute L1 budget, not a confidence level.
    """
    h = np.asarray(histograms, dtype=float)
    c = np.asarray(classes, dtype=float)
    q = np.asarray(target, dtype=float)
    if (h.ndim != 2 or q.ndim != 1 or h.shape != (c.size, q.size) or c.ndim != 1 or
            set(c) != {0, 1} or not np.isfinite(tolerance) or tolerance < 0 or
            not np.isfinite(h).all() or not np.isfinite(q).all() or
            (h < 0).any() or (q < 0).any() or not np.allclose(h.sum(axis=1), 1) or
            not np.isclose(q.sum(), 1)):
        raise ValueError('Histograma, clases o tolerancia inválidos')
    n, b = h.shape
    hy = np.vstack((np.c_[h.T, -np.eye(b)], np.c_[-h.T, -np.eye(b)]))
    rhs = np.r_[q, -q]
    eq = np.r_[np.ones(n), np.zeros(b)][None, :]
    slack = np.r_[np.zeros(n), np.ones(b)]
    objective = np.r_[c, np.zeros(b)]

    def solve(obj, a, ub):
        fit = linprog(obj, A_ub=a, b_ub=ub, A_eq=eq, b_eq=[1], method='highs')
        if not fit.success:
            raise RuntimeError(f'LP sin solución: estado {fit.status}')
        return fit.fun

    best = solve(slack, hy, rhs)
    a, ub = np.vstack((hy, slack)), np.r_[rhs, best + tolerance]
    low = float(np.clip(solve(objective, a, ub), 0, 1))
    high = float(np.clip(-solve(-objective, a, ub), 0, 1))
    return dict(l1_error=float(best), low=low, high=high, midpoint=(low + high) / 2)
