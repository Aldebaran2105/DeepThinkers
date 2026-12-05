"""Four-axis Pareto comparison where all candidates share the stress suite."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--summary',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    m=pd.read_csv(a.summary/'experiment_master.csv')
    m=m[(m.phase=='T008')&(m.validation_protocol=='rolling')].set_index('method')
    stress=pd.read_csv(a.summary/'stress_summary.csv').set_index('method')
    row=[]
    for model,name,complexity in [('v6','v6',1),('median_uniform','median_uniform',0),('v6_median_l1.0','v6_median',2)]:
        row.append(dict(model=model,mean_MAE=m.loc[model,'mean_MAE'],worst_MAE=m.loc[model,'worst_MAE'],
                        stress_regret=stress.loc[name,'stress_score'],complexity=complexity))
    frame=pd.DataFrame(row)
    x=frame.iloc[:,1:].to_numpy()
    frame['pareto']=[not np.any(np.all(x<=v,axis=1)&np.any(x<v,axis=1)) for v in x]
    frame.to_csv(a.out,index=False,mode='x')


if __name__=='__main__': main()
