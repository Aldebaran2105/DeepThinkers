import numpy as np


def test_consensus_uses_smaller_same_sign_signal(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from breakthrough import consensus
    np.testing.assert_allclose(consensus([.1,-.2,.3,0],np.array([.2,-.1,-.2,.1])),[.1,-.1,0,0])


def test_replacing_with_same_arm_is_neutral(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from breakthrough import subscore
    y=np.arange(200)%2
    p=np.full(200,.5)
    rows={r['method']:r for r in subscore(y,dict(ebm_cap=p,v7_frozen=p*.95,v6_frozen=p*.8,copy=p*.8),range(20))}
    assert rows['copy']['delta_replace_v6']==0 and rows['copy']['replace_loss']==0


def test_multivariate_gaussian_pool_matches_reference(monkeypatch):
    import pytest
    from pathlib import Path
    monkeypatch.syspath_prepend('scripts')
    monkeypatch.syspath_prepend(str(Path('artifacts/acceleration/deps-torch').resolve()))
    torch=pytest.importorskip('torch')
    from breakthrough_gm import GM
    torch.manual_seed(7)
    gm=GM(5,True).eval()
    with torch.no_grad():
        gm.lower.copy_(torch.randn_like(gm.lower)*.1)
        x=torch.randn(5,5); got,z=gm.features(x)
        L=torch.diag_embed(gm.log_diag.exp())+.15*torch.tril(gm.lower,-1)
        reference=torch.distributions.MultivariateNormal(gm.centers,scale_tril=L)
        expected=reference.log_prob(z[:,:,None,:]).clamp(-60,12).exp().reshape(5,36)
        torch.testing.assert_close(got,gm.norm(expected))
