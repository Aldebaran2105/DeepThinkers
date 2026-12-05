"""Freeze the two approved TADQ baselines only after independent reproduction."""
import argparse
import json
from pathlib import Path
from shutil import copyfileobj

import numpy as np
import pandas as pd

from tadq.data import VALUE, require, sha
from tadq.delivery import validate_csv


def copy_new(source, dest):
    with source.open('rb') as src, dest.open('xb') as out:
        copyfileobj(src,out)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--original',type=Path,required=True)
    p.add_argument('--replication',type=Path,required=True)
    p.add_argument('--benchmark',type=Path,required=True)
    p.add_argument('--data',type=Path,default=Path('datos'))
    p.add_argument('--artifacts',type=Path,required=True)
    p.add_argument('--out',type=Path,default=Path('submissions'))
    a=p.parse_args()
    original, replication=[json.loads((f/'manifest.json').read_text(encoding='utf-8')) for f in (a.original,a.replication)]
    require(original['fingerprints']==replication['fingerprints'] and original['history']==replication['history'] and
            original['config']==replication['config'], 'Reproducción con distinta información')
    require(all(sha(a.data/n)==h for n,h in original['fingerprints'].items()),'Entradas cambiaron')
    template,mapping=[a.data/x for x in ('plantilla_envio_reto3.csv','mapa_lotes_reto3.csv')]
    dests={k:a.out/n for k,n in [('v6','final_primary.csv'),('median','final_robust.csv')]}
    require(not any(d.exists() for d in dests.values()), 'Salidas finales ya existen')
    for key in dests:
        x,y=Path(original['candidates'][key]['path']),Path(replication['candidates'][key]['path'])
        require(sha(x)==sha(y)==original['candidates'][key]['sha256'], 'Los conteos enteros difieren')
        validate_csv(x,template,mapping); validate_csv(y,template,mapping)
    # Confirm study spans three rolling and two embargo folds before freezing.
    master=pd.read_csv(a.benchmark/'experiment_master.csv')
    ref=master[(master.phase=='T008')&master.method.isin(['v6','median_uniform'])&master.validation_protocol.isin(['rolling','embargo'])]
    cols=['MAE_Jun','MAE_Jul','MAE_Aug','mean_MAE','median_MAE','worst_MAE','J','stress_score']
    require(len(ref)==4 and ref[ref.validation_protocol=='rolling'][cols[:3]].notna().all().all(), 'Benchmark incompleto')
    model=a.original/'model.joblib'
    require(sha(model)==original['model_sha256'],'El modelo congelado cambió')
    a.artifacts.mkdir(parents=True)
    a.out.mkdir(parents=True,exist_ok=True)
    for key,d in dests.items():
        copy_new(Path(original['candidates'][key]['path']),d)
        validate_csv(d,template,mapping)
    copy_new(model,a.artifacts/'model.joblib')
    difference=pd.read_csv(dests['v6'])[VALUE]-pd.read_csv(dests['median'])[VALUE]
    final={**original,'benchmark_sha256':sha(a.benchmark/'experiment_master.csv'),
           'outputs':{k:{'path':str(d),'sha256':sha(d)} for k,d in dests.items()},
           'replication':'Independent full refit; identical CSV bytes',
           'retrospective':json.loads(ref[['method','validation_protocol',*cols]].to_json(orient='records')),
           'decision':'Retain v6 as central and the median as fallback. No validated third family.',
           'lot_difference':{'mean':float(difference.mean()),'mean_absolute':float(abs(difference).mean()),
                             'min':int(difference.min()),'max':int(difference.max()),'sd':float(np.std(difference))}}
    with (a.artifacts/'manifest.json').open('x',encoding='utf-8') as f:
        json.dump(final,f,indent=2)


if __name__=='__main__': main()
