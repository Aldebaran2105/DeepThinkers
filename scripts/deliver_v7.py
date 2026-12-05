"""Freeze the selected/challenger pipeline. Local only; never submits to Kaggle."""
import argparse
import json
from pathlib import Path
import subprocess
from time import perf_counter

import joblib
import numpy as np
import pandas as pd

from tadq.data import DATE, LOT, VALUE, load_competition, require, sha
from tadq.delivery import counts, validate_csv
from tadq.research.v7 import fit_models, infer


def main():
    p=argparse.ArgumentParser();p.add_argument('--benchmark',type=Path,required=True);p.add_argument('--artifacts',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    decision=json.loads((a.benchmark/'decision.json').read_text()); method=decision['selected'] or decision['challenger']
    config=Path('configs/v7.json'); cfg=json.loads(config.read_text()); frozen=json.loads(Path('configs/frozen.json').read_text())
    data=Path('datos'); template=data/'plantilla_envio_reto3.csv'; mapping=data/'mapa_lotes_reto3.csv'
    require(not a.out.exists(),'Ya existe el CSV')
    train,test,fields,labels=load_competition(data,frozen['competition'])
    require(test[DATE].nunique()==1,'Un solo corte objetivo')
    training=perf_counter(); b=fit_models(train,fields,cfg); fit_seconds=perf_counter()-training
    a.artifacts.mkdir(parents=True); a.out.parent.mkdir(parents=True,exist_ok=True)
    model=a.artifacts/'model.joblib'; joblib.dump(b,model)
    sheet=pd.read_csv(template,dtype={LOT:'string'}); time=perf_counter(); probs,q=infer(joblib.load(model),test,method)
    vals=counts(probs,labels,sheet[LOT]); score_seconds=perf_counter()-time
    sheet.assign(**{VALUE:vals}).to_csv(a.out,mode='x',index=False,lineterminator='\n')
    validate_csv(a.out,template,mapping)
    v6=Path('submissions/final_primary.csv')
    v6_sha=json.loads(Path('artifacts/final-v1/manifest.json').read_text())['outputs']['v6']['sha256']
    require(sha(v6)==v6_sha,'v6 original no coincide con su manifiesto')
    d=vals-pd.read_csv(v6).set_index(LOT).loc[sheet[LOT],VALUE].to_numpy()
    master=pd.read_csv(a.benchmark/'experiment_master.csv').set_index('method')
    inputs=[data/name for name in ('entrenamiento.csv','prueba.csv','diccionario.xlsx','mapa_lotes_reto3.csv','plantilla_envio_reto3.csv')]
    meta=dict(method=method,selection=decision,rate=float(probs.mean()),total=int(vals.sum()),quality=q,
              historical=json.loads(master.loc[method].to_json()),lot_sd=float(np.std(vals)),delta_v6=d.tolist(),
              delta_v6_total=int(d.sum()),lot_ids=list(sheet[LOT]),model_sha256=sha(model),csv_sha256=sha(a.out),
              fit_seconds=fit_seconds,score_seconds=score_seconds,history=sorted(train[DATE].dt.strftime('%Y-%m').unique()),
              inputs={str(f):sha(f) for f in inputs},source={str(f):sha(f) for f in [config,Path(__file__),*Path('src/tadq').rglob('*.py')]},
              benchmark_sha=sha(a.benchmark/'experiment_master.csv'),code_ref=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
              official_score=None)
    (a.artifacts/'manifest.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
    print(method,meta['total'],meta['rate'],q,round(fit_seconds,2),sha(a.out),flush=True)


if __name__=='__main__': main()
