import numpy as np
import pytest

from tadq.research.multisource import hull_profile, nuisance, project, robust_weights


def test_class_pooling_can_shift_rate_even_if_equal_pool_is_correct():
    mu=np.array([[[0.,0],[1,0]],[[.4,0],[1.4,0]]]); n=np.array([[900,100],[100,900]])
    t=mu.mean(axis=0)[0]+[.3,0]
    pool=(mu*n[:,:,None]).sum(axis=0)/n.sum(axis=0)[:,None]
    assert project(mu.mean(axis=0),t)[0]==pytest.approx(.3)
    assert abs(project(pool,t)[0]-.3)>.04


@pytest.mark.parametrize('drift', [[0,0],[0,.2],[.1,.2],[.1,0],[0,0,.1]])
def test_nuisance_profile_and_direction(drift):
    mu=np.array([[[0,-.2,0],[1,-.2,0]],[[0,.2,0],[1,.2,0]]]); t=np.r_[.3,0,0]+np.pad(drift,(0,3-len(drift)))
    for mode in ('shared','specific'):
        rate,_,loss=nuisance(mu,t,.1,mode)
        # Only drift parallel to class separation changes the identified scalar here.
        assert rate==pytest.approx(.3+drift[0],abs=.01)
        assert np.isfinite(loss).all()


def test_hull_class_specific_shift_and_parallel_ambiguity():
    mu=np.array([[[0.,0.],[1.,0.]],[[.5,0.],[1.5,0.]]]); fit,band=hull_profile(mu,np.array([.6,0.]),0)
    assert fit==pytest.approx(0)
    assert band==pytest.approx([.1,.6])
    # Identical X in two worlds: all estimation inputs are literally identical.
    assert band[0]<=.2<.5<=band[1]
    orth=np.array([[[0.,0],[1,0]],[[0,.5],[1,1.5]]]); _,band=hull_profile(orth,np.array([.3,.45]),0)
    assert band==pytest.approx([.3,.3])


@pytest.mark.parametrize('shift', [-1.,0.,1.])
def test_source_rule_is_order_independent(shift):
    mu=np.array([[[0.,0.],[1,0]],[[.05,0],[1.05,0]],[[shift,0],[1+shift,0]]])
    w=robust_weights(mu,.5)
    for ix in ([2,0,1],[0,2,1],[1,0,2]): np.testing.assert_allclose(robust_weights(mu[ix],.5),w[ix])
    if shift: assert w[2]<w[0]
