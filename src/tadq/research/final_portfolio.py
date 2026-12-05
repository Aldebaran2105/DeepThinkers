"""Frozen RFF reference bank and separate macro/micro heads."""
import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.kernel_approximation import RBFSampler

from tadq.data import DATE, Y
from tadq.evaluation import reconcile
from .multisource import project
from .regime import fit_shared
from .v7 import controlled_rate, fit_design, matrix, quality


def fit(train,fields,v7,views,ebm,seed,with_ebm=True):
    d=fit_design(train,fields,v7); x=np.column_stack(matrix(d,train)); y=train[Y].to_numpy()
    g,months=pd.factorize(train[DATE].dt.strftime('%Y-%m'),sort=True)
    beta,alpha=fit_shared(x,y,g,c=v7['C']); n=np.array([[( (g==i)&(y==j)).sum() for j in (0,1)] for i in range(len(months))])
    mappers=[]; blocks=[]
    for name,cols in views.items():
        ix=[d['nums'].index(c) for c in cols]; ix += [i+len(d['nums']) for i in ix]
        k=RBFSampler(gamma=.5/len(cols),n_components=32,random_state=seed); u=k.fit_transform(x[:,ix])
        blocks.append(np.array([[u[(g==i)&(y==j)].mean(axis=0) for j in (0,1)] for i in range(len(months))])); mappers.append((name,ix,k))
    model=None
    if with_ebm:
        from interpret.glassbox import ExplainableBoostingClassifier
        from joblib import parallel_config
        from threadpoolctl import threadpool_limits
        model=ExplainableBoostingClassifier(**ebm['ebm'],random_state=seed,n_jobs=ebm['threads'])
        with parallel_config(backend='threading'),threadpool_limits(limits=ebm['threads']): model.fit(x,y)
    return dict(d=d,beta=beta,alpha=alpha,n=n,months=list(months),mappers=mappers,mu=np.concatenate(blocks,axis=2),ebm=model,v7=v7)


def infer(bundle,frame,cfg):
    d=bundle['d']; n=bundle['n']; v7=bundle['v7']; w=quality(d,frame,v7)['weight']; hist=n[:,1]/n.sum(axis=1)
    x=np.column_stack(matrix(d,frame)); z=x@bundle['beta']; transported=np.array([expit(z+h).mean() for h in bundle['alpha']]); a=controlled_rate(hist,transported,w,.005,.12)
    raw=expit(z+np.median(bundle['alpha'])); base=reconcile(raw,a,w)
    if w==0: return {k:base.copy() for k in ('v7','ebm','direct','cap','ebm_cap','relative_cap','reliable_cap')},dict(quality=w,anchor=a)
    mu=bundle['mu']; t=np.concatenate([m.transform(x[:,ix]).mean(axis=0) for _,ix,m in bundle['mappers']]); d=mu[:,1]-mu[:,0]
    pairs=np.array([project(pair,t) for pair in mu]); r=pairs[:,0]; med=float(np.median(r)); per_anchor=hist+np.clip(transported-hist,-.005,.005)
    relative=float(np.median(r-per_anchor)); drops=[np.median(np.delete(r,j)) for j in range(len(r))] if len(r)>1 else [med]
    influence=max(abs(np.array(drops)-med)); reliability=1/(1+influence/cfg['influence_scale']); scale=cfg['weight']; limit=cfg['cap']
    cap=lambda delta,weight=1.: a+w*np.clip(scale*weight*delta,-limit*weight,limit*weight)
    e=raw if bundle['ebm'] is None else expit(bundle['ebm'].decision_function(x))
    out={k:reconcile(p,rate,w) for k,p,rate in [('v7',raw,a),('ebm',e,a),('direct',raw,a+w*(med-a)),('cap',raw,cap(med-a)),
        ('ebm_cap',e,cap(med-a)),('relative_cap',raw,cap(relative)),('reliable_cap',raw,cap(med-a,reliability))]}
    return out,dict(quality=w,anchor=a,rates=r.tolist(),raw_rates=pairs[:,1].tolist(),reference_anchors=per_anchor.tolist(),
        separation=np.linalg.norm(d,axis=1).tolist(),influence=float(influence),reliability=float(reliability),
        family_projection={name:((d[:,i*32:(i+1)*32]*(t-mu[:,0])[:,i*32:(i+1)*32]).sum(axis=1)/(d*d).sum(axis=1)).tolist()
            for i,(name,_,_) in enumerate(bundle['mappers'])})
