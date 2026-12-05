"""Produce aggregate, protocol-separated T002 comparison tables."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def main():
    p = argparse.ArgumentParser()
    p.add_argument('run', type=Path)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    run = json.loads(args.run.read_text(encoding='utf-8'))
    data, transitions = [], []
    for protocol, folds in run['results'].items():
        previous = None
        for month, detail in folds.items():
            for name, metrics in detail['scores'].items():
                data.append(dict(protocol=protocol, month=month, method=name, **metrics))
            coefficients = detail['propensity']['coefficients']
            if previous is not None:
                previous_month, other = previous
                # Standardized coordinates shift slightly across folds; compare ranks/angles,
                # not coefficient magnitudes interpreted in original units.
                common = sorted(set(coefficients) & set(other))
                a, b = [np.asarray([m[key] for key in common]) for m in (other, coefficients)]
                for j, model in enumerate(('ordinary', 'shared')):
                    u, v = a[:, j], b[:, j]
                    transitions.append(dict(protocol=protocol, reference=previous_month, target=month,
                                            model=model, common_features=len(common),
                                            cosine=float(np.dot(u, v) / (np.linalg.norm(u)*np.linalg.norm(v)))))
            previous = month, coefficients
    args.out.mkdir(parents=True)
    table = pd.DataFrame(data)
    table.to_csv(args.out / 'monthly.csv', index=False, mode='x')
    table.groupby(['protocol', 'method']).mae.agg(['mean','max']).to_csv(
        args.out / 'macro_mae.csv', mode='x')
    pd.DataFrame(transitions).to_csv(args.out / 'coef_stability.csv', index=False, mode='x')


if __name__ == '__main__':
    main()
