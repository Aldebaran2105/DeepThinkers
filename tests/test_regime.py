import numpy as np
import pytest
from scipy.sparse import csr_matrix
from scipy.special import expit

from tadq.research.regime import common_factor_comparison, fit_shared, logits, quantifiers


def test_shared_offsets_match_month_rates():
    x = csr_matrix(np.tile([-2., -1., 1., 2.], 2)[:, None])
    y = np.array([0, 0, 0, 1, 0, 1, 1, 1])
    groups = np.repeat([0, 1], 4)
    beta, offsets = fit_shared(x, y, groups)
    p = expit(x @ beta + offsets[groups])
    assert p[:4].mean() == pytest.approx(.25, abs=1e-6)
    assert p[4:].mean() == pytest.approx(.75, abs=1e-6)
    assert beta[0] > 0 and offsets[1] > offsets[0]


def test_common_logit_recovers_true_shift():
    p = np.arange(1, 7) / 10
    q = expit(logits(p) + .6)
    fit = common_factor_comparison(p, q, np.ones(len(p)))
    assert fit['logistic']['parameter'] == pytest.approx(.6)
    assert fit['logistic']['loso_rmse'] < 1e-8
    assert fit['additive']['loso_rmse'] > .01


def test_prior_quantifiers_known_mixture():
    r = np.r_[np.full(600, .01), np.full(400, .99)]
    y = np.repeat([0, 1], [600, 400])
    t = np.r_[np.full(800, .01), np.full(200, .99)]
    q = quantifiers(r, y, t, [0,.5,1], [0.], np.zeros(len(y)))
    assert q['pacc'] == pytest.approx(.2)
    assert q['hdy'] == pytest.approx(.2, abs=1e-5)
    assert q['lp']['0.0']['midpoint'] == pytest.approx(.2)
    assert q['em_converged']
    assert q['em'] == pytest.approx(.2, abs=.02)


def test_pacc_nonidentifiability():
    q = quantifiers(np.full(8, .5), np.tile([0,1],4), np.full(4,.5), [0,1], [.01], np.zeros(8))
    assert q['pacc'] is None
    assert q['lp']['0.01']['low'] == 0 and q['lp']['0.01']['high'] == 1
