"""Matched retrospective quantifiers and private-size simulations. No official inference."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import minimize, minimize_scalar
from scipy.special import expit, logit
from scipy.stats import norm
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split

from competitive import load
from final_portfolio import CONFIGS, DATA
from grand_final_advantage_models import CFG as REV_CFG, GRID, gmm, marginal_nll, t
from grand_final_research import RESEARCH
from run_v7 import stress_cases
from run_v8 import evaluate
from tadq.data import DATE,Y
from tadq.evaluation import aggregate,partitions,reconcile,round_counts,splits
from tadq.research.final_portfolio import fit,infer
from tadq.research.v7 import matrix

CFG=Path('configs/maximum_predictive/screen.json')


def groups(frame, cut):
    card=frame.MTOUSO_TARJETA_RCC.to_numpy(); pend=frame.MESES_PENDIENTES_MAX.to_numpy()
    return np.where(~np.isfinite(card),4, np.where(card>0,np.where(card>cut,3,2),np.where(pend<=6,0,1)))


def sweep(a,b,z,gap):
    """Numerical rectangular integration of ACC over a Gaussian separation-filtered region."""
    grid=np.linspace(*np.quantile(np.r_[a,b],[.025,.975]),201)
    sf=lambda x: norm.sf(grid,loc=x.mean(),scale=max(x.std(),.05))
    emp=lambda x: 1-np.searchsorted(np.sort(x),grid,side='right')/len(x)
    f,t=sf(a),sf(b); ef,et=emp(a),emp(b); q=emp(z)
    sel=t-f>=gap; esel=et-ef>=gap
    median=np.median((q[esel]-ef[esel])/(et[esel]-ef[esel])) if esel.any() else np.nan
    txmax=np.argmax(et-ef)
    ts=(q[txmax]-ef[txmax])/(et[txmax]-ef[txmax]) if esel.any() else np.nan
    return [np.mean((q[sel]-f[sel])/(t[sel]-f[sel])) if sel.any() else np.nan,median,ts]


def score_density(a,b,z,bw):
    lo,hi=np.quantile(np.r_[a,b],[.005,.995]); bins=np.r_[-np.inf,np.linspace(lo,hi,39),np.inf]
    def freq(x):
        h=gaussian_filter1d(np.histogram(x,bins)[0].astype(float),bw)+.1
        return h/h.sum()
    p,q=freq(a),freq(b); count=np.histogram(z,bins)[0]
    opt=minimize_scalar(lambda r:-count@np.log((1-r)*p+r*q),bounds=(0,1),method='bounded')
    return opt.x


def rate_rff(a,b,z):
    d=b-a; norm=np.linalg.norm(d)
    return (float(np.clip(d@(z-a)/max(norm**2,1e-12),0,1)),norm)


def local_reconcile(p,g,rates):
    out=p.copy()
    for j,r in rates.items():
        if r is not None: out[g==j]=reconcile(p[g==j],r,1)
    return out


def pair_stats(prob,y,sizes):
    e=prob-y; N=len(y); n=np.asarray(sizes)
    S=e.var(ddof=1); var=n*(1-n/N)*S; bias=n*e.mean()
    return S,float(var.mean()),float(bias.mean()),float(np.sqrt(np.mean(var+bias**2)))


def private_scores(y,bank,seeds):
    rows={k:[] for k in bank}
    for _,lot,order in partitions(len(y),20,seeds):
        actual=aggregate(y,lot,20); sizes=np.bincount(lot,minlength=20)
        for k,p in bank.items():
            guess=round_counts(aggregate(p,lot,20),sizes)
            rows[k].append(abs(actual-guess)[order[:14]].mean())
    base=np.array(rows['ebm_cap']); out=[]
    oracle=np.min(list(rows.values()),axis=0)
    for k,s in rows.items():
        z=np.array(s); out.append(dict(method=k,n=len(z),mae14=z.mean(),p05=np.quantile(z,.05),p95=np.quantile(z,.95),
           regret14=(z-oracle).mean(),delta14=(z-base).mean(),beat_principal=(z<base).mean(),**{f'lt_{v}':(z<v).mean() for v in (10,15,20,25)}))
    return out


def train_refs(tr,fields,b,views,seed,cfg):
    x=np.column_stack(matrix(b['d'],tr)); y=tr[Y].to_numpy(); m=tr[DATE].to_numpy()
    val=tr.MTOUSO_TARJETA_RCC; cut=float(val[val>0].median()); gr=groups(tr,cut)
    rf=np.column_stack([mapper.transform(x[:,ix]) for _,ix,mapper in b['mappers']]); refs={}
    ix,cal=train_test_split(np.arange(len(y)),test_size=.25,stratify=pd.factorize(m)[0]*2+y,random_state=seed)
    # Same scorer for in-fit references, disjoint calibration and target isolation.
    clf=LogisticRegression(max_iter=200).fit(x[ix],y[ix]); score=clf.decision_function(x)
    for date in sorted(set(m)):
        for j in (-1,0,1,2,3,4):
            use=(m==date)&((gr==j) if j>=0 else True)
            rows=[use&(y==l) for l in (0,1)]
            if min(k.sum() for k in rows)<cfg['min_class']: continue
            clean=np.zeros(len(y),bool); clean[cal]=True
            if min((k&clean).sum() for k in rows)<cfg['min_class']//4: continue
            refs[date,j]=([rf[k].mean(0) for k in rows],[score[k&clean] for k in rows],
                         [score[k&~clean] for k in rows],[int(k.sum()) for k in rows],float(y[use].mean()))
    # Residual month×group logit intercepts, with ridge shrinkage. No target labels.
    base=b['ebm'].decision_function(x); ids=pd.factorize(m,sort=True)[0]*5+gr; k=5*len(set(m)); penalty=cfg['hierarchical_ridge']
    def obj(beta):
        z=base+beta[ids]; loss=np.logaddexp(0,z).sum()-y@z
        return loss+penalty/2*(beta@beta), np.bincount(ids,weights=expit(z)-y,minlength=k)+penalty*beta
    intercept=minimize(obj,np.zeros(k),jac=True,method='L-BFGS-B').x.reshape(-1,5)
    centered=intercept-intercept.mean(axis=1,keepdims=True)
    return cut,clf,refs,np.median(centered,axis=0)


def predict(b,va,ref,screen,cfg,joint):
    bank,di=infer(b,va,screen); p=bank['ebm_cap']; w=di['quality']; v7=bank['v7']; anchor=di['anchor']
    cut,clf,refs,h=ref; g=groups(va,cut); rates={k:{} for k in ('seg_direct','seg_cap','seg_hetero','seg_sweep_cap','seg_kde_cap')}
    details=[]
    if not w:
        return dict(ebm_cap=p,v7=v7,hier_micro=p,rev_tempered=p,rev_blend=p,
                    **{k:p for k in (*rates,'global_sweep','global_median','global_tsmax','global_kde','global_sweep_insample','global_sweep_cap')}),g,details
    x=np.column_stack(matrix(b['d'],va)); rf=np.column_stack([mapper.transform(x[:,ix]) for _,ix,mapper in b['mappers']]); score=clf.decision_function(x)
    clip=lambda d: np.clip(screen['weight']*d,-screen['cap'],screen['cap'])
    global_methods={}
    for j in (-1,0,1,2,3,4):
        sel=g==j if j>=0 else np.ones(len(g),bool)
        if not sel.any(): continue
        q=p[sel].mean(); obs=rf[sel].mean(0); z=score[sel]; res=[]
        for (date,idx),(mu,cal,ins,n,source_rate) in refs.items():
            if idx!=j: continue
            rff,sep=rate_rff(*mu,obs)
            s0,s1,s2=sweep(*cal,z,cfg['cdf_min_gap']); sin=sweep(*ins,z,cfg['cdf_min_gap'])[0]
            kd=score_density(*cal,z,cfg['score_bandwidth']); res.append((rff,s0,s1,s2,kd,sin,sep))
            details.append(dict(group=j,source=str(date)[:10],rate_rff=rff,rate_cs=s0,rate_cs_insample=sin,rate_kde=kd,
                                separation=sep,source_rate=source_rate,n0=n[0],n1=n[1],forecast_base=q,
                                ref0_projection=float(mu[0]@(mu[1]-mu[0])),ref1_projection=float(mu[1]@(mu[1]-mu[0]))))
        values=np.array(res).reshape(-1,7)
        median=lambda k: float(np.median(values[np.isfinite(values[:,k]),k])) if np.isfinite(values[:,k]).any() else q
        if j<0:
            for k,ix in [('global_sweep',1),('global_median',2),('global_tsmax',3),('global_kde',4),('global_sweep_insample',5)]:
                global_methods[k]=reconcile(p,float(np.clip(median(ix),.001,.999)),w)
            global_methods['global_sweep_cap']=reconcile(p,anchor+w*clip(median(1)-anchor),w)
            continue
        supported=len(values)>0 and np.median(values[:,6])>=cfg['min_separation'] and len(z)>=cfg['min_class']*2
        spread=np.ptp(values[:,0]) if len(values)>1 else .10
        rel=(1/(1+spread/.10)) if supported else 0
        useful=median(0) if supported else q
        rates['seg_direct'][j]=float(np.clip(q+w*(useful-q),.001,.999))
        rates['seg_cap'][j]=q+w*clip(useful-q)
        rates['seg_hetero'][j]=q+w*rel*clip(useful-q)
        rates['seg_sweep_cap'][j]=q+w*rel*clip(median(1)-q)
        rates['seg_kde_cap'][j]=q+w*rel*clip(median(4)-q)
    ix,ms=joint; logp=np.column_stack([m.score_samples(x[:,ix]) for m in ms]); nll=marginal_nll(logp)
    from scipy.special import softmax
    post=softmax(t.logpdf(GRID[1:-1],3,loc=anchor,scale=.03)-20*(nll-nll.min())); rev=float(post@GRID[1:-1]); q=p.mean()
    return dict(ebm_cap=p,v7=v7,hier_micro=reconcile(expit(logit(np.clip(p,1e-8,1-1e-8))+w*h[g]),q,1),
                rev_tempered=reconcile(p,q+w*(rev-q),1),rev_blend=reconcile(p,q+w*cfg['revolution_weight']*(rev-q),1),
                **global_methods,**{k:local_reconcile(p,g,r) for k,r in rates.items()}),g,details


def run(out):
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    cfg=json.loads(CFG.read_text()); screen,v7,fr,views,ebm=[json.loads(p.read_text()) for p in CONFIGS]
    rev=json.loads(REV_CFG.read_text()); rep=json.loads(RESEARCH.read_text()); frame,fields=load(DATA)
    folds=[]; micro=[]; seg=[]; refs=[]; sims=[]; stres=[]
    for proto in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],proto):
            key=dict(protocol=proto,month=month); tr,va=frame.loc[i],frame.loc[j]; y=va[Y].to_numpy(); seed=fr['seed']
            b=fit(tr,fields,v7,views['views'],ebm,seed); ref=train_refs(tr,fields,b,views,seed,cfg)
            ix=[b['d']['nums'].index(c) for c in rep['latent_fields']]; h=matrix(b['d'],tr)[0][:,ix]; yy=tr[Y].to_numpy()
            joint=(ix,[gmm(h[yy==c],rev['seeds'][0],rev['components'],rev['max_rows']) for c in (0,1)])
            bank,g,details=predict(b,va.drop(columns=Y),ref,screen,cfg,joint); refs.extend(key|x for x in details)
            parts=list(partitions(len(y),20,fr['partition_seeds'])); sizes=np.bincount(parts[0][1]);
            for name,p in bank.items():
                folds.append(key|dict(method=name,**evaluate(y,p,parts)))
                S,V,B,R=pair_stats(reconcile(p,bank['ebm_cap'].mean(),1),y,sizes)
                micro.append(key|dict(method=name,residual_sample_variance=S,expected_lot_variance=V,common_macro_bias=B,expected_lot_rmse=R))
                for k in np.unique(g):
                    s=g==k
                    seg.append(key|dict(method=name,group=k,n=int(s.sum()),share=s.mean(),real=y[s].mean(),estimate=p[s].mean(),
                                        signed_pp=100*(p[s]-y[s]).mean(),contribution_pp=100*(p[s]-y[s]).sum()/len(y)))
            seeds=range(cfg['private_seed'],cfg['private_seed']+cfg['private_partitions'])
            sims.extend(key|dict(scenario='observed',**x) for x in private_scores(y,bank,seeds))
            if proto=='rolling':
                for kind,f,truth,_,_ in stress_cases(va,y,bank['v7'],fields,seed):
                    if kind not in cfg['stress']: continue
                    pp=bank if kind in ('low_demand','shock_intercept','top_shock') else predict(b,f.drop(columns=Y),ref,screen,cfg,joint)[0]
                    z=private_scores(truth,pp,seeds); sims.extend(key|dict(scenario=kind,**m) for m in z)
                    for n,p in pp.items():
                        mae=evaluate(truth,p,parts)['mae']; stres.append(key|dict(scenario=kind,method=n,rate=float(p.mean()),actual_rate=float(truth.mean()),mae=mae))
            print(proto,month,flush=True)
            for name,rows in [('fold_metrics',folds),('micro_variance_analysis',micro),('segment_errors',seg),('segment_references',refs),
                              ('private_evaluation_simulation',sims),('stress',stres)]: pd.DataFrame(rows).to_csv(out/(name+'.csv'),index=False)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--out',type=Path,required=True); a=p.parse_args(); a.out.mkdir(parents=True); run(a.out)
