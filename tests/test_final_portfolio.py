import numpy as np
import pandas as pd

from tadq.research.final_portfolio import infer


def test_quality_zero_disables_every_adaptation(monkeypatch):
    module='tadq.research.final_portfolio'
    monkeypatch.setattr(f'{module}.quality',lambda *args:{'weight':0})
    monkeypatch.setattr(f'{module}.matrix',lambda *args:(np.ones((3,1)),np.empty((3,0))))
    model=dict(d={},n=np.array([[80,20],[70,30]]),beta=np.array([.5]),alpha=np.array([-1.,-.5]),v7={})
    bank,d=infer(model,pd.DataFrame(),{})
    assert d['quality']==0
    for p in bank.values(): np.testing.assert_array_equal(p,np.full(3,.25))


def test_cap_and_relative_reference_are_distinct(monkeypatch):
    module='tadq.research.final_portfolio'
    monkeypatch.setattr(f'{module}.quality',lambda *args:{'weight':1})
    monkeypatch.setattr(f'{module}.matrix',lambda *args:(np.ones((3,1)),np.empty((3,0))))
    class Map:
        def transform(self,x): return np.full((len(x),32),.4)
    model=dict(d={},n=np.array([[80,20],[70,30]]),beta=np.array([0.]),alpha=np.array([-1.,-.5]),v7={},ebm=None,
        mu=np.stack([np.array([np.zeros(32),np.ones(32)]),np.array([np.ones(32)*.1,np.ones(32)])]),mappers=[('one',[0],Map())])
    cfg=dict(cap=.003,weight=.25,influence_scale=.03)
    bank,d=infer(model,pd.DataFrame(),cfg)
    assert abs(bank['cap'].mean()-d['anchor'])<=cfg['cap']+1e-12
    assert abs(bank['reliable_cap'].mean()-d['anchor'])<abs(bank['cap'].mean()-d['anchor'])
    assert d['influence']>0
