"""Reproducible stage-gated screens; official test is used only by the window audit."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit, logit
from scipy.optimize import minimize_scalar
from scipy.stats import norm, theilslopes, t
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import train_test_split

from competitive import load
from tadq.data import DATE,Y,CATS,read_frame,sha
from tadq.evaluation import aggregate,metrics,partitions,reconcile,splits
from tadq.research.competitive import robust_location
from tadq.research.regime import calibration,fit_shared
from tadq.research.v7 import fit_design,matrix,quality,controlled_rate
from tadq.research.v8 import mix,intensity,fit_intensity


def encode(train,target,cols):
    cuts=train[cols].median()
    def apply(x):
        a=x[cols]; digits=np.where(a.isna(),2,(a>cuts).to_numpy(int))
        return digits@(3**np.arange(len(cols)))
    return apply(train),apply(target)


def hist(x,k):
    n=np.bincount(x,minlength=k)+.5
    return n/n.sum()


def synth(seed,tols):
    rng=np.random.default_rng(seed); z=rng.integers(0,2,120000); u=rng.random(len(z)); a=rng.random(len(z))
    rows=[]
    worlds=[('cps_up',[.18,.38],.65,0),('cps_fixed_mean',[.08,.32],.65,0),('label_shift',[.28,.28],.65,0),
            ('violate_light',[.18,.38],.65,.02),('violate_moderate',[.18,.38],.65,.07),
            ('weak_anchor',[.18,.38],.03,0),('unsupported_z',[.18,.38],.65,0),
            ('fixed_x_low',[.10,.14],.65,0),('fixed_x_high',[.25,.31],.65,0)]
    for name, rates, gap, violation in worlds:
        y=u<np.asarray(rates)[z]; zz=[]; probs=[]; cond=[]; counts=[]; weights=[]; unsupported=0
        for j in (0,1):
            use=z==j; n=use.sum(); f0=.15+.10*j; f1=f0+gap
            obs=a[use]<(f0+gap*((u[use]<.2) if name.startswith('fixed_x') else y[use])+violation)
            if name=='unsupported_z' and j==1:
                unsupported+=n/len(z); zz.append(.2); weights.append(n/len(z));continue
            count=np.bincount(obs.astype(int),minlength=2); c=mix([1-f0,f0],[1-f1,f1],count,tols,.20)
            cond.append(c); zz.append(c['rate']); weights.append(n/len(z)); counts.append(count)
            probs.append(((.8*(1-f0)+.2*(1-f1)),f0,f1))
        f0=np.mean([s[1] for s in probs]); f1=np.mean([s[2] for s in probs]); h=np.sum(counts,axis=0); marginal=mix([1-f0,f0],[1-f1,f1],h,tols,.2)
        pcc=np.mean([np.average([.2*(1-f1j)/(1-f0j-.2*(f1j-f0j)),.2*f1j/(f0j+.2*(f1j-f0j))],weights=c)
                     for (_,f0j,f1j),c in zip(probs,counts)])
        obs=h/h.sum(); pacc=float(np.clip((obs[1]-f0)/(f1-f0),0,1))
        hdy=minimize_scalar(lambda v: ((np.sqrt(obs)-np.sqrt([1-f0-v*(f1-f0),f0+v*(f1-f0)]))**2).sum(),bounds=(0,1),method='bounded').x
        rows.append(dict(scenario=name,real=y.mean(),cps=np.dot(zz,weights),pcc=pcc,em=marginal['rate'],pacc=pacc,hdy=hdy,
                         source_anchor=.2,unsupported=unsupported,groups=cond))
    return rows


def cps(tr,va,part,cfg):
    z,zt=encode(tr,va,part['z']); a,at=encode(tr,va,part['a']); y=tr[Y].to_numpy(); yt=va[Y].to_numpy()
    k=3**len(part['a']); n=len(va); pred=np.full(n,y.mean()); pcc=pred.copy(); rows=[]; unsupported=0.; widths=[]
    for b in np.unique(zt):
        target=zt==b; src=z==b; w=target.mean()
        counts=[int((src&(y==j)).sum()) for j in (0,1)]
        if min(counts)<100:
            unsupported+=w; continue
        f0,f1=[hist(a[src&(y==j)],k) for j in (0,1)]
        prior=y[src].mean(); fit=mix(f0,f1,np.bincount(at[target],minlength=k),cfg['conditional_tv'],prior)
        lr=f1[at[target]]/f0[at[target]]; r=fit['rate']; pred[target]=r*lr/(1-r+r*lr)
        pcc[target]=prior*lr/(1-prior+prior*lr)
        bounds=fit['bounds'][1]; widths.append((w,bounds))
        for j,f in enumerate((f0,f1)):
            tmask=target&(yt==j); n1=tmask.sum()
            fit[f'tv_y{j}']=float(abs(f-hist(at[tmask],k)).sum()/2) if n1>=100 else None
        rows.append(dict(group=int(b),weight=w,source_counts=counts,target_n=int(target.sum()),**fit))
    def global_bounds(j):
        if any(r['bounds'][j] is None for r in rows): return None
        return [sum(r['weight']*r['bounds'][j][0] for r in rows),unsupported+sum(r['weight']*r['bounds'][j][1] for r in rows)]
    return pred,pcc,dict(strata=rows,unsupported=unsupported,bounds=[global_bounds(i) for i in range(len(cfg['conditional_tv']))],
                        source_n=len(tr),target_n=n)


def anchor_drift(groups,cfg):
    """Held-out domain discrimination on balanced cells and ordinal marginal diagnostics."""
    rows=[]; rng=np.random.default_rng(cfg['seed'])
    for left,right in zip(groups,groups[1:]):
        for name,part in cfg['partitions'].items():
            z,zt=encode(left,right,part['z']); a,at=encode(left,right,part['a']); data=[]
            for b in np.intersect1d(z,zt):
                for y in (0,1):
                    ia=np.flatnonzero((z==b)&(left[Y].to_numpy()==y)); ib=np.flatnonzero((zt==b)&(right[Y].to_numpy()==y))
                    n=min(len(ia),len(ib),1000)
                    if n<100: continue
                    for domain,ix,aa in [(0,ia,a),(1,ib,at)]:
                        sample=rng.choice(ix,n,replace=False)
                        data.extend((b,y,int(aa[i]),domain) for i in sample)
            f=pd.DataFrame(data,columns=['z','y','a','domain']); code=(f.z*2+f.y)*27+f.a
            design=pd.get_dummies(code,dtype=float); tr,te=train_test_split(np.arange(len(f)),stratify=f.domain,random_state=cfg['seed'])
            model=LogisticRegression(C=.1).fit(design.iloc[tr],f.domain.iloc[tr]);
            rows.append(dict(partition=name,transition=f'{left[DATE].iloc[0].month}->{right[DATE].iloc[0].month}',
                             auc=roc_auc_score(f.domain.iloc[te],model.predict_proba(design.iloc[te])[:,1]),balanced_n=len(f)))
    return rows


def evaluate(y,p,folds):
    m=metrics(y,p,folds,20); m.pop('partitions'); p0=reconcile(p,float(y.mean()),1)
    m['oracle_mae']=metrics(y,p0,folds,20,probability=False)['mae'];m['pr_auc']=average_precision_score(y,p)
    m['calibration_intercept'],m['calibration_slope']=calibration(p,y) if np.std(p)>1e-10 else (None,None)
    m['residual_var']=float(np.var(y-p0)); corr=[]
    for _,lot,_ in folds:
        a,b=[aggregate(q-q.mean(),lot,20) for q in (y,p)]
        if np.std(b)>1e-9: corr.append(np.corrcoef(a,b)[0,1])
    m['lot_correlation']=float(np.mean(corr)) if corr else None
    return m


def trend_forecasts(rates, months, target, damping):
    r=np.asarray(rates); x=np.asarray(months); level=np.median(r)
    if len(r)<3: return {'theil_sen_damped':level,'local_drift_damped':level},[]
    ts=theilslopes(r,x)[0]; drift=(r[-1]-r[-2])/(x[-1]-x[-2])
    influence=[float((r[j]-r[i])/(x[j]-x[i])) for i in range(len(x)) for j in range(i+1,len(x))]
    return {'theil_sen_damped':float(np.clip(level+damping*ts*(target-x[-1]),.001,.999)),
            'local_drift_damped':float(np.clip(level+damping*drift*(target-x[-1]),.001,.999))},influence


def bayesian(rates,scale):
    # Monthly logit rates are observations; fixed Student-t innovation scale, no n_rows multiplier.
    x=np.linspace(-4,0,501); y=logit(rates); a=norm.logpdf(x,loc=logit(.20),scale=.75)
    ll=t.logpdf((y[:,None]-x)/scale,df=4).sum(axis=0)
    w=np.exp(a+ll-(a+ll).max()); w/=w.sum()
    values=np.linspace(-5,2,801); cdf=t.cdf((values[:,None]-x)/scale,df=4)@w
    lower,med,upper=np.interp([.05,.5,.95],cdf,values)
    return expit([lower,med,upper]).tolist()


def fold(tr,va,fields,cfg,v7cfg,seeds):
    y=va[Y].to_numpy(); folds=list(partitions(len(y),20,seeds)); out=[]; detail={}
    design=fit_design(tr,fields,v7cfg); a,b=matrix(design,tr); xv,extra=matrix(design,va)
    x=np.column_stack([a,b]); v=np.column_stack([xv,extra]); g,months=pd.factorize(tr[DATE],sort=True); yy=tr[Y].to_numpy()
    beta,alpha=fit_shared(x,yy,g,c=v7cfg['C']); z=v@beta; w=quality(design,va,v7cfg)['weight']
    rates=np.bincount(g,weights=yy)/np.bincount(g); target=va[DATE].iloc[0].to_period('M').ordinal
    r=controlled_rate(rates,np.array([expit(z+d).mean() for d in alpha]),w,v7cfg['composition_cap'],.12)
    base=reconcile(expit(z+np.median(alpha)),r,w)
    def score(hyp,method,p,**kw): out.append(dict(hypothesis=hyp,method=method,**kw,**evaluate(y,p,folds)))
    score('baseline','v7',base)
    for name,part in cfg['partitions'].items():
        start=perf_counter(); p,pcc,d=cps(tr,va,part,cfg); detail[name]=d
        bounds=d['bounds'][1]; accepted=bounds is not None and bounds[1]-bounds[0]<=cfg['max_width'] and d['unsupported']<.01
        score('H1',name,p,fit_infer_s=perf_counter()-start); score('H1',name+'_pcc',pcc)
        score('H8',name+'_gate',reconcile(base,p.mean(),1) if accepted else base,accepted=accepted)
    start=perf_counter()
    try:
        bi,ai=fit_intensity(x,yy,g,v7cfg['C'],np.r_[beta,alpha]); zi=v@bi
        p=intensity(zi+np.median(ai)); tx=np.array([intensity(zi+d).mean() for d in ai]); rt=controlled_rate(rates,tx,w,v7cfg['composition_cap'],.12)
        score('H4','cloglog_same_macro',reconcile(p,r,w),fit_infer_s=perf_counter()-start)
        score('H4','cloglog_full',reconcile(p,rt,w))
    except RuntimeError as err: out.append(dict(hypothesis='H4',method='cloglog_full',failure=str(err)))
    mo=pd.DatetimeIndex(months).to_period('M').asi8
    forms,inf=trend_forecasts(rates,mo,target,cfg['trend_damping']);detail['pairwise_slopes']=inf
    for name,rpred in forms.items(): score('H5',name,reconcile(base,rpred,w))
    detail['bayes']={}
    for s in cfg['bayes_scales']:
        a,m,b=bayesian(rates,s); detail['bayes'][str(s)]=[a,m,b]
        score('H6',f'student_t_{s:g}',reconcile(base,m,w))
    return dict(metrics=out,diagnostics=detail,matrix_mb=round((x.nbytes+v.nbytes)/1e6,2))


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args(); data=Path('datos')
    config=Path('configs/v8/screen.json'); v7file=Path('configs/v7.json'); frozen=Path('configs/frozen.json')
    cfg,v7,seeds=[json.loads(c.read_text()) for c in (config,v7file,frozen)];seeds=seeds['partition_seeds']
    a.out.mkdir(parents=True); start=perf_counter()
    def save(name,d):
        with (a.out/(name+'.json')).open('x',encoding='utf-8') as f: json.dump(d,f,indent=2,default=lambda x:x.item())
    import scipy,sklearn,sys
    save('run',dict(hashes={str(f):sha(f) for f in [config,v7file,frozen,Path(__file__),Path('src/tadq/research/v8.py'),data/'diccionario.xlsx',data/'entrenamiento.csv']},config=cfg,seeds=seeds,
                    versions=dict(python=sys.version,numpy=np.__version__,pandas=pd.__version__,scipy=scipy.__version__,sklearn=sklearn.__version__)))
    save('synthetic',synth(cfg['seed'],cfg['conditional_tv'])); frame,fields=load(data)
    save('anchor_drift',anchor_drift([x for _,x in frame.groupby(DATE)],cfg))
    prev=pd.read_csv('experiments/v7-summary-v2/fold_metrics.csv')
    for protocol in ('rolling','embargo'):
        for month,t,v in splits(frame[DATE],protocol):
            step=perf_counter(); res=fold(frame[t],frame[v],fields,cfg,v7,seeds)
            expected=prev[(prev.protocol==protocol)&(prev.month==month)&(prev.method=='v7_full')].mae.iloc[0]
            assert abs(res['metrics'][0]['mae']-expected)<1e-8
            save(protocol+'-'+month,res|dict(runtime_s=perf_counter()-step));print(protocol,month,round(perf_counter()-step,1),flush=True)
    print('total',round(perf_counter()-start,1),flush=True)


if __name__=='__main__': main()
