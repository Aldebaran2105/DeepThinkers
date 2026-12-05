"""Five frozen folds; share source features across all moment estimators."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.kernel_approximation import RBFSampler
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import OneHotEncoder
from lightgbm import LGBMClassifier

from competitive import load
from run_v7 import stress_cases
from run_v8 import evaluate
from tadq.data import DATE,Y,sha
from tadq.evaluation import aggregate,metrics,partitions,reconcile,splits
from tadq.research.multisource import project,robust_weights,nuisance,hull_profile
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate,fit_design,matrix,quality


def reference(s,y,g):
    groups=np.unique(g)
    counts=np.array([[( (g==m)&(y==j)).sum() for j in (0,1)] for m in groups])
    mu=np.array([[s[(g==m)&(y==j)].mean(axis=0) for j in (0,1)] for m in groups])
    return mu,counts


def mixtures(mu,n,t,cfg):
    pair=np.average(mu,axis=0,weights=n.sum(axis=1)); per=np.array([project(a,t)[0] for a in mu]); d=mu[:,1]-mu[:,0]
    wp=robust_weights(mu,cfg['source_scale']); precision=(d*d).sum(axis=1)/(1/n[:,0]+1/n[:,1]);
    return dict(pool=project((mu*n[:,:,None]).sum(axis=0)/n.sum(axis=0)[:,None],t)[0],
                equal=project(mu.mean(axis=0),t)[0],size=project(pair,t)[0],huber_weights=project(np.einsum('i,ijk->jk',wp,mu),t)[0],
                median_centroid=project(np.median(mu,axis=0),t)[0],median_source=float(np.median(per)),
                precision_source=float(np.average(per,weights=precision)) if precision.sum()>0 else np.nan)


def fold(tr,va,fields,cfg,v7,fr,views,protocol,month):
    key=dict(protocol=protocol,month=month); start=perf_counter(); y=tr[Y].to_numpy(); yt=va[Y].to_numpy()
    g,months=pd.factorize(tr[DATE].dt.strftime('%Y-%m'),sort=True); d=fit_design(tr,fields,v7)
    a,b=(np.column_stack(matrix(d,f)) for f in (tr,va)); beta,alpha=fit_shared(a,y,g,c=v7['C']); hist=np.bincount(g,weights=y)/np.bincount(g)
    parts=list(partitions(len(va),20,fr['partition_seeds'])); w=quality(d,va,v7)['weight']
    def base(x,w):
        z=x@beta; return expit(z+np.median(alpha)),controlled_rate(hist,np.array([expit(z+h).mean() for h in alpha]),w,.005,.12)
    raw,anchor=base(b,w); base_p=reconcile(raw,anchor,w); rows=[]; inf=[]; profiles=[]; segments=[]; stress=[]; decision=[]
    def score(name,family,rep,rate,ref):
        fallback=not np.isfinite(rate); p=base_p if fallback else reconcile(raw,anchor+w*(rate-anchor),w)
        rows.append(key|dict(method=name,family=family,representation=rep,references=ref,fallback=fallback,**evaluate(yt,p,parts)))
    score('v7','reference','v7',anchor,'macro histórica v7')
    parts_rff=[]; reps={}
    for name,cols in views.items():
        ix=[d['nums'].index(c) for c in cols]; ix+= [i+len(d['nums']) for i in ix]
        m=RBFSampler(gamma=.5/len(cols),n_components=32,random_state=fr['seed']); s=m.fit_transform(a[:,ix]); t=m.transform(b[:,ix]);
        parts_rff.append((ix,m,s,t)); reps[name]=(a[:,ix],b[:,ix],y,g)
    s,t=[np.column_stack([v[j] for v in parts_rff]) for j in (2,3)]; reps['rff']=(s,t,y,g)
    # A common score map trained once, with disjoint reference rows for both score spaces.
    ix,ref=train_test_split(np.arange(len(y)),stratify=g*2+y,test_size=cfg['reference_fraction'],random_state=fr['seed']); dh=fit_design(tr.iloc[ix],fields,v7)
    h,r,hv=(np.column_stack(matrix(dh,f)) for f in (tr.iloc[ix],tr.iloc[ref],va)); bb,aa=fit_shared(h,y[ix],g[ix],c=.02)
    s0,t0=[expit(x@bb+np.median(aa)) for x in (r,hv)]; cuts=np.quantile(expit(h@bb),np.linspace(0,1,13)[1:-1]); eye=np.eye(12)
    reps['logistic']=(np.c_[s0,eye[np.searchsorted(cuts,s0)]],np.c_[t0,eye[np.searchsorted(cuts,t0)]],y[ref],g[ref])
    lgb=LGBMClassifier(n_estimators=60,num_leaves=12,min_child_samples=200,n_jobs=2,verbosity=-1,random_state=fr['seed']).fit(h,y[ix])
    enc=OneHotEncoder(handle_unknown='ignore')
    # Learn the entire observed leaf vocabulary, then use per-tree occupancy; sparse throughout.
    enc.fit(lgb.booster_.predict(h,pred_leaf=True)); ls=enc.transform(lgb.booster_.predict(r,pred_leaf=True)); lt=enc.transform(lgb.booster_.predict(hv,pred_leaf=True))
    rates_by={}; stored={}
    for name, (x,xv,yy,gg) in reps.items():
        mu,n=reference(x,yy,gg); target=xv.mean(axis=0); true=np.array([xv[yt==j].mean(axis=0) for j in (0,1)])
        stored[name]=(mu,n,target,true); rates_by[name]=mixtures(mu,n,target,cfg)
    mu=np.array([[np.asarray(ls[(g[ref]==m)&(y[ref]==j)].mean(axis=0)).ravel() for j in (0,1)] for m in np.unique(g)])
    n=np.array([[( (g[ref]==m)&(y[ref]==j)).sum() for j in (0,1)] for m in np.unique(g)])
    stored['leaves']=(mu,n,np.asarray(lt.mean(axis=0)).ravel(),np.array([np.asarray(lt[yt==j].mean(axis=0)).ravel() for j in (0,1)]))
    rates_by['leaves']=mixtures(*stored['leaves'][:3],cfg)
    for name,(mu,n,target,true) in stored.items():
        pool=(mu*n[:,:,None]).sum(axis=0)/n.sum(axis=0)[:,None]; d0=pool[1]-pool[0]; eq=mu.mean(axis=0); dd=eq[1]-eq[0]
        full,raw_rate=project(pool,target); resid=target-((1-yt.mean())*pool[0]+yt.mean()*pool[1]); bias_parallel=resid@d0/max(d0@d0,1e-14)
        for q,m in enumerate(months):
            keep=np.arange(len(mu))!=q
            without=(mu[keep]*n[keep,:,None]).sum(axis=0)/n[keep].sum(axis=0)[:,None] if keep.any() else None
            if without is not None:
                wc=[pool.copy(),pool.copy()]; wc[0][0]=without[0]; wc[1][1]=without[1]
            inf.append(key|dict(representation=name,source=m,w_neg=n[q,0]/n[:,0].sum(),w_pos=n[q,1]/n[:,1].sum(),
                source_rate=n[q,1]/n[q].sum(),source_only=project(mu[q],target)[0],pooled=full,equal=rates_by[name]['equal'],
                drop_source=project(without,target)[0] if keep.any() else None,
                drop_negative=project(wc[0],target)[0] if keep.any() else None,drop_positive=project(wc[1],target)[0] if keep.any() else None,
                class_separation=np.linalg.norm(d0),direction_cosine=d0@dd/max(np.linalg.norm(d0)*np.linalg.norm(dd),1e-14),
                bias_parallel_pp=100*bias_parallel,orthogonal=np.linalg.norm(resid-bias_parallel*d0),
                negative_projected_pp=100*(1-yt.mean())*((true[0]-pool[0])@d0)/max(d0@d0,1e-14),
                positive_projected_pp=100*yt.mean()*((true[1]-pool[1])@d0)/max(d0@d0,1e-14)))
        for method,r in rates_by[name].items():
            if name in ('rff','logistic','leaves') or method in ('pool','equal','median_source'):
                score(f'{name}_{method}','references',name,r,method)
        if name in ('rff','logistic','leaves'):
            best,band=hull_profile(mu,target,cfg['profile_tolerance']*max(np.linalg.norm(dd,np.inf),1e-8))
            profiles.append(key|dict(representation=name,method='class_hulls',min_loss=best,lower=band[0],upper=band[1]))
            for mode in ('shared','specific'):
                for lam in cfg['ridge_ratios']:
                    r,grid,vals=nuisance(mu,target,lam,mode); near=grid[vals<=vals.min()+cfg['profile_tolerance']*(dd@dd)]
                    strategy=f'{mode}_{lam:g}'; score(f'{name}_{strategy}','nuisance',name,r,strategy)
                    profiles.append(key|dict(representation=name,method=strategy,min_loss=vals.min(),lower=near[0],upper=near[-1],
                                             grid_loss=json.dumps(vals.tolist())))
    # One fixed financial segmentation: any card use vs no use, missing separate.
    groups=lambda f: np.where(f.NROENT_USO_TARJ_RCC.isna(),2,f.NROENT_USO_TARJ_RCC.gt(0).astype(int))
    gs,gt=groups(tr),groups(va); segment_rate=segment_pooled=0.
    for k in np.unique(gt):
        m,n=gs==k,gt==k; prior=base_p[n].mean(); estimated=prior; support=0; spread=None
        valid=[j for j in np.unique(g) if min([np.sum(m&(g==j)&(y==v)) for v in (0,1)])>=cfg['min_cell']]
        if valid:
            take=m&np.isin(g,valid); mu,counts=reference(s[take],y[take],g[take]); target=t[n].mean(axis=0)
            rp=np.array([project(x,target)[0] for x in mu]); rp=rp[np.isfinite(rp)]; support=int(counts.min())
            if len(rp): estimated=float(np.median(rp)); spread=float(np.ptp(rp))
        lam=cfg['shrink']*support/(support+1000)/(1+(spread or 0)/.05)
        segment_rate+=n.mean()*estimated; segment_pooled+=n.mean()*(prior+lam*(estimated-prior))
        if n.sum()>=200: segments.append(key|dict(segment=int(k),n=int(n.sum()),sources=len(valid),support=support,rate=estimated,actual=yt[n].mean(),spread=spread,weight=lam))
    score('segment_direct','segment','rff',segment_rate,'mediana por fuente'); score('segment_shrunk','segment','rff',segment_pooled,'soporte y dispersión')
    def rules(rates,ref):
        vals=[rates[n]['median_source'] for n in ('rff','logistic','leaves') if np.isfinite(rates[n]['median_source'])]
        middle=np.median(vals) if vals else ref
        return {'family_median':middle,'family_cap':ref+np.clip(cfg['shrink']*(middle-ref),-cfg['blend_cap'],cfg['blend_cap']),
                'rff_balanced_cap':ref+np.clip(cfg['shrink']*(rates['rff']['equal']-ref),-cfg['blend_cap'],cfg['blend_cap']),
                'rff10':ref+.1*(rates['rff']['pool']-ref)}
    for method,r0 in rules(rates_by,anchor).items(): score(method,'ensemble','multi',r0,'una tasa por espacio')
    if protocol=='rolling':
        def sim(name,label,x,rr,weight):
            p=list(partitions(len(label),20,fr['partition_seeds'])); result={}
            for method,rate in rr.items():
                q=reconcile(x,rate,weight); result[method]=metrics(label,q,p,20,probability=False)['mae']
            for method,mae in result.items(): stress.append(key|dict(scenario=name,method=method,mae=mae,regret=mae-min(result.values()),quality=weight))
        rr={'v7':anchor}|{k:anchor+w*(r-anchor) for k,r in rules(rates_by,anchor).items() if k!='family_median'}
        rng=np.random.default_rng(fr['seed']); u=rng.random(len(yt))
        for shift in cfg['scenario_shifts']:
            real=(u<reconcile(raw,anchor+shift,1)).astype(int); sim(f'level_{shift:+.2f}',real,raw,rr,w)
        for name,f,label,_,_ in stress_cases(va,yt,base_p,fields,fr['seed']):
            if name not in ('mask6_exact','scale_income','covariate_mix'): continue
            x=np.column_stack(matrix(d,f)); wt=quality(d,f,v7)['weight']; r1,r2=base(x,wt)
            if wt==0: sim(name,label,r1,{k:r2 for k in rr},wt); continue
            target=np.concatenate([m.transform(x[:,j]).mean(axis=0) for j,m,_,_ in parts_rff]); mu,n,_,_=stored['rff']
            r3=mixtures(mu,n,target,cfg)
            # Preserve fairness: in transformed cases only the two RFF-based rules are re-evaluated.
            sim(name,label,r1,{'v7':r2,'rff10':r2+wt*.1*(r3['pool']-r2),
                'rff_balanced_cap':r2+wt*np.clip(cfg['shrink']*(r3['equal']-r2),-cfg['blend_cap'],cfg['blend_cap'])},wt)
        for method,r in rr.items():
            for _,lots,_ in parts:
                p=reconcile(raw,r,w); n=np.bincount(lots,minlength=20); mu=aggregate(p,lots,20)
                decision.append(key|dict(method=method,n=n.tolist(),mu=mu.tolist(),variance=aggregate(p*(1-p),lots,20).tolist()))
    return dict(rows=rows,influence=inf,profiles=profiles,segments=segments,stress=stress,decision=decision,seconds=perf_counter()-start)


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True)
    data=Path('datos'); paths=list(map(Path,['configs/multisource/screen.json','configs/v7.json','configs/frozen.json','configs/autonomous/screen.json']))
    cfg,v7,fr,v=[json.loads(x.read_text()) for x in paths]; frame,fields=load(data)
    deps=[Path(__file__),Path('src/tadq/research/multisource.py'),data/'entrenamiento.csv',data/'diccionario.xlsx',Path('src/tadq/research/v7.py'),Path('src/tadq/evaluation.py')]
    (a.out/'manifest.json').write_text(json.dumps(dict(hashes={p.as_posix():sha(p) for p in paths+deps},seed=fr['seed'],seeds=fr['partition_seeds']),indent=2))
    for proto in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],proto):
            r=fold(frame.loc[i],frame.loc[j],fields,cfg,v7,fr,v['views'],proto,month)
            (a.out/f'{proto}-{month}.json').write_text(json.dumps(r,default=lambda x:x.item(),allow_nan=False))
            print(proto,month,round(r['seconds'],2),flush=True)


if __name__=='__main__': main()
