"""Historical micro screen: fixed v7 macro, nested OOT ensemble, local scratch TabM-like."""
import argparse
import json
import os
import platform
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter


ROOT = Path('experiments/maximum_predictive/micro')
PROTOCOL = ROOT / 'protocol.json'
CFG = json.loads(PROTOCOL.read_text(encoding='utf-8'))
THREADS = CFG['threads']
for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[key] = str(THREADS)
for path in ('src', 'artifacts/acceleration/deps-ebm', 'artifacts/acceleration/deps-torch'):
    sys.path.insert(0, str(Path(path).resolve()))

import numpy as np
import pandas as pd
import torch
from interpret.glassbox import ExplainableBoostingClassifier
from joblib import parallel_config
from scipy.special import expit, logit
from threadpoolctl import threadpool_limits
from torch import nn
from torch.nn import functional as F

from accel_multiview import family, train as train_attention
from competitive import load
from run_v8 import evaluate
from tadq.data import DATE, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, splits
from tadq.research.accel_micro import eligible_oot
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate, fit_design, matrix, quality, transport


NAMES = tuple(CFG['stack_inputs'])
PRIOR = np.array(CFG['stack_prior'])
BASE = ('v7_full', 'ebm', 'attention_full', 'tabm_lite', 'ensemble_fixed')


class BatchEnsembleLinear(nn.Module):
    """Shared weight with member-specific input/output scales and output bias."""

    def __init__(self, n, d, k):
        super().__init__()
        self.linear = nn.Linear(n, d, bias=False)
        self.r = nn.Parameter(torch.randint(0, 2, (k, n)).float().mul_(2).sub_(1))
        self.s = nn.Parameter(torch.ones(k, d))
        self.b = nn.Parameter(torch.zeros(k, d))

    def forward(self, x):
        return self.linear(x * self.r) * self.s + self.b


class TabMLite(nn.Module):
    """Local TabM-style tabular MLP; neither imported TabM nor pretrained."""

    def __init__(self, n, rate, cfg):
        super().__init__()
        k, d = cfg['members'], cfg['width']
        layers = []
        for j in range(cfg['blocks']):
            layers += [BatchEnsembleLinear(n if j == 0 else d, d, k), nn.ReLU()]
        self.blocks = nn.Sequential(*layers)
        self.w = nn.Parameter(torch.empty(k, d))
        nn.init.uniform_(self.w, -d**-.5, d**-.5)
        self.intercept = nn.Parameter(torch.full((k,), float(logit(rate))))

    def forward(self, x):
        return (self.blocks(x[:, None, :]) * self.w).sum(dim=-1) + self.intercept

    @torch.inference_mode()
    def predict(self, x):
        return torch.cat([self(t).sigmoid().mean(dim=1) for t in x.split(2048)]).numpy()


def fit_tabm(x, y, seed):
    cfg = CFG['tabm_lite']
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    model = TabMLite(x.shape[1], y.mean(), cfg)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg['lr'], weight_decay=cfg['weight_decay'])
    t = torch.as_tensor(y, dtype=torch.float32)
    for _ in range(cfg['epochs']):
        index = rng.permutation(len(x))
        for start in range(0, len(x), cfg['batch']):
            i = index[start:start + cfg['batch']]
            z = model(x[i])
            loss = F.binary_cross_entropy_with_logits(z, t[i, None].expand_as(z))
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
    return model.eval()


def fit_bank(train, fields, v7, ecfg, seed):
    y = train[Y].to_numpy()
    g, _ = pd.factorize(train[DATE].dt.to_period('M'), sort=True)
    d = fit_design(train, fields, v7)
    a = np.column_stack(matrix(d, train))
    beta, alpha = fit_shared(a, y, g, c=v7['C'])
    ebm = ExplainableBoostingClassifier(**ecfg['ebm'], random_state=seed, n_jobs=THREADS)
    with parallel_config(backend='threading'):
        ebm.fit(a, y)
    x = torch.as_tensor(a, dtype=torch.float32)
    k = len(d['nums'])
    views = {}
    for j, name in enumerate(d['nums']):
        views.setdefault(family(name), []).extend([j, j + k])
    views.setdefault('other', []).extend(range(2 * k, x.shape[1]))
    attention = train_attention(x, y, g, list(views.values()), seed, False)
    tabm = fit_tabm(x, y, seed)
    rates = np.bincount(g, weights=y) / np.bincount(g)
    return dict(d=d, beta=beta, alpha=alpha, rates=rates, ebm=ebm, attention=attention, tabm=tabm)


def log_odds(p):
    return logit(np.clip(np.asarray(p, dtype=float), 1e-12, 1 - 1e-12))


def stack_matrix(scores):
    a = np.column_stack([scores[n] for n in NAMES])
    return a - a.mean(axis=0)


def infer(bank, frame, v7):
    require(Y not in frame, 'La inferencia recibe solo X')
    x = np.column_stack(matrix(bank['d'], frame))
    t = torch.as_tensor(x, dtype=torch.float32)
    z, alpha = x @ bank['beta'], bank['alpha']
    guard = quality(bank['d'], frame, v7)['weight']
    rate = controlled_rate(bank['rates'], transport(z, alpha), guard, v7['composition_cap'], .12)
    scores = dict(v7_full=z + np.median(alpha), ebm=bank['ebm'].decision_function(x),
                  attention_full=log_odds(bank['attention'].predict(t)[0]), tabm_lite=log_odds(bank['tabm'].predict(t)))
    scores['ensemble_fixed'] = stack_matrix(scores) @ PRIOR
    return scores, rate, guard


def parts_for(n, frozen):
    return list(partitions(n, frozen['competition']['lots'], frozen['partition_seeds']))


def choose_weights(oot, k):
    if len(oot) < CFG['minimum_oot_months']:
        return PRIOR.copy(), 'fixed_insufficient_oot', []
    # Same two-stage reconciled oracular composition metric as the exported benchmark.
    ref = [(stack_matrix(s), rate, y.mean(), guard, [(lot, aggregate(y, lot, k)) for _, lot, _ in parts])
           for s, y, rate, guard, parts in oot]
    q = round(1 / CFG['stack_simplex_step'])
    rows = []
    for i in range(q + 1):
        for j in range(q + 1 - i):
            w = np.array([i, j, q - i - j]) / q
            monthly = []
            for x, rate, truth_rate, guard, lots in ref:
                p = reconcile(reconcile(expit(x @ w), rate, guard), truth_rate, 1)
                monthly.append(float(np.mean([abs(aggregate(p, lot, k) - real).mean() for lot, real in lots])))
            penalty = float(np.square(w - PRIOR).sum() * CFG['stack_penalty'])
            rows.append(dict(weights=w.tolist(), monthly_oracle_mae=monthly, penalty=penalty,
                             objective=float(np.mean(monthly)) + penalty))
    best = min(rows, key=lambda r: (r['objective'], r['penalty'], r['weights']))
    return np.array(best['weights']), 'oot_fitted', rows


def measure(scores, y, rate, guard, parts, names):
    rows = []
    for name in names:
        p = reconcile(expit(scores[name]), rate, guard)
        require(abs(p.mean() - rate) < 1e-10, 'No se conservó la macro')
        rows.append(dict(method=name, **evaluate(y, p, parts)))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, default=ROOT / 'run-v1')
    out = ap.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(THREADS)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    data = Path('datos')
    cfgs = list(map(Path, ('configs/v7.json', 'configs/frozen.json', 'configs/acceleration/micro.json')))
    v7, fr, ecfg = [json.loads(p.read_text(encoding='utf-8')) for p in cfgs]
    reference = Path('experiments/v7-summary-v2/fold_metrics.csv')
    files = [Path(__file__), PROTOCOL, reference, *cfgs, data/'entrenamiento.csv', data/'diccionario.xlsx']
    files += list(map(Path, ('scripts/accel_multiview.py', 'scripts/competitive.py', 'scripts/run_v8.py',
                            'src/tadq/data.py', 'src/tadq/evaluation.py', 'src/tadq/models.py',
                            'src/tadq/research/accel_micro.py', 'src/tadq/research/accel_repr.py',
                            'src/tadq/research/v7.py', 'src/tadq/research/regime.py',
                            'src/tadq/research/competitive.py')))
    manifest = dict(hashes={p.as_posix(): sha(p) for p in files}, seed=fr['seed'],
                    partition_seeds=fr['partition_seeds'], device='cpu', python=platform.python_version(),
                    packages={p: version(p) for p in ('torch', 'interpret-core', 'numpy', 'pandas', 'scipy',
                                                     'scikit-learn', 'joblib', 'threadpoolctl')})
    require(manifest['packages']['interpret-core'] == ecfg['ebm_version'], 'Cambió interpret-core')
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    ref = pd.read_csv(reference).query("method == 'v7_full'").set_index(['protocol', 'month'])
    frame, fields = load(data)
    periods = frame[DATE].dt.strftime('%Y-%m')
    months = sorted(periods.unique())
    require(months == ['2025-05', '2025-06', '2025-07', '2025-08'], 'Fuera de historia permitida')
    plan = {(p, m): (tr, te) for p in ('rolling', 'embargo') for m, tr, te in splits(frame[DATE], p)}
    require(set(plan) == set(ref.index) and len(plan) == 5, 'La rejilla cambió')
    k = fr['competition']['lots']
    working, banks = {}, {}
    audit_rows, fitted_audit, fold_rows, timing, eligibility = [], {}, [], [], []
    with threadpool_limits(limits=THREADS):
        for (protocol, month), (tr, te) in plan.items():
            start = perf_counter()
            key = dict(protocol=protocol, month=month)
            hist = tuple(sorted(periods[tr].unique()))
            reuse = hist in banks
            if not reuse:
                banks[hist] = fit_bank(frame.loc[tr], fields, v7, ecfg, fr['seed'])
            fit_seconds = perf_counter() - start if not reuse else 0.
            target = frame.loc[te].drop(columns=Y)
            scores, rate, guard = infer(banks[hist], target, v7)
            # Commit the outer weights before using the outer labels in this fold.
            candidates = eligible_oot(month, hist, protocol, months)
            used = [c for c in candidates if c['eligible']]
            oot = []
            for c in used:
                inner_key = protocol, c['oot_month']
                itr, ite = plan[inner_key]
                require(not ((itr | ite) & ~tr).any() and list(sorted(periods[itr].unique())) == c['inner_train_months'],
                        'Etiquetas OOT no disponibles para este fold')
                oot.append(working[inner_key])
            weights, status, loss_grid = choose_weights(oot, k)
            scores['ensemble_oot'] = stack_matrix(scores) @ weights
            eligibility.append(key | dict(train_months=hist, candidates=candidates, status=status,
                                          used_months=[c['oot_month'] for c in used] if loss_grid else [],
                                          weights=dict(zip(NAMES, weights.tolist())), loss_grid=loss_grid, guard=guard))
            y = frame.loc[te, Y].to_numpy()
            parts = parts_for(len(y), fr)
            rows = [key | r for r in measure(scores, y, rate, guard, parts, (*BASE, 'ensemble_oot'))]
            require(all(abs(rows[0][m] - ref.loc[(protocol, month), m]) < 1e-8
                        for m in ('mae', 'rate', 'oracle_mae')), 'v7 no homologable')
            fold_rows.extend(rows)
            working[protocol, month] = scores, y, rate, guard, parts
            for h in hist:
                if (hist, h) not in fitted_audit:
                    block = frame.loc[tr & (periods == h)]
                    ya = block[Y].to_numpy()
                    zs, _, ga = infer(banks[hist], block.drop(columns=Y), v7)
                    fitted_audit[hist, h] = measure(zs, ya, float(ya.mean()), ga, parts_for(len(ya), fr), BASE)
                audit_rows.extend(key | dict(train_months=';'.join(hist), assessment_month=h, n=int((periods == h).sum()),
                                             stage='in_sample') | r for r in fitted_audit[hist, h])
            # Reconcile BLIND outputs to observed prevalence for an equal comparison with training rows.
            audit_rows.extend(key | dict(train_months=';'.join(hist), assessment_month=month, n=len(y),
                                         stage='oos_oracle') | r for r in measure(scores, y, float(y.mean()), guard, parts, BASE))
            timing.append(key | dict(train_months=';'.join(hist), reused_fit=reuse, fit_seconds=fit_seconds,
                                     seconds=perf_counter()-start))
            pd.DataFrame(rows).to_csv(out/f'{protocol}-{month}.csv', index=False)
            print(protocol, month, status, round(timing[-1]['seconds'], 2), flush=True)

    matched = []
    audited = pd.DataFrame(audit_rows)
    # Models on earlier folds in time provide genuine OOS; only the matching comparator
    # includes target labels. No August-trained comparator is created outside the five folds.
    for (protocol, month), (_, te) in plan.items():
        hist = tuple(m for m in months if m <= month)
        if (hist, month) not in fitted_audit:
            continue
        source = audited[(audited.protocol == protocol) & (audited.month == month) & (audited.stage == 'oos_oracle')]
        for r in fitted_audit[hist, month]:
            o = source[source.method == r['method']].iloc[0]
            cols = ('mae', 'auc', 'pr_auc', 'log_loss', 'brier', 'residual_var')
            matched.append(dict(protocol=protocol, month=month, method=r['method'], n=int(te.sum()),
                                in_sample_train=';'.join(hist)) |
                           {f'{stage}_{m}': v[m] for stage, v in [('in_sample', r), ('oos', o)] for m in cols} |
                           {f'delta_oos_minus_inside_{m}': o[m] - r[m] for m in cols})
    folds = pd.DataFrame(fold_rows)
    summaries = []
    for method, table in folds.groupby('method', sort=False):
        roll = table.query("protocol == 'rolling'")
        emb = table.query("protocol == 'embargo'")
        summaries.append(dict(method=method, folds=len(table), rolling_mae=roll.mae.mean(), embargo_mae=emb.mae.mean(),
                              rolling_oracle_mae=roll.oracle_mae.mean(), embargo_oracle_mae=emb.oracle_mae.mean(),
                              normal_mae=roll.loc[~roll.month.str.endswith('07'), 'mae'].mean(),
                              shock_mae=roll.loc[roll.month.str.endswith('07'), 'mae'].iloc[0],
                              oracle_mae=table.oracle_mae.mean(), auc=table.auc.mean(), pr_auc=table.pr_auc.mean()))
    for name, rows in [('fold_metrics', folds), ('runtime', timing), ('audit_in_sample_oos', audited),
                       ('audit_matched_month', matched), ('summary', summaries)]:
        pd.DataFrame(rows).to_csv(out/f'{name}.csv', index=False)
    (out/'oot_eligibility.json').write_text(json.dumps(eligibility, indent=2, allow_nan=False), encoding='utf-8')


if __name__ == '__main__':
    main()
