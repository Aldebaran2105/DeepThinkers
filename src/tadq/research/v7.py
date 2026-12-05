"""Bounded transport and input-quality controls; no lot or calendar predictor."""
import numpy as np
import pandas as pd
from scipy.special import expit, logit
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from tadq.data import CATS, DATE, RESERVED, Y, require
from tadq.evaluation import reconcile
from tadq.models import prepare
from .competitive import robust_location
from .regime import fit_shared


def numeric(frame, cols):
    x = frame[list(cols)].to_numpy(dtype=float, na_value=np.nan)
    require(not np.isinf(x).any(), 'Infinito en entrada de v7')
    return x


def fit_design(frame, fields, cfg):
    require(not(set(fields)&RESERVED), 'Metadatos prohibidos')
    nums=tuple(c for c in fields if c not in CATS)
    x=numeric(frame,nums)
    require(np.isfinite(x).any(axis=0).all(),'Sin soporte histórico para una variable numérica')
    lo,hi=np.nanquantile(x,cfg['winsor'],axis=0)
    med=np.nanmedian(x,axis=0)
    nonzero=np.where(abs(x)>0,abs(x),np.nan)
    scales=np.array([np.nanmedian(v) if np.isfinite(v).any() else np.inf for v in nonzero.T])
    cat=prepare(frame[list(CATS)],CATS,'logistic')
    enc=OneHotEncoder(handle_unknown='ignore',sparse_output=False,min_frequency=.002).fit(cat)
    missing=frame[list(fields)].isna().groupby(frame[DATE]).mean().max()
    model=dict(fields=tuple(fields),nums=nums,lo=lo,hi=hi,med=med,scales=scales,enc=enc,missing=missing,
               log_ix=[nums.index(c) for c in cfg['log_fields']],
               pairs=[tuple(nums.index(c) for c in pair) for pair in cfg['interactions']])
    model['std']=StandardScaler().fit(numeric_transform(model,x))
    return model


def numeric_transform(model,x):
    q=np.clip(np.where(np.isnan(x),model['med'],x),model['lo'],model['hi'])
    j=model['log_ix']; q[:,j]=np.sign(q[:,j])*np.log1p(np.abs(q[:,j])/model['scales'][j])
    return q


def matrix(model,frame):
    require(set(model['fields'])<=set(frame), 'Esquema incompleto: no se inventan columnas')
    x=numeric(frame,model['nums'])
    z=model['std'].transform(numeric_transform(model,x)).clip(-5,5)
    cats=model['enc'].transform(prepare(frame[list(CATS)],CATS,'logistic'))
    # Unscaled flags prevent 1/sqrt(freq) amplification. No coefficient for unseen indicators.
    a=np.column_stack([z,np.isnan(x),cats]); extra=np.column_stack([np.clip(z[:,i]*z[:,j],-6,6) for i,j in model['pairs']])
    return a,extra


def quality(model,frame,cfg):
    require(not frame.empty and set(model['fields'])<=set(frame),
            'Esquema incompleto o cartera vacía: no se inventan columnas')
    x=numeric(frame,model['nums'])
    miss=(frame[list(model['fields'])].isna().mean()-model['missing']).clip(lower=0)
    m=float(miss.max()); reasons=[]
    def fade(v,a,b): return float(np.clip((b-v)/(b-a),0,1))
    vm=fade(m,cfg['quality_missing_grace'],cfg['quality_missing_stop'])
    if vm<1: reasons.append('excess_missing')
    scale=0.
    for j, scale_ref in enumerate(model['scales']):
        if not np.isfinite(scale_ref) or model['hi'][j]<=model['lo'][j]: continue
        col=x[:,j]; nz=abs(col[np.isfinite(col)&(col!=0)])
        if len(nz)<max(20,.1*len(col)): continue
        ratio=np.median(nz)/scale_ref
        outside=np.mean((col<model['lo'][j])|(col>model['hi'][j]))
        if ratio>cfg['quality_scale_ratio'] or ratio<1/cfg['quality_scale_ratio']:
            scale=max(scale,float(outside))
    vs=fade(scale,.25,.65)
    if vs<1: reasons.append('scale_and_support')
    a=prepare(frame[list(CATS)],CATS,'logistic')
    u=max(float((~a[c].isin(levels)&frame[c].notna()).mean()) for c,levels in zip(CATS,model['enc'].categories_))
    vu=fade(u,cfg['quality_unknown_grace'],cfg['quality_unknown_stop'])
    if vu<1: reasons.append('unknown_categories')
    return dict(weight=min(vm,vs,vu),excess_missing=m,scale_support=scale,unknown=u,reasons=reasons)


def fit_models(train,fields,cfg):
    d=fit_design(train,fields,cfg)
    a,e=matrix(d,train)
    g,_=pd.factorize(train[DATE],sort=True); y=train[Y].to_numpy()
    fits={}
    for key,x in [('robust',a),('interaction',np.column_stack([a,e]))]:
        b,alpha=fit_shared(x,y,g,c=cfg['C'])
        fits[key]=dict(beta=b,alpha=alpha)
    rates=np.bincount(g,weights=y)/np.bincount(g)
    return dict(design=d,fits=fits,rates=rates,cfg=cfg)


def logits_for(bundle,frame):
    a,e=matrix(bundle['design'],frame)
    return {'robust':a@bundle['fits']['robust']['beta'],
            'interaction':np.column_stack([a,e])@bundle['fits']['interaction']['beta']}


def controlled_rate(rates, transported, weight, cap, radius=None):
    """Shrink standardized rates toward observed rates; bound *each* transport correction."""
    require(0<=weight<=1 and cap>=0,'Peso o límite de transporte inválido')
    rates=np.asarray(rates); transported=np.asarray(transported)
    if weight==0:
        return float(np.median(rates))
    r=np.clip(rates+weight*np.clip(transported-rates,-cap,cap),1e-6,1-1e-6)
    if radius is None: return float(np.median(r))
    # Median fallback at zero quality; robust-location weight scales continuously.
    return float((1-weight)*np.median(r)+weight*expit(robust_location(logit(r),radius)))


def transport(z,alpha):
    return np.array([expit(z+b).mean() for b in alpha])


def infer(bundle,frame,method='v7_simple'):
    require(method in {'v7_simple','v7_full','guard_only'},'Método v7 desconocido')
    q=quality(bundle['design'],frame,bundle['cfg']); w=q['weight']
    if w==0:
        return np.full(len(frame),np.median(bundle['rates'])),q
    z=logits_for(bundle,frame); key='interaction' if method=='v7_full' else 'robust'
    fit=bundle['fits'][key]
    raw=expit(z[key]+np.median(fit['alpha']))
    t=transport(z[key],fit['alpha'])
    r=controlled_rate(bundle['rates'],t,w,0 if method=='guard_only' else bundle['cfg']['composition_cap'],
                      .12 if method=='v7_full' else None)
    return reconcile(raw,r,w),q
