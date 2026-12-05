import numpy as np


def test_temporal_loss_excludes_same_class_same_month(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from high_risk_challenger import temporal_loss, torch
    y=torch.tensor([0,0,1,1]); domains=torch.tensor([0,1,0,1]); z=torch.tensor([[1.,0],[1.,0],[-1.,0],[-1.,0]],requires_grad=True)
    loss=temporal_loss(z,y,domains,.5)
    np.testing.assert_allclose(loss.item(),np.log1p(2*np.exp(-4)),atol=1e-6)
    loss.backward()
    assert torch.isfinite(z.grad).all()
    assert temporal_loss(z,y,torch.zeros_like(domains),.5).item()==0
