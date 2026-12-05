"""Run paired historical benchmarks or frozen official export (never submits)."""
import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

import joblib
import numpy as np
import pandas as pd

from competitive import load
from run_v7 import stress_cases
from run_v8 import evaluate
from tadq.data import DATE,Y,LOT,VALUE,load_competition,sha
from tadq.delivery import counts,validate_csv
from tadq.evaluation import aggregate,partitions,reconcile,splits,round_counts
from tadq.research.final_portfolio import fit,infer

ROOT=Path('configs/final_competitive_research'); DATA=Path('datos')
CONFIGS=[ROOT/'screen.json',*map(Path,['configs/v7.json','configs/frozen.json','configs/autonomous/screen.json','configs/acceleration/micro.json'])]


def simulate(y,bank,seed,n):
    vals={k:[] for k in bank}
    for _,lot,_ in partitions(len(y),20,range(seed,seed+n)):
        truth=aggregate(y,lot,20); sizes=np.bincount(lot,minlength=20)
        for k,p in bank.items(): vals[k].append(abs(truth-round_counts(aggregate(p,lot,20),sizes)).mean())
    return [dict(method=k,mean=np.mean(v),median=np.median(v),p05=np.quantile(v,.05),p95=np.quantile(v,.95),sd=np.std(v),worst=max(v),
                 beat_v7=np.mean(np.asarray(v)<vals['v7']),**{f'lt_{s}':np.mean(np.asarray(v)<float(s)) for s in ('10','15','16.166666','20','25')}) for k,v in vals.items()]


def benchmark(out,cfg,v7,fr,v,e):
    frame,fields=load(DATA); rows=[]; sims=[]; timings=[]
    for proto in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],proto):
            tic=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; y=va[Y].to_numpy(); b=fit(tr,fields,v7,v['views'],e,fr['seed']); bank,diagnostic=infer(b,va.drop(columns=Y),cfg)
            key=dict(protocol=proto,month=month); ps=list(partitions(len(y),20,fr['partition_seeds'])); fold=[key|dict(method=k,**evaluate(y,p,ps)) for k,p in bank.items()]; rows.extend(fold)
            detail={}
            if proto=='rolling':
                seed,n=cfg['diagnostic_seed'],cfg['diagnostic_partitions']; u=np.random.default_rng(fr['seed']).random(len(y)); p=bank['v7']
                def record(name,y,b): sims.extend(key|dict(scenario=name,partitions=n,**x) for x in simulate(y,b,seed,n))
                record('observed',y,bank)
                for r in cfg['shocks']: record(f'level_{r:+.2f}',(u<reconcile(p,p.mean()+r,1)).astype(int),bank)
                for name,f,label,k,unequal in stress_cases(va,y,p,fields,fr['seed']):
                    if name not in ('covariate_mix','mask6_exact','scale_income','mcar10','top_shock','shock_slope'): continue
                    bb,diag=infer(b,f.drop(columns=Y),cfg); record(name,label,bb)
                    if name=='covariate_mix': detail=dict(diag,label_rate=float(label.mean()),base_label_rate=float(y.mean()),means={k:float(x.mean()) for k,x in bb.items()})
                for r in cfg['macro_offsets']:
                    use={k:reconcile(bank[k],y.mean()+r,1) for k in ('v7','ebm')}; record(f'oracle_offset_{r:+.3f}',y,use)
            runtime=perf_counter()-tic; timings.append(key|dict(seconds=runtime)); (out/f'{proto}-{month}.json').write_text(json.dumps(dict(metrics=fold,diagnostic=diagnostic,covariate_mix=detail,seconds=runtime),allow_nan=False))
            print(proto,month,round(runtime,2),flush=True)
    for name,table in [('fold_metrics',rows),('competitive_score_distribution',sims),('runtime',timings)]: pd.DataFrame(table).to_csv(out/f'{name}.csv',index=False)


def deliver(out,selection,cfg,v7,fr,v,e):
    decision=json.loads(selection.read_text()); allowed={'ebm_cap','cap','ebm','relative_cap','reliable_cap'}
    names=decision['candidates']; assert names and set(names)<=allowed and len(names)<=2 and len(names)==len(set(names))
    for file,h in decision['sha256'].items():
        if sha(Path(file))!=h: raise ValueError(f'Changed frozen input: {file}')
    tr,va,fields,labels=load_competition(DATA,fr['competition']); assert va[DATE].nunique()==1
    b=fit(tr,fields,v7,v['views'],e,fr['seed'],with_ebm=any(k.startswith('ebm') for k in names)); model=out/'model.joblib'; joblib.dump(b,model)
    bank,diag=infer(joblib.load(model),va,cfg); template=DATA/'plantilla_envio_reto3.csv'; mapping=DATA/'mapa_lotes_reto3.csv'; sheet=pd.read_csv(template,dtype={LOT:'string'})
    ref={name:pd.read_csv(path).set_index(LOT).loc[sheet[LOT],VALUE].to_numpy() for name,path in [('v6','submissions/final_primary.csv'),('v7','submissions/tadq_v7_primary.csv')]}
    results={}
    for k in names:
        csv=out/(decision['filenames'][k]+'.csv'); vals=counts(bank[k],labels,sheet[LOT]); sheet.assign(**{VALUE:vals}).to_csv(csv,index=False,mode='x',lineterminator='\n'); validate_csv(csv,template,mapping)
        check,_=infer(b,va.iloc[::-1],cfg); np.testing.assert_array_equal(vals,counts(check[k][::-1],labels,sheet[LOT]))
        results[k]=dict(file=csv.name,sha256=sha(csv),rate=float(bank[k].mean()),total=int(vals.sum()),delta={n:int((vals-x).sum()) for n,x in ref.items()})
    files=[DATA/x for x in ('entrenamiento.csv','prueba.csv','diccionario.xlsx','mapa_lotes_reto3.csv','plantilla_envio_reto3.csv')]
    (out/'delivery_manifest.json').write_text(json.dumps(dict(results=results,diagnostics=diag,model_sha256=sha(model),selection_sha256=sha(selection),inputs={x.as_posix():sha(x) for x in files}),indent=2))
    print(json.dumps(results,indent=2))


def main():
    p=argparse.ArgumentParser(); p.add_argument('--out',type=Path,required=True); p.add_argument('--selection',type=Path); a=p.parse_args()
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve())); a.out.mkdir(parents=True)
    configs=[json.loads(x.read_text()) for x in CONFIGS]; paths=CONFIGS+[Path(__file__),Path('src/tadq/research/final_portfolio.py'),DATA/'entrenamiento.csv',DATA/'diccionario.xlsx']
    (a.out/'manifest.json').write_text(json.dumps(dict(hashes={x.as_posix():sha(x) for x in paths}),indent=2))
    if a.selection: deliver(a.out,a.selection,*configs)
    else: benchmark(a.out,*configs)


if __name__=='__main__': main()
