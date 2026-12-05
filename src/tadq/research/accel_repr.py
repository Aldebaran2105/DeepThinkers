"""Historical-only neural representations and binary distribution feature matching."""

from itertools import combinations
from math import sqrt

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from .autonomous import project_mixture


class Scorer(nn.Module):
    """The historical intercept is a training nuisance, not an inference feature."""

    def __init__(self, width, hidden, embedding, rates):
        super().__init__()
        self.encode = nn.Sequential(nn.Linear(width, hidden), nn.SiLU(),
                                    nn.Linear(hidden, embedding), nn.Tanh())
        self.head = nn.Linear(embedding, 1, bias=False)
        self.offset = nn.Parameter(torch.logit(torch.tensor(rates, dtype=torch.float32)))

    def predict(self, x):
        with torch.inference_mode():
            z = torch.cat([self.encode(b) for b in tensor(x).split(4096)])
            p = (self.head(z).squeeze(1) + self.offset.quantile(0.5)).sigmoid()
        return p.numpy(), z.numpy()


class Reverse(torch.autograd.Function):
    """Minimize domain cross-entropy in the discriminator, maximize it in the encoder."""

    @staticmethod
    def forward(ctx, z, strength):
        ctx.strength = strength
        return z.view_as(z)

    @staticmethod
    def backward(ctx, grad):
        return -ctx.strength * grad, None


def tensor(a):
    return torch.as_tensor(a, dtype=torch.float32, device='cpu')


def coral(z):
    """Mean elementwise squared covariance distance over all domain pairs."""
    centered = z - z.mean(dim=1, keepdim=True)
    cov = centered.transpose(1, 2) @ centered / (z.shape[1] - 1)
    return torch.stack([(a - b).square().mean() for a, b in combinations(cov, 2)]).mean()


def mmd(z, frequency, phase):
    """Biased RFF estimate of squared MMD, averaged over domain pairs."""
    means = (z @ frequency + phase).cos().mean(dim=1) * sqrt(2 / len(phase))
    return torch.stack([(a - b).square().sum() for a, b in combinations(means, 2)]).mean()


def fit(x, y, groups, cfg, arm, seed):
    """Fit using only historical X,Y. Domain identity is used only in the losses.

    GLS aligns P(Z|Y) across labeled historical months via separate class-specific
    discriminators. It does not assume access to destination labels or do target
    adaptation. A fold with one source month is exactly plain MLP.
    """
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)
    xx, yy = tensor(x), tensor(y)
    gg = torch.as_tensor(groups, dtype=torch.long)
    doms = np.unique(groups)
    rates = [np.clip(y[groups == d].mean(), 1e-5, 1 - 1e-5) for d in doms]
    model = Scorer(x.shape[1], cfg['hidden'], cfg['embedding'], rates)
    spec = cfg['arms'][arm]
    kind = spec['alignment'] if len(doms) > 1 else 'none'
    active = kind != 'none'
    heads = nn.ModuleList()
    if kind == 'adversarial_cond':
        heads.extend(nn.Sequential(nn.Linear(cfg['embedding'], 32), nn.SiLU(),
                                   nn.Linear(32, len(doms))) for _ in range(2))
    if kind.startswith('mmd'):
        rf_rng = np.random.default_rng(seed + 909)
        d, r = cfg['embedding'], cfg['rff_per_scale']
        frequency = tensor(np.column_stack([rf_rng.normal(size=(d, r)) / (s * sqrt(d))
                                            for s in cfg['rff_scales']]))
        phase = tensor(rf_rng.uniform(0, 2 * np.pi, size=frequency.shape[1]))
    strata = [None, None] if kind.endswith('_cond') else [None]
    cells = [[np.flatnonzero((groups == d) & ((y == j) if len(strata) == 2 else True))
              for d in doms] for j in range(len(strata))] if active else []
    if any(len(cell) < 2 for group in cells for cell in group):
        raise ValueError('Sin soporte mínimo por dominio/clase para alineación')
    targets = torch.arange(len(doms)).repeat_interleave(cfg['align_per_cell'])
    opt = torch.optim.AdamW([*model.parameters(), *heads.parameters()],
                             lr=cfg['learning_rate'], weight_decay=cfg['weight_decay'])
    nsteps = 0
    for epoch in range(cfg['epochs']):
        ix = rng.permutation(len(y))
        total = np.zeros(2)
        for i in range(0, len(ix), cfg['batch']):
            rows = ix[i:i + cfg['batch']]
            z = model.encode(xx[rows])
            logits = model.head(z).squeeze(1) + model.offset[gg[rows]]
            bce = F.binary_cross_entropy_with_logits(logits, yy[rows])
            loss, alignment = bce, torch.zeros(())
            if active and epoch >= cfg['warmup_epochs']:
                # Independent, domain-balanced alignment minibatch. Conditional arms
                # balance both classes; marginal baselines retain each month's prior.
                samples = np.concatenate([rng.choice(cell, cfg['align_per_cell'], replace=True)
                                          for group in cells for cell in group])
                zs = model.encode(xx[samples]).reshape(len(cells), len(doms),
                                                       cfg['align_per_cell'], -1)
                if kind == 'adversarial_cond':
                    alignment = torch.stack([F.cross_entropy(h(Reverse.apply(
                        a.flatten(0, 1), spec['penalty'])), targets) for h, a in zip(heads, zs)]).mean()
                    loss = bce + alignment
                else:
                    alignment = torch.stack([coral(a) if kind.startswith('coral')
                                             else mmd(a, frequency, phase) for a in zs]).mean()
                    loss = bce + spec['penalty'] * alignment
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            total += [bce.detach().item(), alignment.detach().item()]
            nsteps += 1
    mean_bce, mean_align = (total / ((len(ix) + cfg['batch'] - 1) // cfg['batch'])).tolist()
    if not np.isfinite([mean_bce, mean_align]).all():
        raise RuntimeError(f'Pérdida no finita: {arm}, seed={seed}')
    return model.eval(), dict(active=active, steps=nsteps, final_bce=mean_bce,
                              final_alignment=mean_align if active else None)


def reference_moments(source, y, groups):
    """Equal weight to each historical month per class, using held-out history."""
    by_month = np.stack([[source[(groups == g) & (y == c)].mean(axis=0)
                          for c in (0, 1)] for g in np.unique(groups)])
    means = by_month.mean(axis=0)
    drift = float(np.linalg.norm(by_month - means, axis=-1).max()) if len(by_month) > 1 else None
    max_pair = max((float(np.linalg.norm(a-b, axis=-1).max())
                    for a, b in combinations(by_month, 2)), default=None)
    return means, dict(historical_drift=drift, max_pairwise_class_drift=max_pair)


def dfm(reference, target):
    """Moment-constrained rate; no target outcomes enter this API."""
    means, diag = reference
    mix = project_mixture(*means, np.asarray(target, dtype=np.float64).mean(axis=0))
    drift = diag['historical_drift']
    return dict(**mix, **diag, separation_to_drift=mix['separation'] / drift if drift else None)
