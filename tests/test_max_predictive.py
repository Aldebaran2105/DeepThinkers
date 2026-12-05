from itertools import combinations

import numpy as np


def test_finite_population_variance_exact(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from max_segment import pair_stats
    p=np.array([.1,.2,.3,.4,.5]); y=np.array([0,0,1,1,0]); n=2
    sums=np.array([sum((p-y)[list(ids)]) for ids in combinations(range(len(p)),n)])
    _,var,bias,rmse=pair_stats(p,y,[n])
    assert np.isclose(var,sums.var()) and np.isclose(bias,sums.mean())
    assert np.isclose(rmse,np.sqrt((sums**2).mean()))


def test_reference_sweep_and_rff_under_label_shift(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from max_segment import sweep, rate_rff
    rng=np.random.default_rng(402)
    a=rng.normal(0,1,50000); b=rng.normal(1,1,50000); z=np.r_[a[:35000],b[:15000]]
    rates=sweep(a,b,z,.12)
    np.testing.assert_allclose(rates,.3,atol=.015)
    u=np.array([.2,.8]); v=np.array([.6,.4]); assert np.isclose(rate_rff(u,v,.7*u+.3*v)[0],.3)


def test_private_pseudo_scores_are_paired(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from max_segment import private_scores
    y=np.arange(120)%2; p=np.full(120,.5)
    out=private_scores(y,{'ebm_cap':p,'copy':p.copy()},range(8))
    assert all(r['beat_principal']==0 and r['delta14']==0 for r in out)
