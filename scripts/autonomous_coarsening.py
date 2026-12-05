"""Check sensitivity of empirical contamination constraints to sparse cells."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import json

from competitive import load
from run_autonomous import histogram
from tadq.data import DATE, Y, sha
from tadq.evaluation import splits
from tadq.research.autonomous import contamination_interval, minimum_contamination


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--out',type=Path,required=True); args=parser.parse_args()
    path=Path('configs/autonomous/screen.json'); data=Path('datos'); cfg=json.loads(path.read_text())
    frame,_=load(data); rows=[]
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],protocol):
            tr,va=frame.loc[i],frame.loc[j]; y=tr[Y].to_numpy(); views={}
            for name,cols in cfg['views'].items():
                cut=tr[cols].median(); k=3**len(cols)
                def code(f):
                    a=f[cols]; return np.where(a.isna(),2,a.gt(cut)) @ (3**np.arange(len(cols)))
                s,t=code(tr),code(va)
                # Source-only coarsening: merge <1% source cells into the modal cell.
                h=histogram(s,k); mapping=np.where(h<.01,h.argmax(),np.arange(k))
                views[name]=tuple(histogram(z,k) for z in (mapping[s[y==0]],mapping[s[y==1]],mapping[t]))
            sets=list(views.values())
            for eps in cfg['contamination']:
                bounds=[contamination_interval(*v,eps) for v in sets]
                lo,hi=(max(b[0] for b in bounds),min(b[1] for b in bounds)) if all(bounds) else (1,0)
                rows.append(dict(protocol=protocol,month=month,eps=eps,lower=(1-eps)*lo if lo<=hi else None,
                                 upper=(1-eps)*hi+eps if lo<=hi else None,
                                 **{f'required_{int(r*100)}':minimum_contamination(sets,r) for r in (.18,.20,.28)}))
    args.out.mkdir(parents=True)
    pd.DataFrame(rows).to_csv(args.out/'contamination_coarsened.csv',index=False,mode='x')
    (args.out/'fingerprints.json').write_text(json.dumps({p.as_posix():sha(p) for p in
        [path,Path(__file__),Path('src/tadq/research/autonomous.py'),Path('scripts/run_autonomous.py'),data/'entrenamiento.csv',data/'diccionario.xlsx']},indent=2))


if __name__=='__main__': main()
