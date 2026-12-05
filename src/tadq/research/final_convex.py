"""A/D: convex matching of class-by-month masses; no target labels in estimation."""
from dataclasses import dataclass
from itertools import combinations

import numpy as np
from scipy.linalg import helmert

from tadq.research.multisource import hull_profile


PENALTIES = (0., .01, .1, 1., 10.)
MAIN_PENALTY = .1
NEGATIVE_CLIP = .25
PROFILE_TOLERANCE = .02


@dataclass(frozen=True)
class Fit:
    negative_mass: np.ndarray
    positive_mass: np.ndarray
    residual_l2: float
    objective: float

    @property
    def rate(self):
        return float(np.clip(self.positive_mass.sum(), 0, 1))


def separation(negative, positive):
    return float(np.linalg.norm(positive.mean(axis=0) - negative.mean(axis=0)))


def robust_negative(negative, positive, clip=NEGATIVE_CLIP):
    """Radially winsorize negative centroids around their medoid, never positives.

    Do not adjudicate with fewer than three sources. Average tied medoids.
    """
    if len(negative) < 3:
        return negative.copy()
    distances = np.linalg.norm(negative[:, None] - negative[None, :], axis=2).sum(axis=1)
    center = negative[np.isclose(distances, distances.min(), rtol=1e-10, atol=1e-12)].mean(axis=0)
    delta = negative - center
    radius = clip * np.linalg.norm(positive.mean(axis=0) - center)
    weights = np.minimum(1, radius / np.maximum(np.linalg.norm(delta, axis=1), 1e-15))
    return center + delta * weights[:, None]


def uniform_rate(negative, positive, target):
    lo = negative.mean(axis=0)
    delta = positive.mean(axis=0) - lo
    den = delta @ delta
    return float(np.clip((target - lo) @ delta / den, 0, 1)) if den > 1e-24 else .5


def _simplex_ls(design, target):
    """Solve a small simplex QP by enumerating all feasible stationary faces."""
    n = design.shape[1]
    best, best_loss, best_norm = None, np.inf, np.inf
    for size in range(1, n + 1):
        basis = helmert(size).T
        for support in combinations(range(n), size):
            idx = list(support)
            face = design[:, idx]
            center = np.full(size, 1 / size)
            if size > 1:
                coef = np.linalg.lstsq(face @ basis, target - face @ center, rcond=1e-12)[0]
                center += basis @ coef
            if center.min() < -1e-9:
                continue
            mass = np.maximum(center, 0)
            mass /= mass.sum()
            residual = face @ mass - target
            loss, norm = residual @ residual, mass @ mass
            if loss < best_loss - 1e-12 or (abs(loss - best_loss) <= 1e-12 and norm < best_norm):
                best = np.zeros(n)
                best[idx] = mass
                best_loss, best_norm = loss, norm
    gradient = design.T @ (design @ best - target)
    if gradient @ best - gradient.min() > 1e-6:
        raise RuntimeError('Simplex QP failed the optimality check')
    return best, float(best_loss)


def fit_mass(negative, positive, target, penalty=MAIN_PENALTY, *, scale=None):
    """Minimize ||M q - t||² / scale² + sum_y lambda_y ||q_y - u_y sum(q_y)||².

    q is nonnegative and sums to one. u_y is uniform over historical months
    within class y. The penalty is weighted by the square of each class mass;
    for an absent class no conditional proportions need to be defined.
    """
    negative, positive, target = map(lambda x: np.asarray(x, dtype=float), (negative, positive, target))
    n0, n1 = len(negative), len(positive)
    if (target.ndim != 1 or not target.size or not n0 or not n1 or n0 + n1 > 6 or
            negative.shape != (n0, target.size) or positive.shape != (n1, target.size)):
        raise ValueError('Expected 1–6 total historical centroids with support in each class')
    penalties = np.broadcast_to(penalty, (2,))
    if not np.isfinite(penalties).all() or (penalties < 0).any():
        raise ValueError('Penalties must be finite and nonnegative')
    centers = np.r_[negative, positive]
    if not np.isfinite(centers).all() or not np.isfinite(target).all():
        raise ValueError('Moments must be finite')
    if scale is None:
        scale = max(separation(negative, positive), 1e-8)
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError('Scale must be finite and positive')
    design = (centers - target).T / scale
    penalty_matrix = np.zeros((len(centers), len(centers)))
    for sl, n, strength in zip((slice(None, n0), slice(n0, None)), (n0, n1), penalties):
        penalty_matrix[sl, sl] = np.sqrt(strength) * (np.eye(n) - 1 / n)
    q, objective = _simplex_ls(np.vstack([design, penalty_matrix]), np.zeros(len(target) + len(centers)))
    return Fit(q[:n0], q[n0:], float(np.linalg.norm(q @ (centers - target))), objective)


def variants(negative, positive, target):
    """Frozen arm bank; all QPs use the same raw class-separation scale."""
    scale = max(separation(negative, positive), 1e-8)
    robust = robust_negative(negative, positive)
    yield 'uniform', uniform_rate(negative, positive, target), None
    yield 'uniform_robust_neg', uniform_rate(robust, positive, target), None
    for name, n, penalty in [
        *((f'qp_lam_{lam:g}', negative, lam) for lam in PENALTIES),
        ('qp_neg_strong', negative, (1., MAIN_PENALTY)),
        ('qp_robust_neg', robust, MAIN_PENALTY),
        ('qp_robust_neg_strong', robust, (1., MAIN_PENALTY)),
    ]:
        fit = fit_mass(n, positive, target, penalty, scale=scale)
        yield name, fit.rate, fit


def sensitivity(negative, positive, target):
    """Raw near-optimal hull, delete-one negative month, and aligned negative drift."""
    direction = positive.mean(axis=0) - negative.mean(axis=0)
    scale = max(float(np.linalg.norm(direction)), 1e-8)
    residual, (lower, upper) = hull_profile(
        np.stack([negative, positive], axis=1), target,
        PROFILE_TOLERANCE * max(np.linalg.norm(direction, np.inf), 1e-8),
    )
    yield dict(check='free_hull_linf', min_residual=residual, lower=lower, upper=upper)
    if len(negative) > 1:
        for j in range(len(negative)):
            fit = fit_mass(np.delete(negative, j, axis=0), positive, target, scale=scale)
            yield dict(check='drop_negative_month', source_index=j, rate=fit.rate)
    for shift in (-.10, -.05, .05, .10):
        fit = fit_mass(negative + shift * direction, positive, target, scale=scale)
        yield dict(check='shift_negative_parallel', shift=shift, rate=fit.rate)
