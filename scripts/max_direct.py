"""Historical APP-only benchmark; GMNet-inspired, not a LeQua reproduction."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit, logit
import torch
from torch import nn

from competitive import load
from tadq.data import DATE, Y, sha
from tadq.evaluation import aggregate, historical, partitions, reconcile, splits
from tadq.research.regime import fit_shared
from tadq.research.v7 import fit_design, matrix


OUT = Path('experiments/maximum_predictive/direct')
FOLDS = [('rolling', '2025-06'), ('rolling', '2025-07'), ('rolling', '2025-08'),
         ('embargo', '2025-07'), ('embargo', '2025-08')]
CONFIG = dict(steps=900, batch=16, bag=256, rate_bounds=[.05, .50], width=32,
              latent=4, gaussians=24, lr=.002, threads=2, control_bags=256)
COLS = ['protocol', 'month', 'method', 'mae', 'rate', 'actual_rate', 'oracle_mae']


class Quantifier(nn.Module):
    def __init__(self, dim, gaussian):
        super().__init__()
        c = CONFIG
        self.gaussian = gaussian
        size = c['gaussians']
        self.fem = nn.Sequential(nn.Linear(dim, c['width']), nn.LeakyReLU(),
                                 nn.Linear(c['width'], c['latent'] if gaussian else size),
                                 nn.Sigmoid())
        if gaussian:
            centers = torch.rand(size, c['latent'])
            d = torch.cdist(centers, centers).fill_diagonal_(float('inf'))
            sigma = (d.min(1).values.mean() / 2).item()
            self.centers = nn.Parameter(centers)
            self.log_sigma = nn.Parameter(torch.full(centers.shape, np.log(sigma)))
        self.norm = nn.BatchNorm1d(size)
        self.head = nn.Sequential(nn.Linear(size, 16), nn.LeakyReLU(), nn.Linear(16, 1),
                                  nn.Sigmoid())

    def embed(self, x):
        z = self.fem(x)
        if self.gaussian:
            log_sd = self.log_sigma.clamp(-4, 1)
            scaled = (z[:, None, :] - self.centers) * (-log_sd).exp()
            z = (-.5 * scaled.square().sum(-1) - log_sd.sum(-1)
                 - .5 * CONFIG['latent'] * np.log(2 * np.pi)).exp()
        return self.norm(z)

    def forward(self, x):
        b, n, d = x.shape
        return self.head(self.embed(x.reshape(-1, d)).reshape(b, n, -1).mean(1)).ravel()


def app(rng, pools, n):
    size = CONFIG['bag']
    positives = np.rint(size * rng.uniform(*CONFIG['rate_bounds'], size=n)).astype(int)
    groups = rng.integers(len(pools), size=n)
    ix = np.empty((n, size), dtype=int)
    for j, (source, k) in enumerate(zip(groups, positives)):
        p0, p1 = pools[source]
        ix[j, :k] = rng.choice(p1, k)
        ix[j, k:] = rng.choice(p0, size-k)
    return ix, positives / size


def fit_quantifier(x, pools, controls, seed, gaussian):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    model = Quantifier(x.shape[1], gaussian)
    opt = torch.optim.AdamW(model.parameters(), lr=CONFIG['lr'])
    for _ in range(CONFIG['steps']):
        ix, r = app(rng, pools, CONFIG['batch'])
        loss = nn.functional.l1_loss(model(x[ix]), torch.tensor(r, dtype=x.dtype))
        opt.zero_grad()
        loss.backward()
        opt.step()
    model.eval()
    with torch.inference_mode():
        ix, r = controls
        pred = np.concatenate([model(x[ii]).numpy() for ii in np.array_split(ix, 16)])
    return model, float(np.mean(abs(pred-r)))


def count_arrays(values, parts, k):
    return np.stack([aggregate(values, a, k) for _, a, _ in parts])


def result(method, estimate, oracle, sizes, real):
    total = sizes.sum()
    actual = float(real.sum() / total)
    if not (np.isfinite(estimate).all() and np.isfinite(oracle).all() and
            np.all(estimate >= 0) and np.all(estimate <= sizes + 1e-9) and
            np.allclose(oracle.sum(1), real.sum(1), rtol=0, atol=1e-7)):
        raise ValueError(f'Conteos u oráculo inválidos: {method}')
    return dict(method=method, mae=float(np.abs(estimate-real).mean()),
                rate=float(estimate.sum() / total), actual_rate=actual,
                oracle_mae=float(np.abs(oracle-real).mean()))


def lot_oracle(rates, sizes, actual):
    if actual in (0, 1):
        return sizes * actual
    out = []
    for r, n in zip(np.asarray(rates, dtype=np.float64), sizes):
        z = logit(np.clip(r, 1e-12, 1-1e-12))
        c = logit(actual)
        delta = brentq(lambda d: (n @ expit(z+d)) / n.sum() - actual,
                       c-z.max()-1, c-z.min()+1)
        out.append(n*expit(z+delta))
    return np.array(out)


def run_fold(tr, target, fields, frozen, v7):
    start = perf_counter()
    seed = frozen['seed']
    groups, _ = pd.factorize(tr[DATE], sort=True)
    y = tr[Y].to_numpy()
    va = target.drop(columns=Y)
    design = fit_design(tr, fields, v7)
    x, z = [np.column_stack(matrix(design, f)) for f in (tr, va)]
    beta, alpha = fit_shared(x, y, groups, c=v7['C'])
    pcc = expit(z @ beta + np.median(alpha))
    median = historical(tr, frozen['recency_decay'])['median']
    k = frozen['competition']['lots']
    parts = list(partitions(len(va), k, frozen['partition_seeds']))
    sizes = count_arrays(np.ones(len(va)), parts, k)
    rng = np.random.default_rng(seed+1)
    cells = [tuple(rng.permutation(np.flatnonzero((groups == m) & (y == c))) for c in (0, 1))
             for m in np.unique(groups)]
    pools = [tuple(a[len(a)//5:] for a in pair) for pair in cells]
    held = [tuple(a[:len(a)//5] for a in pair) for pair in cells]
    controls = app(rng, held, CONFIG['control_bags'])
    x, z = [torch.from_numpy(np.clip(a, -8, 8).astype('float32')) for a in (x, z)]
    preds = {'historical_median_uniform': np.full(len(va), median),
             'historical_median_shared': reconcile(pcc, median, 1), 'pcc_shared': pcc}
    lots, diagnostics = {}, []
    for method, gaussian in [('dqn_mean_app', False), ('gmnet_diag_app_variant', True)]:
        model, err = fit_quantifier(x, pools, controls, seed, gaussian)
        with torch.inference_mode():
            feat = torch.cat([model.embed(b) for b in z.split(4096)])
            month_rate = float(model.head(feat.mean(0)))
            preds[method + '_macro_shared'] = reconcile(pcc, month_rate, 1)
            rates = []
            for (_, a, _), n in zip(parts, sizes):
                sums = torch.zeros(k, feat.shape[-1]).index_add_(0, torch.from_numpy(a), feat)
                rates.append(model.head(sums / torch.tensor(n[:, None], dtype=feat.dtype)).ravel().numpy())
            lots[method + '_lots'] = np.array(rates)
            sample = z[:CONFIG['bag']]
            invariant = abs(float(model(sample[None])) - float(model(sample.flip(0)[None])))
            if invariant > 1e-6:
                raise ValueError('Predicción no invariante al orden')
        diagnostics.append(dict(model=method, source_control_mae=err, month_rate=month_rate,
                                order_error=invariant))
    # Target labels enter only here, after operational predictions are complete.
    truth = target[Y].to_numpy()
    real = count_arrays(truth, parts, k)
    actual = float(truth.mean())
    rows = [result(name, count_arrays(p, parts, k),
                   count_arrays(reconcile(p, actual, 1), parts, k), sizes, real)
            for name, p in preds.items()]
    rows.extend(result(name, sizes*r, lot_oracle(r, sizes, actual), sizes, real)
                for name, r in lots.items())
    return rows, dict(training_months=sorted(tr[DATE].dt.strftime('%Y-%m').unique()),
                      seconds=perf_counter()-start, diagnostics=diagnostics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', default='v2', help='New run directory name under direct/')
    args = parser.parse_args()
    if not args.run.isascii() or not args.run.replace('-', '').replace('_', '').isalnum():
        parser.error('Use an alphanumeric run name, optionally with hyphens/underscores')
    torch.set_num_threads(CONFIG['threads'])
    torch.use_deterministic_algorithms(True)
    fcfg, vcfg, data = Path('configs/frozen.json'), Path('configs/v7.json'), Path('datos')
    frozen, v7 = [json.loads(p.read_text()) for p in (fcfg, vcfg)]
    frame, fields = load(data)
    if sorted(frame[DATE].dt.strftime('%Y-%m').unique()) != [f'2025-0{i}' for i in range(5, 9)]:
        raise ValueError('La historia debe contener únicamente mayo–agosto de 2025')
    folds = [(protocol, m, i, j) for protocol in ('rolling', 'embargo')
             for m, i, j in splits(frame[DATE], protocol)]
    if [(p, m) for p, m, _, _ in folds] != FOLDS:
        raise ValueError('Folds no coinciden con la validación congelada')
    out = OUT / args.run
    out.mkdir(parents=True, exist_ok=False)
    files = [Path(__file__), fcfg, vcfg, data/'entrenamiento.csv', data/'diccionario.xlsx',
             Path('scripts/competitive.py'), *[Path('src/tadq')/p for p in
                 ('data.py', 'evaluation.py', 'research/v7.py', 'research/regime.py')]]
    manifest = dict(config=CONFIG, model_seed=frozen['seed'], partition_seeds=frozen['partition_seeds'],
                    folds=FOLDS, torch=torch.__version__, hashes={str(p): sha(p) for p in files})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    rows = []
    for protocol, month, i, j in folds:
        values, info = run_fold(frame.loc[i], frame.loc[j], fields, frozen, v7)
        key = dict(protocol=protocol, month=month)
        fold_rows = [key | r for r in values]
        (out/f'{protocol}-{month}.json').write_text(
            json.dumps(key | info | dict(metrics=fold_rows), indent=2) + '\n', encoding='utf-8')
        rows.extend(fold_rows)
        print(protocol, month, round(info['seconds'], 1), flush=True)
    pd.DataFrame(rows, columns=COLS).to_csv(out/'fold_metrics.csv', index=False)


if __name__ == '__main__':
    main()
