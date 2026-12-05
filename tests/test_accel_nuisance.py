import runpy

import numpy as np
import pytest


def test_projection_eliminates_known_parallel_drift_not_class_signal(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    proj=runpy.run_path('scripts/accel_nuisance.py')['nuisance']
    x=np.array([[0.,-1.],[1.,-1.],[0.,1.],[1.,1.]])
    y=np.array([0,1,0,1]); group=np.array([0,0,1,1]); t=np.array([.3,2.])
    result=list(proj(x,t,y,group))[-1]
    assert result['rate']==pytest.approx(.3) and result['separation_ratio']==pytest.approx(1.)
    assert result['rank']==1 and result['orthogonal']==pytest.approx(0.)
