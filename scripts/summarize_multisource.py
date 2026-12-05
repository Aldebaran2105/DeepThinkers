"""Publish aggregate audit, decision sensitivity and deduplicated comparisons."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import ndtr


def scenario_summary(s, draws):
    report=[]; s=s[s.scenario.str.startswith('level_')]
    table=s.groupby(['scenario','method']).mae.mean().unstack(); regret=table.sub(table.min(axis=1),axis=0)
    weights=[('neutral',.8,.1,.1),('upward',.6,0,.4),('downward',.6,.4,0),('stress_balanced',.4,.3,.3)]
    for case,normal,down,up in weights:
        w=np.array([down/2,down/2,normal,up/2,up/2]); axes=['level_-0.10','level_-0.03','level_+0.00','level_+0.03','level_+0.10']
        for name in table:
            report.append(dict(kind='scenario_weights',case=case,method=name,expected_mae=w@table.loc[axes,name],
                               worst_mae=table[name].max(),expected_regret=w@regret.loc[axes,name],worst_regret=regret[name].max()))
        # Approximate outcome CDF conditional on each regime, centered on v7, not on each competing estimator.
        loss={k:[] for k in ('mean_rounded','median_marginal','minimax_over_arms','mean_coherent')}
        keys={(r['month'],r['method']) for r in draws}; methods=sorted({m for _,m in keys})
        by={k:[r for r in draws if (r['month'],r['method'])==k] for k in keys}
        for month,method in sorted(keys):
            if method!='v7': continue
            for ix,r in enumerate(by[month,method]):
                n=np.asarray(r['n']); mean=np.array(r['mu'])+np.array([-.1,-.03,0,.03,.1])[:,None]*n
                sd=np.sqrt(np.maximum(r['variance'],1))[None,:]
                def risks(a):
                    gap=np.asarray(a)-mean; z=gap/sd
                    return (2*sd*np.exp(-z*z/2)/np.sqrt(2*np.pi)+gap*(2*ndtr(z)-1)).mean(axis=1)
                mean0=w@mean; a=np.rint(mean0); coherent=np.floor(mean0); idx=np.argsort(-(mean0-coherent)); coherent[idx[:int(round(mean0.sum())-coherent.sum())]]+=1
                lo=np.zeros(len(n)); hi=n.copy()
                while np.any(lo<hi):
                    mid=(lo+hi)//2; cdf=w@ndtr((mid+.5-mean)/sd); mask=cdf>=.5
                    hi=np.where(mask,mid,hi); lo=np.where(mask,lo,mid+1)
                rr=np.stack([risks(by[month,m][ix]['mu']) for m in methods]); best=np.min(rr,axis=0)
                for nm,rl in zip(loss,(risks(a),risks(lo),rr[np.argmin((rr-best).max(axis=1))],risks(coherent))): loss[nm].append(rl)
        for name,L in loss.items():
            x=np.mean(L,axis=0)
            report.append(dict(kind='normal_count_approx',case=case,method=name,expected_mae=w@x,worst_mae=max(x)))
    return pd.DataFrame(report),table,regret


def main():
    p=argparse.ArgumentParser(); p.add_argument('--run',type=Path,required=True);p.add_argument('--out',type=Path,required=True); a=p.parse_args()
    checkpoints=[json.loads(f.read_text()) for f in sorted(a.run.glob('*-2025-*.json'))]
    if len(checkpoints)!=5: raise ValueError('Expected five checkpoints')
    get=lambda k:pd.DataFrame([r for d in checkpoints for r in d[k]])
    d=get('rows')
    for branch in ('density-v1','deepen-v1'):
        extra=a.run.parent/branch/'fold_metrics.csv'
        if extra.exists(): d=pd.concat([d,pd.read_csv(extra)],ignore_index=True)
    prior=pd.read_csv('experiments/acceleration/fold_metrics.csv'); prior['references']='Ver protocolo y manifest de la rama'
    known={'previous_v7':'Entrenamiento agrupado con interceptos por mes', 'quant':'Tres referencias retenidas 1/3; pooling de meses dentro de cada réplica',
           'representation':'Reserva 25 %; momentos por clase equi-ponderados por mes', 'conditional':'CPS continuo o banco de métodos; véase método',
           'integration':'v7 o mezcla RFF con pooling por clase', 'nuisance':'Centroides por clase y mes, igual ponderación'}
    prior['references']=prior.branch.map(known).fillna(prior.references)
    prior['representation']=prior['branch']; d['branch']='multisource'; raw=pd.concat([prior,d],ignore_index=True,sort=False)
    raw['sources']=raw.apply(lambda r:';'.join('2025-%02d'%m for m in range(5,int(r.month[-2:])-int(r.protocol=='embargo'))),axis=1)
    sizes={'2025-06':68622,'2025-07':68525,'2025-08':68514}
    raw['n']=raw.month.map(sizes); raw['actual_count']=np.rint(raw.actual_rate*raw.n); raw['predicted_count']=raw.rate*raw.n
    raw['bias_count']=raw.predicted_count-raw.actual_count;raw['bias_pp']=100*(raw.rate-raw.actual_rate);raw['abs_pp']=raw.bias_pp.abs()
    raw['mae_lower_bound']=raw.bias_count.abs()/20;raw['excess']=raw.mae-raw.mae_lower_bound
    if raw.excess.min() < -1e-6: raise ValueError(f'Invalid portfolio size or benchmark: {raw.excess.min()}')
    s=get('stress'); decision,table,regret=scenario_summary(s,[r for f in checkpoints for r in f['decision']]); out=[]
    expansion=a.run.parent/'deepen-v1'/'stress.csv'
    if expansion.exists():
        extra=pd.read_csv(expansion)
        extra['regret']=extra.mae-extra.groupby(['month','scenario']).mae.transform('min')
        s=pd.concat([s,extra],ignore_index=True)
        et=extra[extra.scenario.str.startswith('level_')].groupby(['scenario','method']).mae.mean().unstack()
        # Recompute regret after combining both banks on the common labels (using v7 as label generator).
        if not np.allclose(et.deep_v7,table.v7,atol=1e-8): raise ValueError('Scenario controls differ')
        table=table.join(et); regret=table.sub(table.min(axis=1),axis=0)
        u=[]
        axes=['level_-0.10','level_-0.03','level_+0.00','level_+0.03','level_+0.10']
        for case,w in {'neutral':[.05,.05,.8,.05,.05],'upward':[0,0,.6,.2,.2],
                       'downward':[.2,.2,.6,0,0],'stress_balanced':[.15,.15,.4,.15,.15]}.items():
            for name in table:
                u.append(dict(kind='scenario_weights',case=case,method=name,expected_mae=w@table.loc[axes,name],
                    worst_mae=table[name].max(),expected_regret=w@regret.loc[axes,name],worst_regret=regret[name].max()))
        decision=pd.concat([decision[decision.kind!='scenario_weights'],pd.DataFrame(u)],ignore_index=True)
    # Coarse decision regions over probability simplex; split each sign equally
    # between moderate and strong shocks. Exact ties are retained.
    regions=[]
    for i in range(11):
        for j in range(11-i):
            down,up=i/10,j/10; normal=1-down-up
            w=np.array([down/2,down/2,normal,up/2,up/2])
            scores=pd.Series(w@table.loc[['level_-0.10','level_-0.03','level_+0.00','level_+0.03','level_+0.10']].to_numpy(),index=table.columns)
            best=scores.min()
            for arm in scores.index[np.isclose(scores,best,rtol=0,atol=1e-8)]:
                regions.append(dict(kind='decision_region',case=f'down={down:.1f};normal={normal:.1f};up={up:.1f}',method=arm,expected_mae=best))
    decision=pd.concat([decision,pd.DataFrame(regions)],ignore_index=True)
    for (branch,name),r in raw.groupby(['branch','method']):
        rr=r[r.protocol=='rolling'].set_index('month'); ee=r[r.protocol=='embargo']; j=rr.mae.get('2025-07',np.nan)
        normal=(rr.mae.get('2025-06',np.nan)+rr.mae.get('2025-08',np.nan))/2
        out.append(dict(branch=branch,method=name,family=r.family.iloc[0],jun=rr.mae.get('2025-06'),jul=j,aug=rr.mae.get('2025-08'),
                        rolling=rr.mae.mean(),embargo=ee.mae.mean(),normal=normal,shock=j,oracle=rr.oracle_mae.mean(),
                        abs_pp=rr.abs_pp.mean(),aug_bias=rr.bias_pp.get('2025-08'),J=rr.mae.mean()+.25*rr.mae.max(),
                        worst_scenario=table[name].max() if branch=='multisource' and name in table else None,
                        worst_regret=regret[name].max() if branch=='multisource' and name in regret else None,
                        sensitivity_pp=rr.bias_pp.max()-rr.bias_pp.min(),folds=r.mae.count()))
    master=pd.DataFrame(out)
    # Exact empirical deduplication after matched folds. Keep recipe aliases explicit.
    def signature(r):
        x=raw[(raw.branch==r.branch)&(raw.method==r.method)].sort_values(['protocol','month'])
        return tuple(np.round(x[['rate','mae','oracle_mae']].to_numpy().ravel(),9))
    order=master.sort_values('branch',key=lambda x:x.ne('multisource')); seen={}; keep=[]
    for _,r in order.dropna(subset=['normal','shock','embargo','oracle']).iterrows():
        if r.folds!=5: continue
        sig=signature(r); name=f'{r.branch}/{r.method}'
        if sig in seen: seen[sig].append(name)
        else: seen[sig]=[name]; keep.append((r,sig))
    ens=pd.DataFrame([r.to_dict()|{'equivalent':';'.join(seen[sig][1:]),'complexity':(
        'v7' if r.method=='v7' else 'momentos' if r.branch=='multisource' else 'ver rama')} for r,sig in keep]); objs=['normal','shock','embargo','oracle']
    v=ens[objs].to_numpy(); front=np.array([not (((v<=z+1e-8).all(axis=1)) & ((v<z-1e-8).any(axis=1))).any() for z in v])
    control=raw[(raw.branch=='multisource') & raw.method.eq('v7')].set_index(['protocol','month'])
    locked=raw[(raw.branch=='previous_autonomous') & raw.method.eq('v7')].set_index(['protocol','month'])
    np.testing.assert_allclose(control.sort_index().mae,locked.sort_index().mae,rtol=0,atol=1e-8)
    a.out.mkdir(exist_ok=True,parents=True)
    for name,f in dict(signed_errors=raw,fold_metrics=raw[raw.branch=='multisource'],experiment_master=master,
                       reference_influence=get('influence'),profile=get('profiles'),segments=get('segments'),stress=s,
                       pareto_candidates=ens[front].sort_values('normal'),scenario_decisions=decision).items():
        f.to_csv(a.out/(name+'.csv'),index=False,mode='x')
    print('fold seconds',sum(r['seconds'] for r in checkpoints))


if __name__=='__main__': main()
