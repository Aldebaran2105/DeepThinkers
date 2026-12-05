"""Export aggregate comparison and a compact defense figure."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd


def main():
    p = argparse.ArgumentParser()
    p.add_argument('runs', nargs='+', type=Path)
    p.add_argument('--out', required=True, type=Path)
    args = p.parse_args()
    if args.out.exists():
        p.error('La ruta de salida ya existe')
    rows = []
    for path in args.runs:
        run = json.loads(path.read_text(encoding='utf-8'))
        for month, fold in run['results'].items():
            for name, m in fold['models'].items():
                rows.append(dict(run=path.stem, stage=run['stage'], protocol=run['protocol'], month=month,
                                 model=name, **{k: v for k, v in m.items() if k != 'partitions'}))
    table = pd.DataFrame(rows)
    rolling = table[table.protocol.eq('rolling')]
    cats = ['E000_median', 'E002_catboost_PCC', 'E016_median_l1', 'E017_oracle_l1']
    wide = rolling[rolling.model.isin(cats)].pivot(index='month', columns='model', values='mae')
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(11, 4), layout='constrained')
    wide.rename(columns=dict(zip(cats, ['Mediana', 'CatBoost PCC', 'Mediana + composición', 'Oráculo'])))\
        .plot.bar(ax=ax, rot=0, ylabel='MAE (clientes/lote)', xlabel='Corte')
    cat = rolling[rolling.model.eq('E002_catboost_PCC')].set_index('month')
    cat[['actual_rate', 'rate']].mul(100).rename(columns={'actual_rate': 'Real', 'rate': 'PCC'})\
        .plot(marker='o', ax=bx, ylabel='Prevalencia (%)', xlabel='Corte')
    args.out.mkdir(parents=True)
    table.to_csv(args.out / 'metrics.csv', index=False)
    fig.savefig(args.out / 'mae-y-prevalencia.png', dpi=150)


if __name__ == '__main__':
    main()
