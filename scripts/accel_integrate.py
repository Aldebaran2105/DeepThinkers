"""Paired 2×2 ablation of EBM and the already-tested 10% RFF macro blend."""
import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from joblib import parallel_config
from scipy.special import expit
from sklearn.kernel_approximation import RBFSampler
from threadpoolctl import threadpool_limits

from competitive import load
from run_v7 import stress_cases
from run_v8 import evaluate
from tadq.data import DATE, Y, sha
from tadq.evaluation import metrics, partitions, reconcile, splits
from tadq.research.autonomous import project_mixture
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate, fit_design, matrix, quality


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--out', type=Path, required=True); args = parser.parse_args()
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    from interpret.glassbox import ExplainableBoostingClassifier
    from importlib.metadata import version

    cfg = [Path(p) for p in ('configs/v7.json','configs/frozen.json','configs/autonomous/screen.json','configs/acceleration/micro.json')]
    v7, frozen, rff, micro = [json.loads(p.read_text()) for p in cfg]
    source = Path('datos'); frame, fields = load(source); args.out.mkdir(parents=True)
    inputs = cfg + [Path(__file__),source/'entrenamiento.csv',source/'diccionario.xlsx',Path('scripts/run_v7.py'),Path('scripts/run_v8.py'),
                    Path('src/tadq/research/v7.py'),Path('src/tadq/research/regime.py'),Path('src/tadq/research/autonomous.py')]
    (args.out/'manifest.json').write_text(json.dumps(dict(weight=.1,interpret=version('interpret-core'), hashes={p.as_posix():sha(p) for p in inputs}),indent=2))
    rows, stress, times = [], [], []
    scenarios = {'mask6_exact','block_ent','scale_income','mcar10','shock_intercept','low_demand','top_shock','covariate_mix'}
    seed, seeds = frozen['seed'], frozen['partition_seeds']
    micro_ref = pd.read_csv('experiments/acceleration/micro/fold_metrics.csv').set_index(['protocol','month','method'])
    macro_ref = pd.read_csv('experiments/acceleration/conditional/fold_metrics.csv').set_index(['protocol','month','method'])
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],protocol):
            start=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; y,yt=tr[Y].to_numpy(),va[Y].to_numpy(); g,_=pd.factorize(tr[DATE],sort=True)
            d=fit_design(tr,fields,v7); x=np.column_stack(matrix(d,tr)); beta,alpha=fit_shared(x,y,g,c=v7['C'])
            rates=np.bincount(g,weights=y)/np.bincount(g); views=[]
            for cols in rff['views'].values():
                ix=[d['nums'].index(c) for c in cols]; ix += [k+len(d['nums']) for k in ix]
                k=RBFSampler(gamma=.5/len(cols), n_components=rff['rff_components'], random_state=seed)
                f=k.fit_transform(x[:,ix]); views.append((ix,k,f[y==0].mean(axis=0),f[y==1].mean(axis=0)))
            neg,pos=[np.concatenate([v[idx] for v in views]) for idx in (2,3)]
            model=ExplainableBoostingClassifier(**micro['ebm'],random_state=seed,n_jobs=micro['threads'])
            mark=perf_counter()
            with parallel_config(backend='threading'), threadpool_limits(limits=micro['threads']): model.fit(x,y)
            ebm_seconds=perf_counter()-mark

            def predict(f):
                a=np.column_stack(matrix(d,f)); w=quality(d,f,v7)['weight']; z=a@beta
                rate=controlled_rate(rates,np.array([expit(z+t).mean() for t in alpha]),w,.005,.12)
                adapt=rate
                if w>0:
                    h=np.concatenate([k.transform(a[:,ix]).mean(axis=0) for ix,k,_,_ in views]); r=project_mixture(neg,pos,h)['rate']
                    if r is not None: adapt=rate+w*.1*(r-rate)
                raw=expit(z+np.median(alpha)); e=expit(model.decision_function(a)) if w>0 else raw
                return w,{n:reconcile(p,r,w) for n,p,r in [('factor_v7',raw,rate),('factor_ebm',e,rate),
                    ('factor_rff10',raw,adapt),('factor_ebm_rff10',e,adapt)]}

            key=dict(protocol=protocol,month=month); w,clean=predict(va); parts=list(partitions(len(va),20,seeds)); fold=[]; effects=[]
            for name,p in clean.items(): fold.append(key|dict(method=name,family='Integración 2×2',quality_weight=w,**evaluate(yt,p,parts)))
            expected=[micro_ref.loc[(protocol,month,n),'mae'] for n in ('v7_full','E01_ebm')]
            expected += [macro_ref.loc[(protocol,month,'blend_rff_0.1'),'mae']]
            np.testing.assert_allclose([r['mae'] for r in fold[:3]],expected,rtol=0,atol=1e-8)
            if protocol=='rolling':
                for scenario,f,label,_,_ in stress_cases(va,yt,clean['factor_v7'],fields,seed):
                    if scenario not in scenarios: continue
                    weight,ps=predict(f); parts=list(partitions(len(f),20,seeds)); errors={}
                    for name,p in ps.items():
                        m=metrics(label,p,parts,20,probability=False); m.pop('partitions'); errors[name]=m['mae']
                        effects.append(key|dict(method=name,scenario=scenario,quality_weight=weight,**m))
                    for s in effects[-4:]: s['delta_vs_v7']=s['mae']-errors['factor_v7']
                    if weight==0:
                        for p in ps.values(): np.testing.assert_array_equal(p,ps['factor_v7'])
            rows.extend(fold); stress.extend(effects); runtime=key|dict(method='fold_total',seconds=perf_counter()-start,ebm_seconds=ebm_seconds)
            times.append(runtime)
            (args.out/f'{protocol}-{month}.json').write_text(json.dumps(dict(metrics=fold,stress=effects,runtime=runtime),allow_nan=False))
            print(protocol,month,round(runtime['seconds'],2),flush=True)
    for name,table in [('fold_metrics',rows),('stress',stress),('runtime',times)]: pd.DataFrame(table).to_csv(args.out/f'{name}.csv',index=False)


if __name__=='__main__': main()
