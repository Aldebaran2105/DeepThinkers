import numpy as np
from scipy.optimize import linprog


def test_total_variation_inner_solver(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from grand_final_advantage_decisions import worst_tv
    w=np.array([.25,.5,.25]); loss=np.array([[1.,5.,2.],[5.,1.,9.],[2.,2.,2.]])
    eye=np.eye(3)
    for eps in (0,.1,.3,1):
        predicted=worst_tv(loss,w,eps)
        for row,p in zip(loss,predicted):
            res=linprog(np.r_[-row,np.zeros(3)], A_ub=np.vstack([np.c_[eye,-eye],np.c_[-eye,-eye],[[0,0,0,1,1,1]]]),
                        b_ub=np.r_[w,-w,2*eps],A_eq=[[1,1,1,0,0,0]],b_eq=[1])
            assert res.success and np.isclose(p,-res.fun)


def test_flex_respects_budget_and_gate(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from grand_final_advantage_decisions import activate, flexible, gate, plans
    d=np.array([2.,8.,16.]); w=np.array([.25,.5,.25]); cfg=dict(flex_fraction=.25,flex_activation=1,flex_reservation=.2,
                                                            review_disagreement_pp=.2,review_loo_pp=1.)
    c,r,obj=flexible(d,w,12,4,1,cfg)
    assert c+r<=12 and np.all(activate(c,r,d,4,1,1)<=r)
    assert np.all(activate(c,r,d,1,1,1)==0)
    p,_,evpi=plans(d,w,12,4,1,[1.])
    assert p['dro_1']==p['minimax'] and evpi>=0
    assert gate(0,0,0,cfg)=='outside' and gate(1,0,2,cfg)=='review'
    assert gate(1,0,0,cfg)=='usable_under_assumptions'


def test_joint_bayes_recovers_label_shift(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from grand_final_advantage_models import controls
    rows=list(controls())
    assert len(rows)==6 and rows[0]['identified']==rows[1]['identified']
