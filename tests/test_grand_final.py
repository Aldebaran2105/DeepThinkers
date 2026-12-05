import importlib.util
from pathlib import Path

import numpy as np


def _load(name):
    spec = importlib.util.spec_from_file_location(name, Path('scripts')/(name+'.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_integer_newsvendor_and_regret():
    m = _load('grand_final_decisions')
    assert m.choose(np.array([0,10]), np.array([.5,.5]), 4, 1) == (10,8)
    assert m.choose(np.array([.4]), np.array([1.]), 4, 1) == (1,1)


def test_allocation_matches_brute_force():
    m = _load('grand_final_decisions')
    d = np.array([[1.5,3.],[4.,1.]])
    w, v, c = np.array([.25,.75]), np.array([2.,3.]), np.array([.4,.7])
    x = m.allocate(d,w,v,c,np.array([4,3]),4)
    utility = lambda a: (w @ np.minimum(d,a)) @ v - a @ c
    assert np.isclose(utility(x),max(utility(np.array([i,j])) for i in range(5) for j in range(4) if i+j<=4))


def test_profile_recovers_pure_shift_and_can_flatten(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    m = _load('grand_final_research')
    refs = np.array([[.7,.2,.1],[.2,.3,.5]])
    obs = .8*refs[0]+.2*refs[1]
    grid = np.array([.1,.2,.3])
    assert m.profile(obs,refs,grid,0).argmin() == 1
    relaxed = m.profile(obs,refs,grid,.15)
    np.testing.assert_allclose(relaxed[:2], 0, atol=1e-10)
    assert relaxed[2] > 0


def test_approximate_median_respects_degenerate_support(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    m = _load('grand_final_research')
    np.testing.assert_array_equal(m.mixture_median_counts(np.array([[0.,3.,7.]]), np.zeros((1,3)), [1], np.array([0,5,7])), [0,3,7])
