"""Paired decision research: identical policies, costs and shocks for all forecasts."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from grand_final_decisions import losses

CFG=Path('configs/grand_final/advantage_v2.json')


def worst_tv(loss, weights, radius):
    """Exact max over TV(p,weights)<=radius. Transfer mass from cheapest to costliest."""
    sorted_ix=np.argsort(loss,axis=1)
    v=np.take_along_axis(loss,sorted_ix,axis=1)
    p=weights[sorted_ix]
    budget=np.minimum(radius,1-p[:,-1]); cost=loss@weights
    for j in range(loss.shape[1]-1):
        moved=np.minimum(budget,p[:,j]); cost+=moved*(v[:,-1]-v[:,j]); budget-=moved
    return cost


def plans(d, w, limit, u, o, radii):
    c=np.arange(limit+1)
    l=losses(c[:,None],d,u,o)
    minimizers=dict(point=int(losses(c,d[len(d)//2],1,1).argmin()),
                    newsvendor=int((l@w).argmin()),minimax=int(l.max(axis=1).argmin()),
                    minimax_regret=int((l-l.min(axis=0)).max(axis=1).argmin()))
    worst={}
    for rad in radii:
        risk=worst_tv(l,w,rad); ix=int(risk.argmin())
        minimizers[f'dro_{rad:g}']=ix; worst[rad]=risk[ix]
    evpi=float((l@w).min()-l.min(axis=0)@w)
    return minimizers,worst,evpi


def activate(base,reserve,signal,u,o,price):
    need=np.clip(signal-base,0,reserve)
    low,high=np.floor(need),np.ceil(need)
    score=lambda v: losses(base+v,signal,u,o)+price*v
    return np.where(u<=price,0,np.where(score(high)<score(low),high,low)).astype(int)


def flexible(d,w,limit,u,o,cfg):
    # Exact over fixed base C and max-reserve fraction including no reserve.
    c=np.arange(limit+1); price=cfg['flex_activation']; fee=cfg['flex_reservation']
    r=np.minimum(limit-c,int(limit*cfg['flex_fraction']))
    a=activate(c[:,None],r[:,None],d,u,o,price)
    cost=(losses(c[:,None]+a,d,u,o)+price*a)@w+fee*r
    fixed=losses(c[:,None],d,u,o)@w
    k=int(cost.argmin()); j=int(fixed.argmin())
    return (k,int(r[k]),float(cost[k])) if cost[k]<fixed[j] else (j,0,float(fixed[j]))


def gate(quality,disagree,loo,cfg):
    if quality==0: return 'outside'
    if quality<1 or disagree>=cfg['review_disagreement_pp'] or loo>=cfg['review_loo_pp']: return 'review'
    return 'usable_under_assumptions'


def run(in_dir,out):
    cfg=json.loads(CFG.read_text()); w=np.array(cfg['weights']); radii=cfg['ambiguity']
    hist=pd.read_csv('experiments/grand_final/historical_prevalence.csv').set_index('month')
    folds=pd.read_csv(in_dir/'experiment_master.csv')
    reliability=pd.read_csv(in_dir/'reliability_inputs.csv')
    n=0; rows=[]; robust=[]; voi=[]; rel=[]
    cols={'v7':'v7','ebm_cap':'ebm_cap','joint':'revolution_joint'}
    for (proto,month), group in folds.groupby(['protocol','month']):
        horizon=pd.Period(month)-int(proto=='embargo'); history=hist[pd.PeriodIndex(hist.index,freq='M')<horizon]
        prior=history.rate.median(); N=int(hist.at[month,'n']); truth=float(hist.at[month,'rate'])
        key=dict(protocol=proto,month=month)
        rates={'historical_median':prior}|{cols[m]:r for m,r in group[['method','rate']].itertuples(index=False) if m in cols}
        for q in cfg['capture']:
            nominal=q*N*prior
            for u,o in cfg['cost_pairs']:
                for mult in cfg['budget_multipliers']:
                    limit=int(nominal*mult); X=dict(capture=q,under=u,over=o,budget_multiplier=mult,budget=limit)
                    evaluate_d=q*N*np.clip(truth+np.array(cfg['directions_pp'])/100,0,1)
                    oracles=np.minimum(losses(np.floor(evaluate_d).clip(0,limit),evaluate_d,u,o),losses(np.ceil(evaluate_d).clip(0,limit),evaluate_d,u,o))
                    for name,rate in rates.items():
                        d=q*N*np.clip(rate+np.array([-3,0,3])/100,0,1)
                        p,risks,v=plans(d,w,limit,u,o,radii); base,reserve,fv=flexible(d,w,limit,u,o,cfg)
                        info=key|X|dict(forecast=name,forecast_rate=rate)
                        for rad,risk in risks.items():
                            robust.append(info|dict(radius=rad,capacity=p[f'dro_{rad:g}'],worst_expected_cost=risk))
                        fixed_train=float(losses(p['newsvendor'],d,u,o)@w)
                        voi.append(info|dict(evpi_assumed=v,expected_fixed=fixed_train,expected_flexible_perfect_signal=fv,
                                             expected_flex_advantage=fixed_train-fv,base=base,reserve=reserve))
                        for s,actual,oracle in zip(cfg['directions_pp'],evaluate_d,oracles):
                            # Proxy only observes the sign/band of the stylized perturbation; never the realized level.
                            signal=d[0 if s<0 else 2 if s>0 else 1]
                            extra=int(activate(base,reserve,signal,u,o,cfg['flex_activation']))
                            opts={k:(c,0,0) for k,c in p.items()}|{'flex_proxy':(base+extra,reserve,extra)}
                            for policy,(c,res,a) in opts.items():
                                cost=float(losses(c,actual,u,o))+res*cfg['flex_reservation']+a*cfg['flex_activation']
                                rows.append(info|dict(shock_pp=s,policy=policy,capacity=c,flex_reserved=res,flex_activated=a,
                                                      cost=cost,regret=cost-oracle,idle=max(0,c-actual),unserved=max(0,actual-c)))
                    if q!=.10 or (u,o)!=(4,1): continue
                    rsub=reliability[(reliability.month==month)&(reliability.protocol==proto)]
                    for rr in rsub.itertuples():
                        use=gate(rr.quality,100*abs(rr.ebm_rate-rr.v7_rate),100*rr.loo,cfg)
                        rate=prior if use=='outside' else rr.ebm_rate
                        d=q*rr.n*np.clip(rate+np.array([-3,0,3])/100,0,1)
                        # The composition stress is diagnostic only: full-population target is not its truth.
                        if rr.case=='high_score_composition': continue
                        p,_,_=plans(d,w,limit,u,o,[]); base,res,fv=flexible(d,w,limit,u,o,cfg)
                        unconditional=plans(q*rr.n*np.clip(rr.ebm_rate+np.array([-3,0,3])/100,0,1),w,limit,u,o,[])[0]['newsvendor']
                        for s,actual in zip(cfg['directions_pp'],evaluate_d):
                            extra=int(activate(base,res,d[0 if s<0 else 2 if s>0 else 1],u,o,cfg['flex_activation']))
                            default=float(losses(unconditional,actual,u,o))
                            guarded=default if use=='usable_under_assumptions' else float(losses(base+extra,actual,u,o))+res*cfg['flex_reservation']+extra*cfg['flex_activation']
                            rel.append(key|X|dict(case=rr.case,category=use,shock_pp=s,unguarded_cost=default,guarded_cost=guarded))
    for name,data in [('fair_policy_comparison',rows),('robust_optimization_results',robust),('voi',voi),('reliability_comparison',rel)]:
        pd.DataFrame(data).to_csv(out/(name+'.csv'),index=False,mode='x')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--in-dir',type=Path,required=True); p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(); a.out.mkdir(parents=True,exist_ok=True); run(a.in_dir,a.out)
