"""History-only information audit; no September loader or exporter."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.linear_model import LogisticRegression

from competitive import load
from max_segment import private_scores, pair_stats
from run_v8 import evaluate
from run_v7 import stress_cases
from tadq.data import DATE,Y,sha
from tadq.evaluation import partitions,reconcile,splits
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate,fit_design,matrix,quality
from tadq.research.v8 import fit_intensity,intensity

CFG=Path('configs/last_breakthrough/protocol.json')


def bridge(A,b,ridge):
    A,b=np.asarray(A,float),np.asarray(b,float)
    if len(A)<A.shape[1]: return None,0.,np.nan
    s=np.linalg.svd(A,compute_uv=False); ratio=s[-1]/s[0] if s[0] else 0.
    # Regularize against a constant mean, not zero; report fit residual separately from rank.
    P=ridge*len(A)*np.eye(A.shape[1]); h=np.linalg.solve(A.T@A+P,A.T@b+P@np.full(A.shape[1],b.mean()))
    return h,ratio,float(np.sqrt(np.mean((A@h-b)**2)))


def synthetic():
    u=np.array([.15,.50,.80]); W=np.array([.18,.80]); Y=np.array([.08,.42]); target=.63
    for name,w,wt,shift in [('pure',W,W,0),('weak',np.array([.49,.51]),np.array([.49,.51]),0),
                            ('dependent',W,W,0),('proxy_drift',W,np.array([.28,.94]),0),('invisible',W,W,.10),('one_domain',W,W,0)]:
        v=u[:1] if name=='one_domain' else u
        a=(1-v)*w[0]+v*w[1]; b=(1-v)*Y[0]+v*Y[1]; t=(1-target)*wt[0]+target*wt[1]
        # Direct proxy-outcome dependence, outside the latent-only structural model.
        if name=='dependent': b=b+.20*(a-.5)+.10*v**2
        h,s,e=bridge(np.c_[1-a,a],b,.0001); truth=(1-target)*Y[0]+target*Y[1]+shift
        if name=='dependent': truth+=.20*(t-.5)+.10*target**2
        yield dict(world=name,truth=truth,estimate=(np.array([1-t,t])@h if h is not None else np.nan),ratio=s,rmse=e)


def days(p): return (pd.Period(p,freq='M')+1).days_in_month


def proxy_fields(tr,va):
    hs=tr.NRO_MESES_ACTIVO_ENT_ULT60M.median(); recent=tr.RATIOSALDO_RCC_3M.median()
    def enc(f):
        # Explicit missingness state for X; require binary W and Z observed for fitting.
        x=np.where(f.SALCAP_TOT_RCC.isna(),2,f.SALCAP_TOT_RCC>0).astype(int)
        w=f.NRO_MESES_ACTIVO_ENT_ULT60M.gt(hs).to_numpy(int)
        z=f.RATIOSALDO_RCC_3M.gt(recent).to_numpy(int)
        valid=f[['NRO_MESES_ACTIVO_ENT_ULT60M','RATIOSALDO_RCC_3M']].notna().all(axis=1).to_numpy()
        return x,w,z,valid
    return enc(tr),enc(va)


def proxy_rates(training,target,y,domains,p,cfg,seed):
    x,w,z,ok=training; xx,ww,zz,good=target; methods={}; diag=[]
    shuffled=domains.copy(); rng=np.random.default_rng(seed)
    for v in np.unique(x): shuffled[x==v]=rng.permutation(domains[x==v])
    for kind,g,use_z in [('domain',domains,False),('domain_z',domains,True),('permuted_domain',shuffled,False)]:
        pred=p.copy()
        for k in np.unique(xx):
            take=(xx==k)&good
            if not take.any():continue
            A=[]; b=[]; support=True
            for dom in np.unique(g):
                for zz0 in ([0,1] if use_z else [-1]):
                    mask=ok&(x==k)&(g==dom)&((z==zz0) if use_z else True)
                    if mask.sum()<cfg['min_cell']: support=False; continue
                    a=w[mask].mean(); A.append([1-a,a]);b.append(y[mask].mean())
            h,s,e=bridge(np.asarray(A).reshape(-1,2),b,cfg['ridge'][0]); h2,_,_=bridge(np.asarray(A).reshape(-1,2),b,cfg['ridge'][1]); use=np.unique(g).size>=2 and support and h is not None
            delta=100*abs((h2-h)[ww[take]].mean()) if h is not None else np.nan
            extrap=float(((h<0)|(h>1)).any()) if h is not None else np.nan
            reason='accepted' if use and s>=cfg['min_singular_ratio'] and e<=cfg['max_moment_rmse'] and delta<=cfg['max_sensitivity_pp'] and not extrap else 'fallback'
            diag.append(dict(method=kind,stratum=int(k),n_target=int(take.sum()),rows=len(A),domains=len(np.unique(g)),ratio=s,rmse=e,sensitivity_pp=delta,outside_unit=extrap,status=reason,
                             reason='one_domain' if np.unique(g).size<2 else 'support' if not support else 'rank' if s<cfg['min_singular_ratio'] else 'residual' if e>cfg['max_moment_rmse'] else 'range' if extrap else 'sensitivity' if delta>cfg['max_sensitivity_pp'] else 'accepted'))
            if reason=='accepted':pred[take]=h[ww[take]]
        # Freeze composition to control for W-only allocation quality.
        methods[kind+'_bridge']=reconcile(p,float(np.clip(pred.mean(),.001,.999)),1)
    return methods,diag


def run(out):
    cfg=json.loads(CFG.read_text()); fr,v7=[json.loads(Path(n).read_text()) for n in ('configs/frozen.json','configs/v7.json')]
    ctl=pd.DataFrame(synthetic()); assert abs(ctl.iloc[0].estimate-ctl.iloc[0].truth)<.001 and ctl.iloc[-1].ratio==0
    assert abs(ctl.query("world=='invisible'").estimate.iloc[0]-ctl.iloc[0].estimate)<1e-12
    ctl.to_csv(out/'synthetic_bridge.csv',index=False)
    f,fields=load(Path('datos')); assert set(f[DATE].dt.strftime('%Y-%m'))=={'2025-05',*cfg['allowed_target_months']}
    prev=pd.read_csv('experiments/final_competitive_research/portfolio/fold_metrics.csv'); prev=prev[prev.method.eq('ebm_cap')].set_index(['protocol','month'])
    rows=[]; diagnostics=[]; sim=[]; stress=[]; exposure=[]
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(f[DATE],protocol):
            k=dict(protocol=protocol,month=month); tr,va=f.loc[i],f.loc[j]; y=tr[Y].to_numpy(); truth=va[Y].to_numpy()
            d=fit_design(tr,fields,v7); x,z=(np.column_stack(matrix(d,a)) for a in (tr,va)); g,ms=pd.factorize(tr[DATE],sort=True)
            beta,alpha=fit_shared(x,y,g,c=v7['C']); bi,ai=fit_intensity(x,y,g,v7['C'],np.r_[beta,alpha]); Ds=np.array([days(str(a)[:7]) for a in ms]); D=days(month)
            prior=np.bincount(g,weights=y)/np.bincount(g); w=quality(d,va,v7)['weight']
            rate_s=lambda zs,a,fun:np.array([fun(zs+c).mean() for c in a]); ref=np.median(prior)
            p=expit(z@beta+np.median(alpha)); r=controlled_rate(prior,rate_s(z@beta,alpha,expit),w,.005,.12); p=reconcile(p,r,w)
            def predict(frame,diagnose=False):
                V=np.column_stack(matrix(d,frame)); q=quality(d,frame,v7)['weight']; vv=V@bi; u=V@beta
                daily=ai-np.log(Ds); normalized=-np.expm1(D/Ds*np.log1p(-prior)); trans=rate_s(vv,daily+np.log(D),intensity)
                c0=controlled_rate(prior,rate_s(vv,ai,intensity),q,.005,.12); cD=controlled_rate(normalized,trans,q,.005,.12); old=controlled_rate(prior,rate_s(u,alpha,expit),q,.005,.12)
                base=reconcile(expit(u+np.median(alpha)),old,q)
                a0=expit(u+np.median(alpha)); dx,dz=proxy_fields(tr,frame); tx,tw,tv=dx[0],dx[1],dx[3]
                lr=LogisticRegression().fit(np.column_stack((tx,tw,tv)),y)
                bridge_bank,detail=proxy_rates(dx,dz,y,g,base,cfg,fr['seed'])
                if diagnose: diagnostics.extend(k|row for row in detail)
                if not q: bridge_bank={key:base for key in bridge_bank}
                out=dict(v7_same_reference=base,median=reconcile(a0,ref,q),ordinary_proxy=lr.predict_proba(np.column_stack((dz[0],dz[1],dz[3])))[:,1],
                         cloglog_no_offset=reconcile(intensity(vv+np.median(ai)),c0,q),cloglog_offset=reconcile(intensity(vv+np.median(daily)+np.log(D)),cD,q),
                         daily_only=reconcile(a0,float(np.median(normalized)),q))
                # Segment daily intensity references: card-use status, no target labels.
                status=lambda frame:np.where(frame.MTOUSO_TARJETA_RCC.isna(),2,frame.MTOUSO_TARJETA_RCC.gt(0)); hs=status(tr); ts=status(frame); seg=out['daily_only'].copy()
                if q:
                    for val in (0,1):
                        src=[(hs==val)&(g==c) for c in range(len(Ds))]; dest=ts==val
                        if dest.any() and all(s.sum()>=500 for s in src):
                            rates=np.clip([y[s].mean() for s in src],1e-6,1-1e-6); seg[dest]=reconcile(a0[dest],float(np.median(-np.expm1(D/Ds*np.log1p(-rates)))),q)
                return out|bridge_bank|{'daily_segment':seg}
            bank=predict(va.drop(columns=Y),True); gap=prev.loc[(protocol,month)]
            rows.append(k|gap.to_dict()); parts=list(partitions(len(va),20,fr['partition_seeds'])); sizes=np.bincount(parts[0][1])
            for name,a in bank.items():rows.append(k|dict(method=name,expected_lot_variance=pair_stats(a,truth,sizes)[1],**evaluate(truth,a,parts)))
            # Same 128 partition seeds as the archived principal, but only aggregate baseline is available.
            for row in private_scores(truth,bank|{'ebm_cap':bank['v7_same_reference']},range(cfg['private_seed'],cfg['private_seed']+cfg['private_partitions'])):
                if row['method']=='ebm_cap': continue
                row['delta14_vs_replayed_v7']=row.pop('delta14'); row['beat_replayed_v7']=row.pop('beat_principal')
                sim.append(k|row)
            exposure.extend(k|dict(source=str(t)[:10],source_days=int(l),target_days=D,monthly_intercept=a,daily_intercept=a-np.log(l),reference_rate=b) for t,l,a,b in zip(ms,Ds,ai,prior))
            if protocol=='rolling':
                for name,X,yy,_,_ in stress_cases(va,truth,p,fields,fr['seed']):
                    if name not in ('low_demand','shock_intercept','covariate_mix','mask6_exact'): continue
                    b=bank if name in ('low_demand','shock_intercept') else predict(X.drop(columns=Y));
                    for m,a in b.items(): stress.append(k|dict(scenario=name,method=m,mae=evaluate(yy,a,parts)['mae']))
            print(protocol,month,flush=True)
    df=pd.DataFrame(rows); df['signed_pp']=100*(df.rate-df.actual_rate); master=df.pivot_table(index='method',columns='protocol',values='mae'); rolling=df.query("protocol=='rolling'");master['normal']=rolling.query("month!='2025-07'").groupby('method').mae.mean();master['july']=rolling.query("month=='2025-07'").groupby('method').mae.mean()
    old=pd.read_csv('experiments/predictive_breakthrough/panel/paired_14.csv').query("scenario=='observed' and method=='ebm_cap'")
    for name,data in [('fold_metrics',df),('experiment_master',master.reset_index()),('bridge_diagnostics',pd.DataFrame(diagnostics)),('private14',pd.DataFrame(sim)),('archived_principal14',old),('exposure_offsets',pd.DataFrame(exposure)),('stress',pd.DataFrame(stress))]:data.to_csv(out/(name+'.csv'),index=False)
    paths=[CFG,Path(__file__),Path('datos/entrenamiento.csv'),Path('datos/diccionario.xlsx'),*out.glob('*.csv')];(out/'manifest.json').write_text(json.dumps({p.as_posix():sha(p) for p in paths},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True);run(a.out)
