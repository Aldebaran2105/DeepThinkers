import numpy as np
import pytest

from tadq.research.accel_bags import DeepSet, draw


def test_shuffle_does_not_change_bag_prediction_and_loss_gradient():
    rng=np.random.default_rng(7)
    x=rng.normal(size=(3,11,4)).astype('f'); y=np.array([.2,.3,.4])
    model=DeepSet(4,6,7,True); model.weights[-2][:]=.2
    np.testing.assert_allclose(model.predict(x),model.predict(x[:,::-1]),atol=1e-7)
    _,g=model.loss_grad(x,y); step=.001
    w=model.weights[0]; center=w[0,0].copy(); w[0,0]=center+step; up,_=model.loss_grad(x,y)
    w[0,0]=center-step; down,_=model.loss_grad(x,y)
    assert g[0][0,0] == pytest.approx((up-down)/(2*step),abs=1e-4)


def test_bag_actual_rate_matches_sampled_class_fraction():
    x,y=draw(np.random.default_rng(0),[(np.zeros((5,1)),np.ones((5,1)))],5,20,(.1,.6))
    np.testing.assert_allclose(x.mean(axis=1)[:,0],y)
