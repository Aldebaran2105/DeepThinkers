import numpy as np
import pytest
from scipy.stats import hypergeom

from tadq.research.autonomous import (centered_ridge, contamination_interval,
                                      minimum_contamination, project_mixture)


def test_mixture_controls():
    f0, f1 = np.array([0., 0.]), np.array([1., 0.])
    h = np.array([.28, 0.])
    assert project_mixture(f0,f1,h)['rate'] == pytest.approx(.28)
    parallel = project_mixture(f0,f1,h+[.1,0])
    assert parallel['rate'] == pytest.approx(.38) and parallel['orthogonal'] == 0
    orthogonal = project_mixture(f0,f1,h+[0,.1])
    assert orthogonal['rate'] == pytest.approx(.28) and orthogonal['orthogonal'] == pytest.approx(.1)
    assert project_mixture(f0,f0,h)['rate'] is None


def test_histogram_contamination():
    f0, f1 = np.array([.8,.2,0]), np.array([.2,.8,0])
    h = .9*(.72*f0+.28*f1)+.1*np.array([0.,0.,1.])
    assert contamination_interval(f0,f1,h,.09) is None
    assert contamination_interval(f0,f1,h,.1) == pytest.approx([.28,.28])
    assert minimum_contamination([(f0,f1,h)],.28) == pytest.approx(.1)


def test_centered_ridge_invariant_to_month_intercepts():
    rng=np.random.default_rng(2026); x=rng.normal(size=(200,2)); g=np.repeat([0,1],100)
    y = x @ [.2,.15]
    np.testing.assert_allclose(centered_ridge(x,y,g,0),[.2,.15])
    np.testing.assert_allclose(centered_ridge(x+g[:,None]*2,y-5*g,g,.02),centered_ridge(x,y,g,.02))


def test_headroom_and_integer_counterexample():
    e=np.array([2.,-3.,4.,0.]); k=len(e)
    assert np.abs(e).mean() == pytest.approx(abs(e.sum())/k+2*np.maximum(-e,0).mean())
    h=hypergeom(100,27,2)
    assert round(h.mean())==1 and h.median()==0
    assert 2*h.cdf(0)-1 == pytest.approx(.06181818181818)
