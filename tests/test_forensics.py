import numpy as np
import pytest
from scipy.special import expit

from tadq.research.forensics import bh, components, fit_link, histogram_distances, mmd, wilson


def test_decomposition_closes_and_reverses_reference():
    d=components(.18,.19,.27,.30,.125)
    assert sum(d[k] for k in ['composition','conditional','interaction','residual'])==pytest.approx(.125)
    assert d['composition_july']==pytest.approx(.03)
    assert d['composition_symmetric']==pytest.approx(.02)


def test_distribution_metrics_and_bh():
    assert histogram_distances([1,2],[1,2])==(0,0)
    assert all(x>0 for x in histogram_distances([1,2],[2,1]))
    assert bh([.03,.01,.2])==pytest.approx([.045,.03,.2])
    lo,hi=wilson(4,20);assert lo<.2<hi
    rng=np.random.default_rng(7); a=rng.normal(size=(300,2)); b=rng.normal(3,size=(300,2))
    assert mmd(a,b)>.3


@pytest.mark.parametrize('name',['additive','multiplicative','logistic','logistic_slope','cloglog'])
def test_links_valid(name):
    p=expit(np.linspace(-5,3,200)); y=(np.random.default_rng(8).random(200)<p).astype(int)
    f,_=fit_link(p,y,name); q=f(np.array([0.,.2,.7,1.]))
    assert ((q>0)&(q<1)).all() and (np.diff(q)>=0).all()
