import numpy as np


def test_attack_directions_preserve_identification(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from attack_research import moment_directions
    d=np.array([1.,2.,3.]); hh=np.array([[3.,0.,1.],[0.,1.,2.]])
    result=moment_directions(np.diag([1.,2.,4.]),d,hh,.1,1.)
    for w in result.values():np.testing.assert_allclose(w@d,1.)
    H=hh*np.sqrt((7+.7)/np.mean((hh*hh).sum(1))); A=np.diag([1.+.7/3,2.+.7/3,4.+.7/3])
    loss=lambda w:w@A@w+max((H@w)**2)
    assert loss(result['worst'])<=loss(result['ellipsoid'])+1e-8


def test_elsa_recovers_discrete_known_shift(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from attack_research import elsa,score_rates
    a=np.repeat([.15,.65],[800,200]); b=np.repeat([.15,.65],[200,800]); t=np.repeat([.15,.65],[590,410]); expected=.35
    assert np.isclose(elsa(a,b,t,.5),expected)
    np.testing.assert_allclose(score_rates(a,b,t,.5)[:2],expected)
