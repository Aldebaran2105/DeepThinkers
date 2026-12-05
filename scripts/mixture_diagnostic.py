"""July-only diagnostic. A single OOT reference is not a temporal mixture."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from tadq.benchmark import save
from tadq.data import CATS, DATE, Y, load_competition, sha
from tadq.evaluation import historical, metrics, partitions, reconcile
from tadq.models import fit_model, inputs, predict
from tadq.research.mixture import compatible_prevalence


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('La salida ya existe')
    path = Path('configs/frozen.json')
    cfg = json.loads(path.read_text(encoding='utf-8'))
    data, _, fields, _ = load_competition(Path('datos'), cfg['competition'])
    target = pd.Timestamp(cfg['development_end'])
    history = data[data[DATE] < target]
    ref_date = history[DATE].max()
    fit, ref = history[history[DATE] < ref_date], history[history[DATE] == ref_date]
    val = data[data[DATE] == target]
    model, vocab = fit_model('logistic', inputs(fit, fields), fit[Y], CATS, cfg)
    rp, vp = (predict(model, vocab, 'logistic', inputs(g, fields), CATS) for g in [ref, val])
    k = cfg['competition']['lots']
    parts = list(partitions(len(val), k, cfg['partition_seeds']))
    anchor = historical(history, cfg['recency_decay'])['median']
    rows = []
    for bins in [5, 10, 20]:
        edges = np.r_[0, np.unique(np.quantile(rp, np.linspace(0, 1, bins + 1)[1:-1])), 1]

        def hist(scores):
            counts = np.histogram(scores, edges)[0]
            return counts / counts.sum()

        h = [hist(rp[ref[Y].to_numpy() == i]) for i in [0, 1]]
        for tolerance in [.01, .03]:
            m = compatible_prevalence(h, [0, 1], hist(vp), tolerance)
            width = m['high'] - m['low']
            for method, weight in [('anchor', 0.), ('half', .5), ('mixture', 1.),
                                   ('guardrail', .5 if width <= .10 and m['l1_error'] <= .05 else 0.)]:
                rate = (1 - weight) * anchor + weight * m['midpoint']
                pred = reconcile(vp, rate, 1)
                score = metrics(val[Y].to_numpy(), pred, parts, k)
                rows.append(dict(bins=bins, tolerance=tolerance, method=method, alpha=weight, rate=rate,
                                 mae=score['mae'], abs_rate_error=score['abs_rate_error'], **m))
    save(args.out, dict(config_sha=sha(path), reference=str(ref_date.date()), validation=str(target.date()), results=rows))
    print([(r['bins'], r['tolerance'], round(r['low'], 3), round(r['high'], 3), round(r['mae'], 2))
           for r in rows if r['method'] == 'mixture'])


if __name__ == '__main__':
    main()
