"""Weighted-prototype JCPOT solver (binary classes), with no experiment I/O."""

from dataclasses import dataclass

import numpy as np
from scipy.special import logsumexp
from sklearn.cluster import MiniBatchKMeans


@dataclass(frozen=True)
class Solution:
    proportions: np.ndarray
    couplings: tuple[np.ndarray, ...]
    iterations: int
    row_l1: float
    column_l1: float
    converged: bool


def cluster(x, k, seed):
    return MiniBatchKMeans(n_clusters=min(k, len(np.unique(x, axis=0))),
                           batch_size=2048, n_init=3, random_state=seed).fit(x)


def source_atoms(x, labels, k, seed):
    """Compress each class separately; each occupied cell keeps its empirical mass."""
    centers, classes, conditional = [], [], []
    for c in (0, 1):
        xs = x[labels == c]
        if not len(xs):
            raise ValueError('Each source must contain both classes')
        model = cluster(xs, k, seed)
        counts = np.bincount(model.predict(xs), minlength=model.n_clusters)
        keep = counts > 0
        centers.extend(model.cluster_centers_[keep])
        conditional.extend(counts[keep] / len(xs))
        classes.extend([c] * int(keep.sum()))
    return np.array(centers), np.array(classes), np.array(conditional)


def solve(costs, classes, conditional, target, epsilon, *, max_iter=3000, tol=1e-8):
    """Minimize mean entropic OT cost with row marginals q[i]*h[class[i]].

    Alternate log-domain KL projections onto fixed target columns and shared
    class proportions. For weighted atoms the *exact* row projection uses
    h[c] ∝ exp(mean_source sum_{i in c} q[i] log(row[i]/q[i])).
    """
    target = np.asarray(target, float)
    if (not costs or len(costs) != len(classes) or len(costs) != len(conditional)
            or target.ndim != 1 or not len(target) or not np.all(target > 0)
            or not np.isclose(target.sum(), 1) or not np.isfinite(epsilon) or epsilon <= 0
            or max_iter < 1 or not np.isfinite(tol) or tol <= 0):
        raise ValueError('Invalid transport parameters')
    kernels, indices, log_q, qs = [], [], [], []
    for cost, label, q in zip(costs, classes, conditional):
        cost, label, q = np.asarray(cost, float), np.asarray(label), np.asarray(q, float)
        if (label.ndim != 1 or q.shape != label.shape or cost.shape != (len(label), len(target))
                or not np.isfinite(cost).all() or not np.all(cost >= 0)
                or not np.all(q > 0) or set(label) != {0, 1}
                or not np.allclose(np.bincount(label, weights=q), 1)):
            raise ValueError('Invalid source prototypes or class-conditional masses')
        kernels.append(-cost / epsilon)
        indices.append(label)
        log_q.append(np.log(q))
        qs.append(q)

    log_target = np.log(target)
    log_u = [np.zeros_like(q) for q in qs]
    for iteration in range(1, max_iter + 1):
        log_v = [log_target - logsumexp(k + u[:, None], axis=0) for k, u in zip(kernels, log_u)]
        log_kv = [logsumexp(k + v, axis=1) for k, v in zip(kernels, log_v)]
        log_rows = [u + kv for u, kv in zip(log_u, log_kv)]
        log_h = np.mean([np.bincount(c, weights=q * (r - lq), minlength=2)
                         for c, q, r, lq in zip(indices, qs, log_rows, log_q)], axis=0)
        log_h -= logsumexp(log_h)
        log_u = [lq + log_h[c] - kv for lq, c, kv in zip(log_q, indices, log_kv)]
        column_l1 = max(float(np.abs(np.exp(v + logsumexp(k + u[:, None], axis=0)) - target).sum())
                        for k, u, v in zip(kernels, log_u, log_v))
        if column_l1 <= tol:
            break
    h = np.exp(log_h)
    plans = tuple(np.exp(k + u[:, None] + v) for k, u, v in zip(kernels, log_u, log_v))
    row_l1 = max(float(np.abs(p.sum(axis=1) - q * h[c]).sum())
                 for p, q, c in zip(plans, qs, indices))
    return Solution(h, plans, iteration, row_l1, column_l1, max(row_l1, column_l1) <= tol)
