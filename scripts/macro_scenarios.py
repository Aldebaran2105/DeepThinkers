"""Scenario decisions in rate space; not extra submission candidates."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from scipy.stats import norm


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    m=json.loads(a.manifest.read_text())
    base=m['candidates']['v6']['prevalence']
    size=m['candidates']['v6']['mean']/base  # approximately one balanced lot
    offsets=np.array([-.02,0,.03,.10])
    scenarios=np.clip(base+offsets,0,1)
    sigma=np.sqrt(size*scenarios*(1-scenarios))
    def risk(q):
        # Gaussian binomial approximation, deliberately independent of official labels.
        d=np.abs(q-scenarios)*size
        return 2*sigma*norm.pdf(d/sigma)+d*(2*norm.cdf(d/sigma)-1)
    lo,hi=scenarios[[0,-1]]
    best=np.array([risk(q)[i] for i,q in enumerate(scenarios)])
    def optimize(f): return minimize_scalar(f,method='bounded',bounds=(lo,hi),options={'xatol':1e-12}).x
    minimax=optimize(lambda q:risk(q).max())
    minimax_regret=optimize(lambda q:(risk(q)-best).max())
    rows=[]
    for w in (.10,.25,.40,.55):
        weights=np.array([.05,.85-w,.10,w])
        candidates={'v6':base,'median':m['candidates']['median']['prevalence'],
                    'scenario_mean':weights@scenarios,'mixture_mae_optimal':optimize(lambda q:weights@risk(q)),
                    'minimax':minimax,'minimax_regret':minimax_regret}
        for name,q in candidates.items():
            loss=risk(q)
            rows.append(dict(shock_weight=w,method=name,rate=q,low=loss[0],normal=loss[1],moderate=loss[2],
                             extreme=loss[3],weighted_loss=weights@loss,worst=loss.max(),max_regret=(loss-best).max()))
    pd.DataFrame(rows).to_csv(a.out,index=False,mode='x')


if __name__=='__main__': main()
