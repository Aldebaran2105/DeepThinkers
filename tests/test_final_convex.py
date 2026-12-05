import numpy as np
import pytest
from scipy.optimize import minimize

from tadq.research.final_convex import fit_mass, robust_negative, uniform_rate
from tadq.research.final_convex_controls import synthetic_controls


def test_qp_matches_independent_solver():
    rng = np.random.default_rng(2026)
    for _ in range(12):
        n, p, t = rng.normal(size=(3, 4)), rng.normal(size=(3, 4)), rng.normal(size=4)
        penalties = (.1, 1.)

        def objective(q):
            residual = q @ np.r_[n, p] - t
            return residual @ residual + sum(w * np.var(v) * len(v)
                                              for w, v in zip(penalties, (q[:3], q[3:])))

        fit = fit_mass(n, p, t, penalties, scale=1.)
        ref = minimize(objective, np.full(6, 1/6), method='SLSQP', bounds=[(0, 1)]*6,
                       constraints={'type': 'eq', 'fun': lambda q: q.sum()-1}, options={'ftol': 1e-12})
        assert ref.success
        assert fit.objective == pytest.approx(ref.fun, abs=1e-8)
        mass = np.r_[fit.negative_mass, fit.positive_mass]
        assert mass.min() >= 0 and mass.sum() == pytest.approx(1)
        assert fit.rate == pytest.approx(fit_mass(n[::-1], p[::-1], t, penalties, scale=1.).rate)


@pytest.mark.parametrize('target', (-1., .3, 2.))
def test_one_source_equals_uniform_including_boundaries(target):
    n, p, t = np.array([[0.]]), np.array([[1.]]), np.array([target])
    assert fit_mass(n, p, t).rate == pytest.approx(uniform_rate(n, p, t))


def test_robust_negative_is_conservative_with_two_sources():
    n = np.array([[0., 0.], [1., 0.], [0., 0.]])
    p = np.array([[2., 0.]] * 3)
    assert np.array_equal(robust_negative(n[:2], p[:2]), n[:2])
    winsorized = robust_negative(n, p)
    assert np.allclose(winsorized, [[0., 0.], [.5, 0.], [0., 0.]])
    assert np.allclose(robust_negative(n[::-1], p[::-1]), winsorized[::-1])


def test_synthetic_recovery_robustness_and_nonidentification():
    rows = {(r['world'], r['method']): r for r in synthetic_controls()}
    for key in ('label_shift', 'orthogonal_source_mix'):
        assert rows[key, 'qp_lam_0']['rate'] == pytest.approx(.28)
    outlier = 'corrupted_negative_source'
    assert rows[outlier, 'qp_robust_neg']['abs_error'] < rows[outlier, 'qp_lam_0.1']['abs_error']
    for method in ('qp_lam_0', 'qp_lam_0.1', 'qp_robust_neg'):
        lo, hi = (rows[key, method] for key in ('alias_low_prevalence', 'alias_high_prevalence'))
        assert lo['rate'] == hi['rate']
        assert lo['hull_covers_truth'] and hi['hull_covers_truth']
    drift = rows['unseen_parallel_drift', 'qp_lam_0.1']
    assert drift['residual_l2'] < 1e-10
    assert not drift['hull_covers_truth']
