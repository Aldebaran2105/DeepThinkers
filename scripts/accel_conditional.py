"""Continuous CPSM, amortization audit and fixed-weight macro combinations."""
import argparse
import json
import platform
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import scipy
import sklearn
from scipy.special import expit, logit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import SplineTransformer

from competitive import load
from run_v8 import evaluate
from tadq.data import DATE,Y,sha
from tadq.evaluation import partitions,reconcile,splits
from tadq.research.accel_conditional import em,solve
from tadq.research.autonomous import project_mixture
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate,fit_design,matrix,quality


def calibrated_model(x,t,y,idx,hold,c):
    model=LogisticRegression(C=c,max_iter=250).fit(x[idx],y[idx]); s=model.decision_function(x[hold])
    cal=LogisticRegression(C=1).fit(s[:,None],y[hold]); b=float(cal.coef_[0,0]); a=float(cal.intercept_[0]); p=expit(a+b*s)
    return a+b*model.decision_function(t),np.r_[a+b*model.intercept_[0],b*model.coef_[0]],dict(
        brier=brier_score_loss(y[hold],p),log_loss=log_loss(y[hold],p),slope=b,intercept=a)


def amortization(a,b,y,group,cfg,design):
    cols=['MESES_PENDIENTES_MAX','AVANCE_MONTO_MAX','NRO_CUO_PAG_MIN']; ix=[design['nums'].index(c) for c in cols]
    def audit(u,v,label,keep):
        f0,f1=[u[label==j].mean(axis=0) for j in (0,1)]; h=v.mean(axis=0); d=f1-f0
        mass=np.sum(d*d); terms=(h-f0)*d/mass if mass else np.zeros(len(d))
        return dict(**project_mixture(f0,f1,h),terms=dict(zip(keep,map(float,terms))),
            shifts=dict(zip(keep,map(float,h-u.mean(axis=0)))))
    x,t=a[:,ix],b[:,ix]; allfit=audit(x,t,y,cols)
    loo={c:audit(np.delete(x,i,axis=1),np.delete(t,i,axis=1),y,[k for k in cols if k!=c]) for i,c in enumerate(cols)}
    refs={str(m):audit(x[group==m],t,y[group==m],cols) for m in np.unique(group)}
    tight=audit(np.clip(x,-2,2),np.clip(t,-2,2),y,cols)
    return dict(full=allfit,without=loo,references=refs,clip2=tight)


def fold(tr,va,fields,cfg,v7,frozen,previous,coarse):
    start=perf_counter(); d=fit_design(tr,fields,v7)
    a,b=np.column_stack(matrix(d,tr)),np.column_stack(matrix(d,va)); y=tr[Y].to_numpy()
    g,_=pd.factorize(tr[DATE],sort=True); rr=np.bincount(g,weights=y)/np.bincount(g)
    beta,alpha=fit_shared(a,y,g,c=v7['C']); w=quality(d,va,v7)['weight']; zz=b@beta
    anchor=controlled_rate(rr,np.array([expit(zz+h).mean() for h in alpha]),w,v7['composition_cap'],.12)
    raw=expit(zz+np.median(alpha)); f=list(partitions(len(va),20,frozen['partition_seeds'])); yt=va[Y].to_numpy()
    rows=[]; runtime=[]; details={}; adapt={}
    def score(name,family,r):
        chosen=anchor+w*(r-anchor)
        rows.append(dict(method=name,family=family,**evaluate(yt,reconcile(raw,chosen,w),f)))
    for name,cols in cfg['partitions'].items():
        k=[d['nums'].index(c) for c in cols]; flags=[v+len(d['nums']) for v in k]
        for basis in ('linear','spline'):
            tic=perf_counter(); z=a[:,k+flags]; zt=b[:,k+flags]; x,xt=a,b
            idx,hold=train_test_split(np.arange(len(y)),test_size=.25,random_state=frozen['seed'],stratify=g*2+y)
            if basis=='spline':
                sc=SplineTransformer(n_knots=5,degree=2,knots='uniform',include_bias=False)
                sx=[d['nums'].index(c) for c in sorted(set(cfg['spline_cols']+cols))]
                st=sc.fit(a[idx][:,sx]); x=np.c_[a,st.transform(a[:,sx])]; xt=np.c_[b,st.transform(b[:,sx])]
                sz=SplineTransformer(n_knots=5,degree=2,include_bias=False).fit(z[idx,:len(k)])
                z=np.c_[z,sz.transform(z[:,:len(k)])]; zt=np.c_[zt,sz.transform(zt[:,:len(k)])]
            logz,theta,calz=calibrated_model(z,zt,y,idx,hold,cfg['c_source'])
            logx,_,calx=calibrated_model(x,xt,y,idx,hold,cfg['c_source'])
            llr=np.clip(logx-logz,-cfg['log_ratio_clip'],cfg['log_ratio_clip']); zt=np.c_[np.ones(len(va)),zt]
            key=f'{name}_{basis}'; detail=dict(cal_all=calx,cal_z=calz,llr_sd=float(llr.std()),fits={})
            for l in cfg['macro_penalty']:
                prior,out=solve(zt,llr,theta,anchor,l,cfg['slope_penalty']); score(f'cps_{key}_k{l:g}','CPS continuo',out['rate'])
                detail['fits'][str(l)]=out
                if l==0: adapt[key]=out['rate']
            if basis=='linear':
                rate,ok,n=em(zt,llr,theta,cfg['slope_penalty'],steps=150)
                detail['em']=dict(rate=rate,converged=ok,iterations=n)
            details[key]=detail; runtime.append(dict(method=f'cps_{key}',seconds=perf_counter()-tic,kind='source_fit_and_optimization'))
    tic=perf_counter(); audit=amortization(a,b,y,g,cfg,d)
    prior=previous.set_index('method').rate
    bank=np.array([prior['linear_amortizacion'],prior['rff_all'],adapt['rcc_z_linear'],adapt['ent_z_linear']]); mid=np.median(bank)
    for src,r in [('median',mid),('amort',bank[0]),('rff',bank[1])]:
        for v in cfg['shrinkage']: score(f'blend_{src}_{v:g}','Shrinkage macro',anchor+v*(r-anchor))
    disp=np.median(abs(bank-mid)); reliability=.5/(1+disp/.02)
    score('blend_continuous','Fiabilidad continua',anchor+reliability*(mid-anchor))
    score('median_plus_v7','Combinación macro',float(np.median(np.r_[bank,anchor])))
    band=coarse.iloc[0]; valid=pd.notna(band.lower)
    score('partial_projection','Identificación parcial',float(np.clip(anchor,band.lower,band.upper)) if valid else anchor)
    score('partial_midpoint','Identificación parcial',(band.lower+band.upper)/2 if valid else anchor)
    runtime.append(dict(method='macro_combinations_audit',seconds=perf_counter()-tic,kind='cached_rates'))
    return dict(rows=rows,runtime=runtime,diagnostics=details,amortization=audit,seconds=perf_counter()-start,
                anchor=anchor,quality=w,disagreement=float(disp),continuous_weight=float(reliability),partial_available=bool(valid))


def main():
    p=argparse.ArgumentParser(); p.add_argument('--out',required=True,type=Path); args=p.parse_args()
    cp,vp,fp,prev,coarse=map(Path,['configs/acceleration/conditional.json','configs/v7.json','configs/frozen.json',
        'experiments/autonomous/fold_metrics.csv','experiments/autonomous/coarsening-v1/contamination_coarsened.csv'])
    cfg,v7,frozen=[json.loads(x.read_text()) for x in (cp,vp,fp)]; data=Path('datos')
    paths=[cp,vp,fp,prev,coarse,Path(__file__),data/'entrenamiento.csv',data/'diccionario.xlsx',*map(Path,[
        'src/tadq/research/accel_conditional.py','src/tadq/research/v7.py','src/tadq/research/regime.py','src/tadq/evaluation.py',
        'src/tadq/research/autonomous.py','scripts/run_v8.py','scripts/competitive.py'])]
    args.out.mkdir(parents=True); (args.out/'manifest.json').write_text(json.dumps(dict(config=cfg,
        versions=[platform.python_version(),np.__version__,pd.__version__,scipy.__version__,sklearn.__version__],
        hashes={x.as_posix():sha(x) for x in paths},seeds=frozen['partition_seeds']),indent=2))
    old,bands=pd.read_csv(prev),pd.read_csv(coarse); frame,fields=load(data); rows=[]; times=[]
    for proto in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],proto):
            o=old[(old.protocol==proto)&(old.month==month)]; b=bands[(bands.protocol==proto)&(bands.month==month)&(bands.eps==cfg['coarse_tolerance'])]
            result=fold(frame.loc[i],frame.loc[j],fields,cfg,v7,frozen,o,b)
            assert abs(result['anchor']-o[o.method=='v7'].rate.iloc[0])<1e-10
            key=dict(protocol=proto,month=month)
            (args.out/f'{proto}-{month}.json').write_text(json.dumps(result,default=lambda x:x.item(),allow_nan=False))
            rows.extend(key|r for r in result['rows']); times.extend(key|r for r in result['runtime'])
            times.append(key|dict(method='fold_total',seconds=result['seconds'],kind='wall'))
            print(proto,month,round(result['seconds'],2),flush=True)
    pd.DataFrame(rows).to_csv(args.out/'fold_metrics.csv',index=False,mode='x'); pd.DataFrame(times).to_csv(args.out/'runtime.csv',index=False,mode='x')


if __name__=='__main__': main()
