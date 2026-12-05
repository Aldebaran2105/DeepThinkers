"""Exact population-moment controls, independent of the historical folds."""
import numpy as np

from tadq.research.final_convex import sensitivity, variants


def worlds():
    n = np.array([[0., 0.], [0., 0.], [0., 0.]])
    p = n + [1., 0.]
    yield 'label_shift', n, p, np.array([.28, 0.]), .28
    d = np.array([[0., 0.], [0., .3], [0., -.3]])
    yield 'orthogonal_source_mix', n+d, p+d, np.array([.28, .14]), .28
    outlier = np.array([[0., 0.], [0., 0.], [.6, 0.]])
    yield 'corrupted_negative_source', outlier, p, np.array([.28, 0.]), .28
    # Same observable moments with either (1-.25)*(.20)+.25 or (1-.40)*0+.40.
    aliased = np.array([[0., 0.], [.2, 0.], [.1, 0.]])
    yield 'alias_low_prevalence', aliased, p, np.array([.4, 0.]), .25
    yield 'alias_high_prevalence', aliased, p, np.array([.4, 0.]), .40
    # A target-only negative shift parallel to separation is invisible to the residual.
    yield 'unseen_parallel_drift', n, p, np.array([.352, 0.]), .28


def synthetic_controls():
    rows = []
    for name, n, p, t, truth in worlds():
        band = next(sensitivity(n, p, t))
        for method, rate, fit in variants(n, p, t):
            rows.append(dict(world=name, method=method, rate=rate, actual_rate=truth,
                             abs_error=abs(rate-truth), residual_l2=None if fit is None else fit.residual_l2,
                             hull_lower=band['lower'], hull_upper=band['upper'],
                             hull_covers_truth=band['lower']-1e-9 <= truth <= band['upper']+1e-9))
    return rows
