"""Approved offline jobs; no September loader, submission or arbitrary parameters."""
import argparse
import json
from pathlib import Path
import sys

JOBS = {
    'view_jackknife': 'A06: gate RFF by sign stability after deleting each moment view; original cap unchanged.',
    'covering_bound': 'A07: quantify how K hypothetical fixed decisions change the indistinguishable-world lower bound; no candidate rates.',
}


def covering(out):
    import pandas as pd
    data = pd.read_csv('experiments/autonomous_final_loop/indistinguishable_worlds.csv')
    assert len(data) == 5
    # In a continuum, K intervals of radius rho cover at most 2*K*rho.
    # This is an oracle lower bound, not an official scoring rule or an optimizer.
    for k in (1, 2, 3):
        data[f'oracle_lower_k{k}'] = data.min_worst_mae/k
    data.to_csv(out/'bounds.csv', index=False)
    return {f'oracle_lower_k{k}_range': [float(data[f'oracle_lower_k{k}'].min()),float(data[f'oracle_lower_k{k}'].max())] for k in (1,2,3)} | {'scope':'conditional scenario continuum; no coverage probability or prediction'}


def stable(full, dropped, anchor):
    import numpy as np
    direction = np.sign(full-anchor)
    signs = np.sign(np.asarray(dropped)-anchor)
    return direction != 0 and bool(np.all(signs == direction))


def jackknife(out):
    import numpy as np
    import pandas as pd
    from autonomous_loop import before_stop
    from max_segment import CONFIGS, DATA, DATE, Y, evaluate, fit, infer, load, matrix, private_scores, stress_cases
    from tadq.evaluation import partitions, splits

    assert stable(.3,[.28,.31],.2) and not stable(.3,[.18,.31],.2)
    assert not stable(.2,[.18,.31],.2)
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    screen,v7,fr,views,ebm=[json.loads(p.read_text()) for p in CONFIGS]
    data,fields=load(DATA)
    assert set(data[DATE].dt.strftime('%Y-%m'))=={'2025-05','2025-06','2025-07','2025-08'}
    cfg=json.loads(Path('configs/final_predictive_attack/research.json').read_text())
    rows=[]
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(data[DATE],protocol):
            before_stop()
            tr,va=data.loc[i],data.loc[j]; truth=va[Y].to_numpy()
            bundle=fit(tr,fields,v7,views['views'],ebm,fr['seed'])
            def predict(frame):
                p,q=infer(bundle,frame,screen); accept=False
                if q['quality']:
                    x=np.column_stack(matrix(bundle['d'],frame))
                    t=np.concatenate([m.transform(x[:,ix]).mean(0) for _,ix,m in bundle['mappers']])
                    mu=bundle['mu']; d=mu[:,1]-mu[:,0]
                    contributions=((t-mu[:,0])*d).reshape(len(mu),-1,32).sum(2)
                    squares=(d*d).reshape(len(mu),-1,32).sum(2)
                    den=squares.sum(1,keepdims=True)-squares
                    if (den>1e-14).all():
                        estimates=np.clip((contributions.sum(1,keepdims=True)-contributions)/den,0,1)
                        accept=stable(np.median(q['rates']),np.median(estimates,axis=0),q['anchor'])
                return {'ebm_cap':p['ebm_cap'],'jackknife_gate':p['ebm_cap'] if accept else p['ebm']},accept
            frame=va.drop(columns=Y); bank,accept=predict(frame)
            cases=[('observed',truth,bank,accept)]
            for name,f,y,_,_ in stress_cases(va,truth,bank['ebm_cap'],fields,fr['seed']):
                if name in ('low_demand','shock_intercept'): cases.append((name,y,bank,accept))
                if name in ('covariate_mix','mask6_exact'):
                    probs,gate=predict(f.drop(columns=Y)); cases.append((name,y,probs,gate))
            for case,y,bank,gate in cases:
                parts=list(partitions(len(y),20,fr['partition_seeds']))
                paired={s['method']:s for s in private_scores(y,bank,range(cfg['seed_start'],cfg['seed_start']+cfg['partitions']))}
                for name,p in bank.items():
                    metrics=evaluate(y,p,parts)
                    rows.append(dict(protocol=protocol,month=month,scenario=case,method=name,gate=gate,mae=metrics['mae'],
                                     oracle=metrics['oracle_mae'],signed_pp=100*(p.mean()-y.mean()),
                                     mae14=paired[name]['mae14'],delta14=paired[name]['delta14']))
            pd.DataFrame(rows).to_csv(out/'folds.csv',index=False)
    d=pd.DataFrame(rows); obs=d[d.scenario.eq('observed')]; assert len(obs)==10
    results={}
    for name,g in obs.groupby('method'):
        r=g[g.protocol.eq('rolling')]
        results[name]=dict(rolling=r.mae.mean(),normal=r[~r.month.eq('2025-07')].mae.mean(),shock=r[r.month.eq('2025-07')].mae.mean(),embargo=g[g.protocol.eq('embargo')].mae.mean())
    return {'metrics':results,'gates_accepted_observed':int(obs[obs.method.eq('jackknife_gate')].gate.sum()),
            'stress_delta14':d[d.method.eq('jackknife_gate')].groupby('scenario').delta14.mean().to_dict(),
            'scope':'historical screening, not sufficient for promotion or export'}


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('job',choices=JOBS); p.add_argument('out',type=Path); args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    result={'view_jackknife':jackknife,'covering_bound':covering}[args.job](args.out)
    (args.out/'result.json').write_text(json.dumps(result,allow_nan=False),encoding='utf-8')
