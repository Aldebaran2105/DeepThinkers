"""Local experiment. Cached v6 coefficients, new robust arms and one checkpoint per fold."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit, logit
from scipy.stats import norm

from competitive import load
from tadq.data import CATS, DATE, Y, sha
from tadq.delivery import design
from tadq.evaluation import aggregate, metrics, partitions, reconcile, round_counts, splits
from tadq.models import prepare
from tadq.research.competitive import robust_location
from tadq.research.v7 import controlled_rate, fit_models, infer, logits_for, quality, transport


MASK = ['AVANCE_MONTO_MAX','INGRESO','SALCAP_TOT_RCC','MESES_PENDIENTES_MAX','SOW_ENT','MTOUSO_TARJETA_RCC']


def v6_bundle(train, fields, meta):
    prep=design(fields).fit(prepare(train[list(fields)],CATS,'logistic'))
    beta=np.array([meta['coefficients'][name][1] for name in prep.get_feature_names_out()])
    a=np.array(list(meta['offsets'].values()))
    return prep,beta,a


def scores6(frame, fields, prep, beta, alpha):
    return expit(prep.transform(prepare(frame[list(fields)],CATS,'logistic'))@beta+np.median(alpha))


def case_audit(frame, fields, prep, beta, alpha):
    altered=frame.assign(**{c:np.nan for c in MASK})
    matrices=[prep.transform(prepare(f[list(fields)],CATS,'logistic')) for f in (frame,altered)]
    if hasattr(matrices[0],'toarray'): matrices=[m.toarray() for m in matrices]
    a,b=matrices; terms=(b-a)*beta
    clean,damaged=[x@beta+np.median(alpha) for x in (a,b)]
    names=prep.get_feature_names_out(); nums=[c for c in fields if c not in CATS]; imputer=prep.named_transformers_['num'][0]
    entries=[]
    for c in MASK:
        j=[i for i,n in enumerate(names) if n in {f'num__{c}',f'num__missingindicator_{c}'}]
        t=terms[:,j].sum(axis=1)
        entries.append(dict(field=c,imputed=float(imputer.statistics_[nums.index(c)]),
                            beta={names[i]:float(beta[i]) for i in j},mean_delta_logit=float(t.mean()),
                            rate_if_single_mask=float(expit(clean+t).mean())))
    dec=np.minimum(pd.Series(clean).rank(pct=True).mul(10).astype(int).to_numpy(),9)
    return dict(clean_rate=expit(clean).mean(), damaged_rate=expit(damaged).mean(), fields=entries,
                clean_quantiles=np.quantile(expit(clean),[.01,.1,.5,.9,.99]).tolist(),
                damaged_quantiles=np.quantile(expit(damaged),[.01,.1,.5,.9,.99]).tolist(),
                changed_logits_mean=(damaged-clean).mean(),delta_by_decile=[float((expit(damaged[dec==i])-expit(clean[dec==i])).mean()) for i in range(10)])


def segment_rates(train,val):
    debt=train.SALCAP_TOT_RCC.median()
    def seg(f): return (f.NROENT_USO_TARJ_RCC.gt(0).to_numpy(int) + 2*f.SALCAP_TOT_RCC.gt(debt).to_numpy(int))
    s=seg(train); target=seg(val)
    rates=[]
    for _, ix in train.groupby(DATE).indices.items():
        y=train[Y].to_numpy()[ix]; n=np.bincount(s[ix],minlength=4)
        r=(np.bincount(s[ix],weights=y,minlength=4)+500*y.mean())/(n+500)
        rates.append(r)
    return np.median(np.array(rates),axis=0)[target]


def arm_metrics(y,p,folds,k=20):
    m=metrics(y,p,folds,k,probability=False)
    m['seed_mae']=[d['mae'] for d in m.pop('partitions')]
    return m


def partition_intelligence(y,p,folds,k=20):
    out=[]; r=y.mean(); centered=p-p.mean(); actual=y-r
    for seed,s,order in folds:
        n=np.bincount(s,minlength=k); real=aggregate(y,s,k); pred=aggregate(p,s,k)
        d=aggregate(centered,s,k); v=aggregate(actual,s,k)
        sigma2=aggregate(p*(1-p),s,k); k3=aggregate(p*(1-p)*(1-2*p),s,k)
        independent=np.rint(pred); skew=np.rint(pred-np.divide(k3,6*sigma2,out=np.zeros_like(k3),where=sigma2>0))
        coh=round_counts(pred,n)
        methods={'continuous':pred,'independent':independent,'coherent':coh,'skew_median_approx':skew}
        for name,t in methods.items():
            err=abs(real-t)
            out.append(dict(seed=seed,decision=name,mae6=err[order[:6]].mean(),mae14=err[order[6:]].mean(),mae20=err.mean(),
                            centered_corr=float(np.corrcoef(d,v)[0,1]) if np.std(d)>0 else None,
                            centered_slope=float(d@v/(d@d)) if d@d>0 else None))
    return out


def stress_cases(val,y,p,fields,seed):
    rng=np.random.default_rng(seed); u=rng.random(len(y)); top=p>=np.quantile(p,.7)
    for name,cols,mask,mult in [('mask6_exact',MASK,np.ones(len(y),bool),None),
          ('income_half',['INGRESO'],u<.5,None),('block_ent',[c for c in fields if '_ENT' in c and '_RCC' not in c],np.ones(len(y),bool),None),
          ('scale_income',['INGRESO'],np.ones(len(y),bool),100),('outlier',MASK[1:3],u<.01,1000),
          ('unknown',list(CATS),u<.4,'NEW_V7')]:
        f=val.copy()
        if isinstance(mult,int): f.loc[mask,cols]*=mult
        else: f.loc[mask,cols]=np.nan if mult is None else mult
        yield name,f,y,20,False
    f=val.copy()
    for c in fields: f.loc[rng.random(len(y))<.10,c]=np.nan
    yield 'mcar10',f,y,20,False
    for name,q in [('shock_intercept',expit(logit(p)+.55)),('shock_slope',expit(logit(p)*1.35)),
                   ('low_demand',expit(logit(p)-.4)),('top_shock',expit(logit(p)+.7*top))]:
        yield name,val,(u<q).astype(int),20,False
    ix=rng.choice(len(y),len(y),replace=True,p=(1+2*top)/(1+2*top).sum())
    yield 'covariate_mix',val.iloc[ix],y[ix],20,False
    ix=rng.choice(len(y),2000,replace=False)
    yield 'small_unequal',val.iloc[ix],y[ix],7,True
    ix=rng.choice(len(y),2*len(y),replace=True)
    yield 'large_unequal',val.iloc[ix],y[ix],32,True


def evaluate(train,val,fields,meta,cfg,frozen,do_stress):
    start=perf_counter(); y=val[Y].to_numpy(); seeds=frozen['partition_seeds']; folds=list(partitions(len(y),20,seeds))
    v6=v6_bundle(train,fields,meta); p6=scores6(val,fields,*v6); bundle=fit_models(train,fields,cfg)
    z=logits_for(bundle,val); rates=bundle['rates']; med=np.median(rates); w=quality(bundle['design'],val,cfg)['weight']
    p={'v6':p6,'median':np.full(len(y),med)}
    logits6=logit(np.clip(p6,1e-12,1-1e-12))-np.median(v6[2]); t6=transport(logits6,v6[2])
    for r in cfg['huber_radii']:
        p[f'huber_{r:g}']=expit(logits6+robust_location(v6[2],r))
    off=v6[2]; n=len(off)
    p['partial_pooling']=expit(logits6+(n*off.mean()+2*np.median(off))/(n+2))
    p['transport_median']=reconcile(p6,float(np.median(t6)),1)
    p['transport_bounded_v6']=reconcile(p6,controlled_rate(rates,t6,w,cfg['composition_cap']),w)
    p['segment_poststrat']=reconcile(p6,float(segment_rates(train,val).mean()),w)
    for key,v in z.items():
        raw=expit(v+np.median(bundle['fits'][key]['alpha']))
        p[key+'_raw']=raw; p[key+'_micro_only']=reconcile(raw,p6.mean(),1)
    for name in ('guard_only','v7_simple','v7_full'): p[name],_=infer(bundle,val,name)
    scored=[]
    for name,a in p.items():
        m=arm_metrics(y,a,folds); q=reconcile(a,float(y.mean()),1)
        m['oracle_mae']=arm_metrics(y,q,folds)['mae']; m['quality_weight']=w if name.startswith(('v7','guard')) else None
        scored.append(dict(method=name,**m))
    ns=[]; stress=[]
    for name in ('v6','robust_micro_only','interaction_micro_only','v7_simple','v7_full'):
        for mode,a in [('deploy',p[name]),('oracle',reconcile(p[name],float(y.mean()),1))]:
            ns.extend(dict(method=name,mode=mode,**v) for v in partition_intelligence(y,a,folds))
    if do_stress:
        for name,f,actual,k,unequal in stress_cases(val,y,p6,fields,frozen['seed']):
            sets=list(partitions(len(f),k,seeds))
            if unequal:
                sizes=np.diff(np.r_[0,np.rint(np.cumsum(np.linspace(.5,1.5,k))*len(f)/k).astype(int)])
                ids=np.repeat(np.arange(k),sizes)
                sets=[(s,np.random.default_rng(s).permutation(ids),o) for s,_,o in sets]
            arm={'v6':(scores6(f,fields,*v6),{'weight':1,'reasons':[]}), 'median':(np.full(len(f),med),{'weight':0,'reasons':[]})}
            arm.update({m:infer(bundle,f,m) for m in ('v7_simple','v7_full','guard_only')})
            measures=[]
            for key,(prob,q) in arm.items():
                m=arm_metrics(actual,prob,sets,k);m.pop('seed_mae')
                measures.append(dict(scenario=name,method=key,extreme=float(np.mean((prob<.01)|(prob>.99))),weight=q['weight'],
                                     reasons=';'.join(q['reasons']),**m))
            best=min(r['mae'] for r in measures)
            stress.extend(dict(regret=m['mae']-best,**m) for m in measures)
    return dict(metrics=scored,partition=ns,stress=stress,quality=quality(bundle['design'],val,cfg),
                audit=case_audit(val,fields,*v6) if do_stress and val[DATE].iloc[0].month==8 else None,
                seconds=perf_counter()-start)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,required=True);parser.add_argument('--resume',action='store_true');a=parser.parse_args()
    cp=Path('configs/v7.json'); fp=Path('configs/frozen.json'); data=Path('datos'); refpath=Path('experiments/t002/e023-e028-v4/results.json')
    cfg,frozen,old=[json.loads(x.read_text()) for x in (cp,fp,refpath)]
    fingerprints={str(x):sha(x) for x in [cp,fp,refpath,data/'entrenamiento.csv',data/'diccionario.xlsx',Path(__file__),Path('src/tadq/research/v7.py')]}
    legacy={k.replace('\\','/'):v for k,v in old['sources'].items()}
    assert all(sha(data/n)==legacy['datos/'+n] for n in ('entrenamiento.csv','diccionario.xlsx'))
    a.out.mkdir(parents=True,exist_ok=a.resume)
    index=a.out/'fingerprints.json'
    if a.resume:
        if json.loads(index.read_text())!=fingerprints: raise ValueError('Cambió código o datos')
    else: index.write_text(json.dumps(fingerprints,indent=2))
    frame,fields=load(data)
    for proto in cfg['protocols']:
        for month,tr,te in splits(frame[DATE],proto):
            dest=a.out/f'{proto}-{month}.json'
            if dest.exists(): continue
            reference=old['results'][proto][month]
            d=evaluate(frame.loc[tr],frame.loc[te],fields,reference['propensity'],cfg,frozen,proto=='rolling')
            assert abs(d['metrics'][0]['mae']-reference['scores']['shared']['mae'])<1e-8
            tmp=dest.with_suffix('.tmp'); tmp.write_text(json.dumps(d,default=float),encoding='utf-8'); tmp.replace(dest)
            print(proto,month,round(d['seconds'],2),flush=True)


if __name__=='__main__':main()
