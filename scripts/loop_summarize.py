"""Summarize completed local runs; refuse partial five-fold panels."""
from pathlib import Path

import numpy as np
import pandas as pd


REPORT = Path('reports/autonomous_final_loop')
WORK = Path('experiments/autonomous_final_loop')
KEYS = ['protocol','month']
EXPECTED = {('rolling','2025-06'),('rolling','2025-07'),('rolling','2025-08'),('embargo','2025-07'),('embargo','2025-08')}


def check(data):
    actual=set(data[KEYS].itertuples(index=False,name=None))
    if actual!=EXPECTED:
        raise RuntimeError(f'Panel incompatible; faltan {sorted(EXPECTED-actual)}, sobran {sorted(actual-EXPECTED)}')


def main():
    fold=pd.read_csv(WORK/'projection/folds.csv'); integer=pd.read_csv(WORK/'integer/integer.csv'); rows=[]
    observed=fold[fold.scenario.eq('observed')].copy()
    check(fold); check(integer)
    obs=integer[integer.scenario.eq('observed') & integer['sample'].eq('fold')]
    pc=integer[integer.scenario.eq('observed') & integer['sample'].eq('paired')]
    for it, all_folds, sim in [(2,observed,None),(4,obs,pc)]:
        for name,g in all_folds.groupby('method'):
            check(g)
            avg=g.groupby('protocol').mae.mean(); roll=g[g.protocol.eq('rolling')]; normal=roll[~roll.month.eq('2025-07')]; shock=roll[roll.month.eq('2025-07')]
            sim_mae=(g if sim is None else sim[sim.method.eq(name)]).mae14.mean()
            rows.append(dict(iteration=3 if name.startswith('orthogonal') else it,method=name,rolling=avg['rolling'],embargo=avg['embargo'],
                             normal=normal.mae.mean(),shock=shock.mae.mean(),mean_mae14=sim_mae,
                             status='retained_champion' if name=='ebm_cap' else 'not_promoted'))
    pd.DataFrame(rows).sort_values(['iteration','method']).to_csv(REPORT/'experiment_master.csv',index=False)
    base=fold[fold.method.eq('ebm_cap')]; conditions=base[base.scenario.isin(['low_demand','shock_intercept'])]
    rates=conditions.pivot(index=KEYS,columns='scenario',values='actual')
    n=base[base.scenario.eq('observed')].set_index(KEYS); n=np.rint(n.bias_count/(n.rate-n.actual))
    if not np.isfinite(n).all() or (n<=0).any():
        raise RuntimeError('No se puede validar el tamaño de la cartera desde los agregados')
    rates['N']=n.astype(int)
    rates['min_worst_mae']=(rates.shock_intercept-rates.low_demand).abs()*n/40
    rates['principal_worst_mae']=conditions.groupby(KEYS).mae.max()
    rates.to_csv(WORK/'indistinguishable_worlds.csv')


if __name__=='__main__':
    main()
