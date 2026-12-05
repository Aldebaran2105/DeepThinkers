"""Local, history-only experiments. No official input or export routes."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from attack_research import panel
from max_segment import CONFIGS, DATA, DATE, Y, evaluate, fit, infer, load, matrix, stress_cases
from tadq.data import sha
from tadq.evaluation import aggregate, partitions, reconcile, splits

LIMA = timezone(timedelta(hours=-5))


def before_stop():
    if Path('reports/autonomous_final_loop/STOP_REQUESTED').exists():
        raise SystemExit('Interrupción local solicitada')
    if datetime.now(LIMA) >= datetime(2026, 12, 4, 17, tzinfo=LIMA):
        raise SystemExit('Parada de entrenamiento: 17:00 Lima')


def audit(out):
    root = Path('experiments/high_risk_challenger')
    folds = pd.read_csv(root/'fold_metrics.csv')
    drift = pd.read_csv(root/'prototype_drift.csv')
    keys = ['protocol', 'month', 'seed', 'encoder']
    for name, col in [('fixed','anchor'), ('cap','final'), ('prototype','direct')]:
        scores = folds.loc[folds.method.str.endswith('_'+name)].copy()
        scores['encoder'] = scores.method.str.split('_').str[0]
        drift = drift.merge(scores[keys+['rate','actual_rate','mae','oracle_mae']].rename(columns={
            'rate':col,'actual_rate':col+'_truth','mae':col+'_mae','oracle_mae':col+'_oracle'}), on=keys, validate='one_to_one')
    # Invert final correction when clipped; if zero only the archived output is known.
    drift['preclip_pp'] = 25*(drift.raw_prototype_rate-drift.anchor)
    drift['postclip_pp'] = drift.preclip_pp.clip(-.30,.30)
    drift['realized_pp'] = 100*(drift.final-drift.anchor)
    drift['quality_inferred'] = np.where(drift.postclip_pp.abs()>1e-8,drift.realized_pp/drift.postclip_pp,np.nan)
    drift['binding'] = drift.preclip_pp.abs()>=.30
    drift['separation_pass'] = drift.separation>=.05
    drift['raw_signed_pp'] = 100*(drift.raw_prototype_rate-drift.final_truth)
    drift['final_signed_pp'] = 100*(drift.final-drift.final_truth)
    assert drift.separation_pass.all() and np.allclose(drift.quality_inferred,1,atol=1e-8)
    drift.to_csv(out/'cap_audit.csv',index=False)


def orthogonal(direction, nuisance, min_ratio):
    _, s, vt = np.linalg.svd(nuisance, full_matrices=False)
    rows = vt[s > max(s[0]*1e-10,1e-12)]
    dp = direction - (direction @ rows.T) @ rows
    ratio = np.linalg.norm(dp)/max(np.linalg.norm(direction),1e-15)
    return (dp if ratio>=min_ratio else direction), ratio


def synthetic():
    d = np.array([1.,.5,0]); t = .3*d+np.array([0,.4,0])
    nuisance = np.array([[0,1,0],[0,0,1.]])
    dp, ratio = orthogonal(d,nuisance,.5)
    _, lost = orthogonal(d,[d],.5)
    raw = t@d/(d@d); corrected = t@dp/(dp@dp); parallel = (t+.2*d)@dp/(dp@dp)
    assert np.isclose(corrected,.3) and np.isclose(parallel,.5) and lost<1e-10
    return dict(truth=.3,raw=raw,corrected=corrected,parallel_shift_estimate=parallel,norm_ratio=ratio,collinear_ratio=lost)


def research(out):
    before_stop()
    (out/'synthetic.json').write_text(json.dumps(synthetic(),indent=2))
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    screen,v7,fr,views,ebm=[json.loads(p.read_text()) for p in CONFIGS]
    stress=json.loads(Path('configs/final_predictive_attack/research.json').read_text())
    df,fields=load(DATA)
    assert set(df[DATE].dt.strftime('%Y-%m'))=={'2025-05','2025-06','2025-07','2025-08'}
    reference = pd.read_csv('experiments/final_predictive_attack/panel/folds.csv').query("scenario=='observed' and method=='ebm_cap'").set_index(['protocol','month'])
    rows=[]; diagnostics=[]; portfolio=[]
    for proto in ('rolling','embargo'):
        for month,i,j in splits(df[DATE],proto):
            before_stop()
            key=dict(protocol=proto,month=month); tr,va=df.loc[i],df.loc[j]
            b=fit(tr,fields,v7,views['views'],ebm,fr['seed'])
            rf=lambda X: np.column_stack([m.transform(X[:,p]) for _,p,m in b['mappers']])
            z=rf(np.column_stack(matrix(b['d'],tr))); tm=tr[DATE].dt.strftime('%Y-%m').to_numpy(); y=tr[Y].to_numpy(); card=tr.MTOUSO_TARJETA_RCC.gt(0).to_numpy()
            directions={.5:[],.75:[]}
            for src, (a,c) in zip(b['months'],b['mu']):
                cells=[[z[(tm==src)&(y==j)&(card==k)] for k in (False,True)] for j in (0,1)]
                n=min(len(v) for pair in cells for v in pair)
                for threshold,bank in directions.items():
                    dp,ratio=orthogonal(c-a,[v[1].mean(0)-v[0].mean(0) for v in cells],threshold) if n>=500 else (c-a,0.)
                    bank.append(dp)
                    diagnostics.append(key|dict(source=src,threshold=threshold,min_cell=n,ratio=ratio,active=n>=500 and ratio>=threshold))
            def predict(X):
                probs, info=infer(b,X,screen)
                p=probs['ebm_cap']; a=info['anchor']; w=info['quality']; delta=p.mean()-a
                out=dict(ebm_cap=p,ebm_anchor=probs['ebm'], placebo_up=reconcile(p,a+.003*w,1), reflected=reconcile(p,a-delta,1))
                if w:
                    t=rf(np.column_stack(matrix(b['d'],X))).mean(0)
                    for threshold,bank in directions.items():
                        r=np.median([np.clip((t-a0)@d/(d@d),0,1) for d,(a0,_) in zip(bank,b['mu'])])
                        out[f'orthogonal_{threshold:g}']=reconcile(p,a+w*np.clip(.25*(r-a),-.003,.003),1)
                else:
                    out.update({f'orthogonal_{t:g}':p for t in directions})
                return out
            X=va.drop(columns=Y); truth=va[Y].to_numpy(); bank=predict(X)
            assert np.isclose(bank['ebm_cap'].mean(),reference.loc[(proto,month),'rate'],atol=1e-9,rtol=0)
            # Refit only the frozen comparators for genuine paired complementarity, not model selection.
            from tadq.delivery import fit_v6, scores
            from tadq.research.v7 import fit_models, infer as infer7
            v6=fit_v6(tr,fields,json.loads(Path('configs/t002.json').read_text())); v7fit=fit_models(tr,fields,v7)
            def add_controls(x,p):
                return p|{'v6':scores(v6,x,'v6'),'v7':infer7(v7fit,x,'v7_full')[0]}
            bank=add_controls(X,bank); cases=[('observed',truth,bank)]
            for n,fx,q,_,_ in stress_cases(va,truth,bank['v7'],fields,fr['seed']):
                if n in ('low_demand','shock_intercept'): cases.append((n,q,bank))
                if n=='mask6_exact':
                    f=fx.drop(columns=Y); cases.append((n,q,add_controls(f,predict(f))))
            for name,top in [('score',bank['v7']>=np.quantile(bank['v7'],.7)),('card',X.MTOUSO_TARJETA_RCC.gt(0).to_numpy())]:
                for weight in (.5,2.):
                    p=np.where(top,weight,1); ix=np.random.default_rng(fr['seed']).choice(len(X),len(X),replace=True,p=p/p.sum())
                    f=X.iloc[ix]; cases.append((f'{name}_{weight:g}',truth[ix],add_controls(f,predict(f))))
            for scenario, truth, probs in cases:
                parts=list(partitions(len(truth),20,fr['partition_seeds']))
                vs,_=panel(truth,probs,range(stress['seed_start'],stress['seed_start']+stress['partitions']))
                base=vs['ebm_cap']; trio=np.minimum.reduce([base,vs['v6'],vs['v7']])
                for k,p in probs.items():
                    data=evaluate(truth,p,parts) if scenario=='observed' else dict(mae=np.mean([abs(aggregate(p-truth,l,20)).mean() for _,l,_ in parts]))
                    rows.append(key|dict(scenario=scenario,method=k,rate=p.mean(),actual=truth.mean(),signed_pp=100*(p-truth).mean(),
                                         mae14=vs[k].mean(),delta14=(vs[k]-base).mean(),beat14=(vs[k]<base).mean(), **{m:v for m,v in data.items() if m!='rate'}))
                    if k.startswith('orthogonal'):
                        replace=np.minimum.reduce([base,vs['v6'],vs[k]])
                        portfolio.append(key|dict(scenario=scenario,method=k,replace_v7_delta=(replace-trio).mean(),win=(replace<trio).mean(),loss=(replace>trio).mean()))
            print(proto,month,flush=True)
            for name, a in [('folds',rows),('projection',diagnostics),('portfolio',portfolio)]:
                pd.DataFrame(a).to_csv(out/(name+'.csv'),index=False)
    paths=[Path(__file__),*CONFIGS,Path('configs/final_predictive_attack/research.json'),Path('reports/autonomous_final_loop/hypothesis_registry.md'),*out.glob('*.csv')]
    (out/'manifest.json').write_text(json.dumps({p.as_posix():sha(p) for p in paths},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['cap','research']); parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(); args.out.mkdir(parents=True)
    {'cap':audit,'research':research}[args.stage](args.out)
