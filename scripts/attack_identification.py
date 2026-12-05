"""Known-world separation between recoverable directional drift and unidentified drift."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from attack_research import moment_directions


def run(out):
    d=np.array([.4,.3,.2]); cov=np.diag([.3,.6,.7]); hist=np.array([[.6,0,0],[0,.02,-.03]])
    rows=[]
    for amplitude in (.25,1.,4.):
        weights=moment_directions(cov,d,hist,.10,amplitude)
        for name,w in weights.items():
            np.testing.assert_allclose(w@d,1.,atol=1e-10)
            for regime,r,delta in [('pure',.28,np.zeros(3)),('historical_drift',.18,hist[0]*.25),
                                    ('unseen_drift',.18,np.array([0,.12,0])),('parallel_low',.15,.05*d),('parallel_high',.30,-.10*d)]:
                pred=w@(r*d+delta)
                rows.append(dict(regime=regime,lambda_=amplitude,method=name,truth=r,estimate=pred,error_pp=100*(pred-r),noise_proxy=w@cov@w))
    table=pd.DataFrame(rows)
    for regime,r in [('pure',.28),('parallel_low',.20),('parallel_high',.20)]:
        np.testing.assert_allclose(table.loc[table.regime.eq(regime),'estimate'],r,atol=1e-10)
    table.to_csv(out,index=False,mode='x')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);run(p.parse_args().out)
