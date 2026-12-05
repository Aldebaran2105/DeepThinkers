from itertools import product

import numpy as np


def test_orthogonality_and_collinearity(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from autonomous_loop import synthetic
    s=synthetic()
    assert s['raw']>s['corrected'] and s['collinear_ratio']<1e-10


def test_exact_lot_decisions(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from loop_integer_decision import decisions, poisson_pmf
    rng=np.random.default_rng(17)
    p=rng.uniform(.03,.97,151); manual=np.array([1.])
    for v in p:
        manual=np.convolve(manual,[1-v,v])
    np.testing.assert_allclose(poisson_pmf(p),manual,atol=1e-13)
    p=np.array([.14,.75,.36,.09,.26,.9,.42]); lot=np.array([0,0,0,1,1,2,2]); bank,_=decisions(p,lot)
    pmf=[poisson_pmf(p[lot==j]) for j in range(3)]
    risk=lambda counts: sum(np.dot(law,np.abs(np.arange(len(law))-count)) for law,count in zip(pmf,counts))
    feasible=list(product(range(4),range(3),range(3)))
    np.testing.assert_allclose(risk(bank['median_exact']),min(map(risk,feasible)))
    np.testing.assert_allclose(risk(bank['coherent_exact']),min(risk(c) for c in feasible if sum(c)==sum(bank['restos'])))
