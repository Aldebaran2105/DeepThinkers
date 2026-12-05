import numpy as np
from scipy.optimize import check_grad
from scipy.special import expit

from tadq.research.accel_conditional import em, objective, solve


def case():
    # Ratio of exact class-conditional densities: P(A=1|Y=1)=.8, vs .1.
    # In first Z group rate=.2 (24/100 have A); in second rate=.6 (52/100).
    z=np.column_stack([np.ones(200),np.repeat([-1.,1.],100)])
    llr=np.log(np.r_[np.repeat(8.,24),np.repeat(.2/.9,76),np.repeat(8.,52),np.repeat(.2/.9,48)])
    return z,llr,np.zeros(2)


def test_cps_gradient():
    z,r,c=case(); x=np.array([.5,-.2])
    fun=lambda x:objective(x,z,r,c,.18,.25,.001)
    assert check_grad(lambda x:fun(x)[0],lambda x:fun(x)[1],x)<1e-7


def test_recover_conditional_rates_and_em():
    z,r,c=case(); p,d=solve(z,r,c,.18,0,0)
    np.testing.assert_allclose([p[:100].mean(),p[100:].mean()],[.2,.6],atol=1e-6)
    rate,ok,_=em(z,r,c,0)
    assert ok and abs(rate-.4)<1e-4 and d['spread']<1e-6
    p,_=solve(z,r,c,.18,1,0)
    assert .18<p.mean()<.4
    p,d=solve(z,np.zeros_like(r),c,.18,0,0)
    assert d['spread']>.45  # likelihood exactly flat: convergence alone is meaningless
