"""Historical LightGBM profile-logistic and within-month pairwise objectives."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time

from ensfinal_independent import ARCHIVE, CONFIGS, DATA, DATE, FOLDS, Y, load, reconcile, score, sha, splits, threadpool_limits
import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit
from tadq.data import CATS, RESERVED

STOP = datetime(2026, 12, 4, 17, 35, tzinfo=timezone(timedelta(hours=-5)))
ROUNDS = 220
PARAMS = dict(learning_rate=.06, num_leaves=23, min_data_in_leaf=150, lambda_l2=2.,
              max_bin=63, num_threads=3, verbosity=-1, deterministic=True, force_col_wise=True,
              feature_fraction=.9, seed=1729)
PAIRS_PER_MONTH = 18000


def intercept(z, rate):
    return brentq(lambda b: expit(z+b).mean()-rate, -z.max()-45., -z.min()+45., xtol=1e-10)


def profile(z, y, cells):
    p = np.empty_like(z)
    for i, rate in cells:
        zi = z[i]
        p[i] = expit(zi+intercept(zi, rate))
    return p, p-y


def make_pairs(y, cells):
    rng = np.random.default_rng(1729)
    a, b = zip(*[(rng.choice(i[y[i]==1], PAIRS_PER_MONTH), rng.choice(i[y[i]==0], PAIRS_PER_MONTH)) for i, _ in cells])
    return np.concatenate(a), np.concatenate(b)


def pair_loss(z, a, b):
    error = expit(z[b]-z[a]); h = error*(1-error)
    def scatter(x, v):
        return np.bincount(x, weights=v, minlength=len(z))
    return scatter(b,error)-scatter(a,error), 2*(scatter(a,h)+scatter(b,h))+1e-8


def checks():
    y=np.array([0.,1,0,1,1,0,0,0]); z=np.linspace(-2.,1.,len(y)); cells=[(a,y[a].mean()) for a in (np.arange(4),np.arange(4,8))]
    p,g=profile(z,y,cells)
    np.testing.assert_allclose([g[i].sum() for i,_ in cells],0,atol=1e-9)
    shift=np.repeat([1.3,-3.1],4)
    np.testing.assert_allclose(profile(z+shift,y,cells)[0],p,atol=1e-9)
    a,b=make_pairs(y,cells)
    assert np.all(y[a]==1) and np.all(y[b]==0) and np.all(a//4==b//4)
    np.testing.assert_allclose(pair_loss(z,a,b)[0],pair_loss(z+shift,a,b)[0],atol=1e-8)
    step=np.eye(len(z))[2]*1e-5
    loss=lambda v: np.sum(-y*np.log(v)-(1-y)*np.log1p(-v))
    np.testing.assert_allclose((loss(profile(z+step,y,cells)[0])-loss(profile(z-step,y,cells)[0]))/2e-5,g[2],atol=1e-6)


def run(out):
    checks(); out.mkdir(parents=True)
    frame, fields = load(DATA)
    assert not set(fields)&RESERVED
    dates=frame[DATE]; periods=dates.dt.strftime('%Y-%m')
    assert set(periods)=={'2025-05','2025-06','2025-07','2025-08'}
    grid=[(p,m,tr,te) for p in ('rolling','embargo') for m,tr,te in splits(dates,p)]
    assert tuple((p,m) for p,m,_,_ in grid)==FOLDS
    archive=pd.read_csv(ARCHIVE).query('method=="ebm_cap" and panel=="historical14"')
    rates=pd.read_csv('experiments/final_competitive_research/portfolio/fold_metrics.csv').query('method=="ebm_cap"').set_index(['protocol','month']).rate
    seeds=range(81927,82055); assert len(archive)==5*128*2
    rows=[]; proper=[]; diag=[]
    for history in dict.fromkeys(tuple(sorted(set(periods[tr]))) for _,_,tr,_ in grid):
        jobs=[(a,m,tr,te) for a,m,tr,te in grid if tuple(sorted(set(periods[tr])))==history]; tr=jobs[0][2]
        train=frame.loc[tr,list(fields)].copy(); levels={c:pd.Index(train[c].dropna().unique()).sort_values() for c in CATS}
        def transform(df):
            for c, categories in levels.items(): df[c]=pd.Categorical(df[c],categories=categories)
            return df
        y=frame.loc[tr,Y].to_numpy(float); g=periods[tr].to_numpy(); cells=[(j,y[j].mean()) for m in history if len(j:=np.flatnonzero(g==m))]
        a,b=make_pairs(y,cells)
        def fixed(z,_):
            p,grad=profile(z,y,cells)
            # Exact profile gradient; diagonal curvature surrogate, not the full Schur complement.
            return grad,np.maximum(p*(1-p),1e-8)
        def ranking(z,_): return pair_loss(z,a,b)
        pred={}
        dataset=lgb.Dataset(transform(train),label=y,categorical_feature=list(CATS),params=PARAMS)
        for name,objective in [('lgb_binary','binary'),('lgb_fixed_effects',fixed),('lgb_within_rank',ranking)]:
            if datetime.now(STOP.tzinfo)>=STOP: raise RuntimeError('Fin del plazo de experimentos')
            start=time.monotonic()
            model=lgb.train(PARAMS|{'objective':objective},dataset,num_boost_round=ROUNDS)
            if name=='lgb_fixed_effects':
                z=model.predict(train,raw_score=True); pp,grad=profile(z,y,cells)
                diag.extend(dict(source_window='+'.join(history),month=m,observed=r,profile=float(pp[i].mean()),alpha=intercept(z[i],r)) for m,(i,r) in zip(history,cells))
                assert max(abs(grad[i].mean()) for i,_ in cells)<1e-9
            for proto,m,_,te in jobs:
                z=model.predict(transform(frame.loc[te,list(fields)].copy()),raw_score=True)
                pred.setdefault((proto,m),{})[name]=reconcile(expit(z),float(rates.loc[proto,m]),1)
            print(history,name,round(time.monotonic()-start,1),flush=True)
        for proto,m,_,te in jobs:
            truth=frame.loc[te,Y].to_numpy(); bank=pred[proto,m]
            rr,pp=score(truth,bank,20,seeds)
            rows.extend(dict(protocol=proto,month=m,**r) for r in rr)
            proper.extend(dict(protocol=proto,month=m,signed_pp=100*(r['rate']-truth.mean()),**r) for r in pp)
    panel=pd.DataFrame(rows); keys=['protocol','month','seed','mode']
    base=archive.set_index(keys)[['mae14','mae20','predicted_total','actual_total']]
    paired=panel.join(base.add_prefix('base_'),on=keys,validate='many_to_one')
    assert len(paired)==5*128*2*3 and paired.base_mae14.notna().all()
    for k in ('predicted_total','actual_total'): np.testing.assert_array_equal(paired[k],paired['base_'+k])
    paired['delta14']=paired.mae14-paired.base_mae14
    paired.to_csv(out/'paired.csv',index=False)
    pd.DataFrame(proper).to_csv(out/'proper.csv',index=False)
    pd.DataFrame(diag).to_csv(out/'intercepts.csv',index=False)
    fold=paired.groupby(['protocol','month','mode','method'])[['mae14','mae20','base_mae14','delta14']].mean().reset_index()
    fold.to_csv(out/'folds.csv',index=False)
    rolled=pd.concat([fold.assign(block=fold.protocol),fold.query("protocol=='rolling' and month!='2025-07'").assign(block='normal')])
    summary=rolled.groupby(['block','mode','method'])[['mae14','mae20','base_mae14','delta14']].mean()
    summary.to_csv(out/'summary.csv'); print(summary.round(4).to_string(),flush=True)
    files=[Path(__file__),Path('scripts/ensfinal_independent.py'),ARCHIVE,CONFIGS[2],DATA/'entrenamiento.csv',DATA/'diccionario.xlsx',*out.glob('*.csv')]
    (out/'manifest.json').write_text(json.dumps(dict(rounds=ROUNDS,params=PARAMS,pairs_per_month=PAIRS_PER_MONTH,
        seeds=list(seeds),lightgbm=lgb.__version__,hashes={p.as_posix():sha(p) for p in files}),indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--out',type=Path,required=True); args=parser.parse_args()
    with threadpool_limits(limits=3): run(args.out)
