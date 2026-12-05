"""Cheap diagnostics with cached T002 weights; no refits or official inference."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit

from competitive import load
from tadq.data import DATE, Y, sha
from tadq.delivery import design
from tadq.data import CATS
from tadq.evaluation import metrics, partitions, reconcile
from tadq.models import prepare


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    data=Path('datos'); frame,fields=load(data)
    source=Path('experiments/t002/e023-e028-v4/results.json')
    cache=json.loads(source.read_text()); hashes={k.replace('\\','/'):v for k,v in cache['sources'].items()}
    if any(sha(data/n)!=hashes['datos/'+n] for n in ('entrenamiento.csv','diccionario.xlsx')):
        raise ValueError('Train incompatible con caché T002')
    months=frame[DATE].dt.strftime('%Y-%m')
    subsets={m:frame.loc[months.eq(m)] for m in months.unique()}
    seeds=json.loads(Path('configs/frozen.json').read_text())['partition_seeds']
    rows=[]
    for protocol, folds in cache['results'].items():
        for month, result in folds.items():
            meta=result['propensity']; history=list(meta['offsets']); zmonth=[d[:7] for d in history]
            train=pd.concat([subsets[d] for d in zmonth]); val=subsets[month]
            prep=design(fields)
            prep.fit(prepare(train[list(fields)],CATS,'logistic'))
            b=np.array([meta['coefficients'][n][1] for n in prep.get_feature_names_out()])
            offsets=np.array([meta['offsets'][d] for d in history])
            z=prep.transform(prepare(val[list(fields)],CATS,'logistic'))@b
            pp=expit(z+np.median(offsets))
            # Quantile distance on a single scorers' linear predictor, no labels of new month.
            quantiles=np.linspace(.05,.95,19); target=np.quantile(z,quantiles)
            ref=np.array([np.quantile(prep.transform(prepare(subsets[d][list(fields)],CATS,'logistic'))@b,quantiles)
                          for d in zmonth])
            dist=np.mean(abs(ref-target),axis=1)
            weights=np.exp(-dist/.05); weights=weights/weights.sum()
            sets=list(partitions(len(val),20,seeds)); y=val[Y].to_numpy()
            methods={'v6':pp, 'similarity_mean_offset':expit(z+weights@offsets),
                     'last_two_offsets':expit(z+np.median(offsets[-2:]))}
            for i,d in enumerate(zmonth):
                mask=np.arange(len(history))!=i
                if mask.any(): methods['drop_offset_'+d]=expit(z+np.median(offsets[mask]))
            for name,q in methods.items():
                out=metrics(y,q,sets,20,probability=False);out.pop('partitions')
                rows.append(dict(protocol=protocol,month=month,method=name,offset_history=';'.join(zmonth),
                                 similarity_weights=';'.join(f'{w:.6f}' for w in weights),**out))
            for name,q in [('oracle_uniform',np.full(len(y),y.mean())),('oracle_composition',reconcile(pp,y.mean(),1))]:
                out=metrics(y,q,sets,20,probability=False);out.pop('partitions')
                sizes=np.bincount(sets[0][1]); var=np.var(q-y)
                partition_sd=np.sqrt(sizes*(len(y)-sizes)/(len(y)-1)*var)
                rows.append(dict(protocol=protocol,month=month,method=name,
                                 gaussian_partition_mae=np.sqrt(2/np.pi)*partition_sd.mean(),**out))
    pd.DataFrame(rows).to_csv(a.out,mode='x',index=False)


if __name__=='__main__': main()
