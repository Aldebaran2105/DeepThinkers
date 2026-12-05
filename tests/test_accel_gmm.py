import runpy

import numpy as np
import pytest


def test_weighted_projection_recovers_exact_mix(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    estimate=runpy.run_path('scripts/accel_gmm.py')['moment_estimate']
    signal=np.array([.2,.1]); cov=np.diag([.01,.1]); shift=.3*signal
    for shrink,trunc in [(0,.02),(.1,0),(.5,0)]:
        rate,error,condition=estimate(signal,shift,cov,shrink,trunc)
        assert rate==pytest.approx(.3) and error==pytest.approx(0) and condition>=1
    assert estimate(np.zeros(2),shift,cov,.1,0)==(None,None,None)
