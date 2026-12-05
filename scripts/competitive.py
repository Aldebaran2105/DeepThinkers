"""Restricted T005–T009 search. One checkpoint per temporal fold."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.metrics import average_precision_score
from sklearn.preprocessing import SplineTransformer

from tadq.data import CATS, DATE, RESERVED, Y, read_frame, sha
from tadq.delivery import design
from tadq.evaluation import aggregate, historical, metrics, partitions, reconcile, splits
from tadq.models import fit_model, predict, prepare
from tadq.research.competitive import macro_rates, mixture_median, train_aggregate, uncertainty
from tadq.research.regime import calibration, fit_shared, logits


def load(data):
    names = pd.read_excel(data/'diccionario.xlsx',sheet_name='Diccionario',skiprows=5)['Variable']
    fields = tuple(n for n in names if n not in RESERVED)
    return read_frame(data/'entrenamiento.csv',fields,CATS,True), fields


def evaluate(train, val, fields, cfg, frozen, protocol):
    started = perf_counter()
    k = frozen['competition']['lots']
    seeds = frozen['partition_seeds']
    seed = frozen['seed']
    folds = list(partitions(len(val),k,seeds))
    y, v = train[Y].to_numpy(), val[Y].to_numpy()
    groups, _ = pd.factorize(train[DATE],sort=True)
    prep = design(fields)
    tr, te = [prepare(f[list(fields)], CATS, 'logistic') for f in (train,val)]
    x, t = prep.fit_transform(tr), prep.transform(te)
    beta, offsets = fit_shared(x,y,groups)
    z = t@beta
    p = expit(z+np.median(offsets))
    hist = train.groupby(DATE)[Y].mean().to_numpy()
    rates = macro_rates(p,z,offsets,hist,historical(train,.5)['recency'],cfg)
    rows, diagnostics, stress, timing, failures = [], [], [], {'v6_fit_design_s':perf_counter()-started}, []

    def log(method, q, phase, actual=v, sets=folds, size=k):
        result = metrics(actual,q,sets,size)
        result.pop('partitions')
        rows.append(dict(phase=phase,method=method,**result,
                         excess=result['mae']-result['mae_lower_bound']))

    log('v6',p,'T008')
    log('median_uniform',np.full(len(v),rates['median']),'T008')
    for name, rate in rates.items():
        log(name,reconcile(p,rate,1),'T006')

    if protocol != 'lomo':
        models={'v6':p,'uniform':np.full(len(v),rates['median'])}
        start=perf_counter()
        numeric=['AVANCE_MONTO_MAX','INGRESO','SALCAP_TOT_RCC','MESES_PENDIENTES_MAX',
                 'SOW_ENT','MTOUSO_TARJETA_RCC','NRO_DESEMBOLSOS_ENT_ULT60M']
        positions=[list(prep.get_feature_names_out()).index('num__'+c) for c in numeric]
        dense=lambda a:a[:,positions].toarray() if hasattr(a,'toarray') else a[:,positions]
        knots=np.quantile(dense(x),[.05,.33,.67,.95],axis=0)
        keep=np.all(np.diff(knots,axis=0)>1e-9,axis=0)
        spline=SplineTransformer(knots=knots[:,keep],degree=2,include_bias=False)
        u,w=dense(x)[:,keep],dense(t)[:,keep]
        extend=lambda a,b: np.column_stack((a.toarray() if hasattr(a,'toarray') else a,b))
        b,o=fit_shared(extend(x,spline.fit_transform(u)),y,groups)
        models['spline']=expit(extend(t,spline.transform(w))@b+np.median(o))
        timing['spline_s']=perf_counter()-start
        for family in ('lightgbm','catboost'):
            start=perf_counter()
            model,vocab=fit_model(family,train[list(fields)],y,CATS,frozen)
            models[family]=predict(model,vocab,family,val[list(fields)],CATS)
            timing[family+'_s']=perf_counter()-start
        models['ensemble']=expit(np.mean([logits(models[m]) for m in ('v6','spline','lightgbm','catboost')],axis=0))
        start=perf_counter()
        try:
            b,o=train_aggregate(x,y,groups,beta,offsets,cfg,seed)
            models['aggregate_huber']=expit(t@b+np.median(o))
        except RuntimeError as exc:
            failures.append(str(exc))
        timing['aggregate_huber_s']=perf_counter()-start
        for name,q in models.items():
            for anchor, rate in [('oracle',v.mean()),('v6',rates['v6']),('median',rates['median'])]:
                log(f'{name}/{anchor}',reconcile(q,rate,1),'T005')
            bins=np.minimum((q*10).astype(int),9)
            ece=0
            for j in range(10):
                mask=bins==j
                if mask.any():
                    gap=q[mask].mean()-v[mask].mean()
                    ece+=mask.mean()*abs(gap)
                    diagnostics.append(dict(method=name,bin=j,n=int(mask.sum()),score=q[mask].mean(),observed=v[mask].mean()))
            a,b=calibration(q,v) if name!='uniform' else (None,None)
            log(name,q,'T005_raw')
            rows[-1].update(ece=ece,pr_auc=average_precision_score(v,q),calibration_intercept=a,calibration_slope=b,
                            score_var=q.var(),resolution=sum(d['n']/len(v)*(d['observed']-v.mean())**2 for d in diagnostics if d['method']==name))
        for lam in (.5,1.):
            log(f'v6_median_l{lam}',reconcile(p,rates['median'],lam),'T008')
        log('v6_blend',reconcile(p,rates['blend'],1),'T008')
        log('ensemble_v6',reconcile(models['ensemble'],rates['v6'],1),'T008')
        for rate in {s*d for s in (-1,1) for d in cfg['scenario_deltas_pp']}:
            log(f'oracle_shift_{rate:+g}pp',reconcile(p,np.clip(v.mean()+rate/100,0,1),1),'T006_sensitivity')
        # Scenario weights are assumptions, not predictive probabilities.
        for w in (.10,.25,.40):
            scen=[rates['v6'], min(1,rates['v6']+.10)]
            loss=[]
            for _,lots,_ in folds:
                med=mixture_median(p,lots,k,scen,[1-w,w])
                loss.append(abs(med-aggregate(v,lots,k)).mean())
            rows.append(dict(phase='T007',method=f'count_median_shock_weight_{w}',mae=np.mean(loss)))
        sim=uncertainty(reconcile(p,v.mean(),1),folds[0][1],k,cfg['synthetic_draws'],seed)
    else:
        sim={}

    if protocol=='rolling':
        # Controlled worlds share rows/uniform draws across estimators.
        rng=np.random.default_rng(seed)
        u=rng.random(len(v)); rank=pd.Series(p).rank(pct=True).to_numpy()
        q=reconcile(p,v.mean(),1)
        cases=[('clean',0,val,v,k,False)]
        for s in (.1,.3):
            for name, actual in [('intercept',u<expit(logits(q)+2*s)),
                                 ('slope',u<expit(logits(q)*(1+s))),
                                 ('multiplicative',u<np.minimum(q*(1+s),1)),
                                 ('top_shock',u<expit(logits(q)+3*s*(rank>.7))),
                                 ('same_x_negative',u<expit(logits(q)-2*s)),
                                 ('concept',u<reconcile(expit(logits(q)+4*s*(rank-.5)),q.mean(),1))]:
                cases.append((name,s,val,actual.astype(int),k,False))
            for name in ('mcar','profile_missing','ent_block','income_missing','unknown_categories','outliers','feature_reduction','combined'):
                f=val.copy()
                hit=u<s
                if name=='mcar':
                    for c in fields: f.loc[rng.random(len(f))<s,c]=np.nan
                if name=='profile_missing': f.loc[hit & (rank>.6),['INGRESO','SALCAP_TOT_RCC']]=np.nan
                if name in ('ent_block','combined'): f.loc[hit,[c for c in fields if '_ENT' in c and '_RCC' not in c]]=np.nan
                if name=='income_missing': f.loc[hit,'INGRESO']=np.nan
                if name in ('unknown_categories','combined'): f.loc[hit,list(CATS)]='__unknown__'
                if name=='outliers': f.loc[hit,['INGRESO','SALCAP_TOT_RCC']]*=10
                if name=='feature_reduction': f.loc[:,numeric[:int(s*20)]]=np.nan
                actual=(u<expit(logits(q)+2*s)).astype(int) if name=='combined' else v
                cases.append((name,s,f,actual,k,False))
            for name, i in [('size',rng.choice(len(v),int(len(v)*(1-s)),replace=False)),
                            ('covariate_mix',rng.choice(len(v),len(v),replace=True,p=(1+5*s*rank)/(1+5*s*rank).sum())),
                            ('label_shift',rng.choice(len(v),len(v),replace=True,p=(1+5*s*v)/(1+5*s*v).sum())),
                            ('segment_mix',rng.choice(len(v),len(v),replace=True,p=(1+5*s*(rank>.8))/(1+5*s*(rank>.8)).sum()))]:
                cases.append((name,s,val.iloc[i],v[i],k,False))
            cases.extend([('lot_count',s,val,v,int(k*(1+5*s)),False),('unequal_lots',s,val,v,k,True)])
        for name,s,f,a,n,unequal in cases:
            tick=perf_counter()
            if f is val:
                sp=p
            else:
                sp=expit(prep.transform(prepare(f[list(fields)],CATS,'logistic'))@beta+np.median(offsets))
            infer_s=perf_counter()-tick
            sets=list(partitions(len(f),n,seeds))
            if unequal:
                ratios=np.linspace(1-2*s,1+2*s,n)
                ids=np.repeat(np.arange(n),np.diff(np.r_[0,np.rint(np.cumsum(ratios)*len(f)/ratios.sum()).astype(int)]))
                sets=[(sd,np.random.default_rng(sd).permutation(ids),o) for sd,_,o in sets]
            batch=[]
            for method,b in [('v6',sp),('median_uniform',np.full(len(f),rates['median'])),
                             ('v6_median',reconcile(sp,rates['median'],1))]:
                m=metrics(a,b,sets,n,probability=False)
                batch.append(dict(scenario=name,severity=s,method=method,inference_s=infer_s if method!='median_uniform' else 0.,
                                  failure=False,fallback=False,**{j:h for j,h in m.items() if j!='partitions'}))
            best=min(d['mae'] for d in batch)
            for d in batch: d['regret']=d['mae']-best
            stress.extend(batch)
    return dict(rows=rows,calibration=diagnostics,stress=stress,simulation=sim,timing=timing,failures=failures,
                history=sorted(train[DATE].dt.strftime('%Y-%m').unique()),runtime=perf_counter()-started)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args()
    data=Path('datos'); cp=Path('configs/competitive.json'); fp=Path('configs/frozen.json')
    cfg,frozen=[json.loads(p.read_text()) for p in (cp,fp)]
    key={str(p):sha(p) for p in [cp,fp,Path(__file__),*Path('src/tadq').rglob('*.py'),
                                data/'entrenamiento.csv',data/'diccionario.xlsx']}
    args.out.mkdir(parents=True,exist_ok=args.resume)
    meta=args.out/'run.json'
    if args.resume:
        if json.loads(meta.read_text())['hashes']!=key: raise ValueError('Checkpoint incompatible')
    else:
        meta.write_text(json.dumps(dict(start=datetime.now().astimezone().isoformat(),hashes=key,config=cfg)),encoding='utf-8')
    frame,fields=load(data)
    for protocol in cfg['protocols']:
        for month,tr,te in splits(frame[DATE],protocol):
            dest=args.out/f'{protocol}-{month}.json'
            if dest.exists(): continue
            result=evaluate(frame.loc[tr],frame.loc[te],fields,cfg,frozen,protocol)
            tmp=dest.with_suffix('.tmp')
            tmp.write_text(json.dumps(result,default=lambda x:x.item()),encoding='utf-8')
            tmp.replace(dest)
            print(protocol,month,round(result['runtime'],1),flush=True)


if __name__=='__main__':
    main()
