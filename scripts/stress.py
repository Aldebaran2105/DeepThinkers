"""Development-only perturbations on the July fold. Not a selection step."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from tadq.benchmark import save
from tadq.data import CATS, DATE, Y, load_competition, sha
from tadq.evaluation import historical, metrics, partitions, reconcile
from tadq.models import fit_model, inputs, predict


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--config', type=Path, default=Path('configs/frozen.json'))
    args = parser.parse_args()
    if args.out.exists():
        parser.error('La salida ya existe')
    cfg = json.loads(args.config.read_text(encoding='utf-8'))
    tr, _, features, _ = load_competition(Path('datos'), cfg['competition'])
    date = pd.Timestamp(cfg['development_end'])
    fit, val = tr[tr[DATE] < date], tr[tr[DATE] == date]
    x, y = inputs(val, features).reset_index(drop=True), val[Y].to_numpy()
    train_x = inputs(fit, features)
    model, vocab = fit_model('logistic', train_x, fit[Y], CATS, cfg)
    base = historical(fit, cfg['recency_decay'])['median']
    rng = np.random.default_rng(cfg['seed'])
    n = len(x)
    scenarios = [('original', x, y, 20), ('10_lots', x, y, 10), ('80_lots', x, y, 80)]
    for name, weights in [('covariate', np.where(x.NROENT_USO_TARJ_RCC.gt(0), 2., 1.)),
                          ('label', np.where(y == 1, .5, 1.))]:
        idx = rng.choice(n, size=n, replace=True, p=weights / weights.sum())
        scenarios.append((name, x.iloc[idx], y[idx], 20))
    perturbed = y.copy()
    perturbed[(y == 1) & x.NROENT_USO_TARJ_RCC.gt(0).to_numpy() & (rng.random(n) < .35)] = 0
    scenarios.append(('concept', x, perturbed, 20))
    for name, cols, frac, value in [
        ('missing', ['INGRESO', 'MONTO_DESEMBOLSADO_ENT', 'ANTIGUEDAD_PRIMER_DESEM_ENT'], .2, np.nan),
        ('outliers', ['RATIOSALDO_RCC_3M'], .005, 100000.),
        ('unseen', ['NIVEL_EDUCATIVO'], .05, '__NEW__'),
    ]:
        xx = x.copy()
        xx.loc[rng.random(n) < frac, cols] = value
        scenarios.append((name, xx, y, 20))
    # Availability stress retrains on the permitted fields, rather than deeming a missing feed zero.
    reduced = [c for c in features if not ('_RCC' in c or c == 'ANTIGÜEDAD_SF')]
    reduced_model, reduced_vocab = fit_model('logistic', inputs(fit, reduced), fit[Y], CATS, cfg)
    results = {}
    for name, xx, yy, k in scenarios + [('no_rcc', inputs(val, reduced), y, 20)]:
        active, vv = (reduced_model, reduced_vocab) if name == 'no_rcc' else (model, vocab)
        p = predict(active, vv, 'logistic', xx, CATS)
        parts = list(partitions(len(xx), k, cfg['partition_seeds']))
        results[name] = {method: metrics(yy, q, parts, k) for method, q in
                         [('pcc', p), ('anchor', np.full(len(xx), base)), ('composition', reconcile(p, base, 1))]}
    save(args.out, dict(fold=str(date.date()), config_sha=sha(args.config), seed=cfg['seed'], results=results))
    print({s: {m: round(r['mae'], 2) for m, r in methods.items()} for s, methods in results.items()})


if __name__ == '__main__':
    main()
