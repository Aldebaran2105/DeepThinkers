"""Label-aware diagnostics only. Never supplies rates or group selection."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.kernel_approximation import RBFSampler

from max_segment import CONFIGS, CFG, DATA, DATE, Y, groups, load, splits
from tadq.research.v7 import fit_design, matrix


def run(path):
    _,v7,fr,view,_=[json.loads(p.read_text()) for p in CONFIGS]
    cfg=json.loads(CFG.read_text())
    frame,fields=load(DATA); rows=[]
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],protocol):
            tr,va=frame.loc[i],frame.loc[j]; card=tr.MTOUSO_TARJETA_RCC; cut=card[card>0].median()
            d=fit_design(tr,fields,v7); a,b=(matrix(d,f)[0] for f in (tr,va)); x,z=[],[]
            for cols in view['views'].values():
                ix=[d['nums'].index(c) for c in cols]; ix += [p+len(d['nums']) for p in ix]
                rff=RBFSampler(gamma=.5/len(cols),n_components=32,random_state=fr['seed']); x.append(rff.fit_transform(a[:,ix])); z.append(rff.transform(b[:,ix]))
            x,z=np.column_stack(x),np.column_stack(z)
            g,h=groups(tr,cut),groups(va,cut); y,t=tr[Y].to_numpy(),va[Y].to_numpy()
            for date in sorted(tr[DATE].unique()):
                for k in range(5):
                    source=[(g==k)&tr[DATE].eq(date).to_numpy()&(y==c) for c in (0,1)]; target=[(h==k)&(t==c) for c in (0,1)]
                    if min(s.sum() for s in source+target)<cfg['min_class']: continue
                    mu=[x[s].mean(0) for s in source]; nu=[z[s].mean(0) for s in target]
                    sep=mu[1]-mu[0]; norm=np.linalg.norm(sep)
                    for c in (0,1):
                        delta=nu[c]-mu[c]
                        rows.append(dict(protocol=protocol,month=month,source=str(date)[:10],group=k,y_class=c,source_n=source[c].sum(),
                                         target_n=target[c].sum(),source_sep=norm,target_sep=np.linalg.norm(nu[1]-nu[0]),
                                         drift_norm=np.linalg.norm(delta),drift_projected_rate=(delta@sep)/max(1e-12,norm**2)))
    pd.DataFrame(rows).to_csv(path,index=False,mode='x')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);run(p.parse_args().out)
