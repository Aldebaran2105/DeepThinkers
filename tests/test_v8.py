import numpy as np
import pytest
from scipy.optimize import check_grad

from tadq.research.v8 import intensity, intensity_loss, mix


def test_conditional_mixture_and_region():
    f0=np.array([.9,.1]); f1=np.array([.2,.8]); rate=.28
    h=(1-rate)*f0+rate*f1
    d=mix(f0,f1,h*100000,[.01,.02],.18)
    assert d['rate']==pytest.approx(rate,abs=1e-7)
    np.testing.assert_allclose(d['em'],rate,atol=1e-7)
    np.testing.assert_allclose(d['bounds'][1],[rate-.02/.7,rate+.02/.7])
    flat=mix(f0,f0,f0*100000,[.02],.18)
    assert flat['bounds']==[[0.,1.]] and flat['em_gap']>.75
    assert mix(f0,f1,[99,1],[.02],.18)['bounds']==[None]


def test_cloglog_loss_gradient():
    z=np.array([-7.,-2.,-.4,.1,3.]); y=np.array([1,0,1,0,1]); p=intensity(z)
    l,g=intensity_loss(z,y)
    np.testing.assert_allclose(l,-np.where(y,np.log(p),np.log1p(-p)))
    assert check_grad(lambda x:intensity_loss(x,y)[0].sum(),lambda x:intensity_loss(x,y)[1],z)<1e-6
    assert np.isfinite(intensity_loss(np.array([-100.,100.]),np.array([1,0]))[0]).all()
