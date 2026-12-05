"""Frozen historical screens. Aggregate-only checkpoints; no official inference."""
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
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.kernel_approximation import RBFSampler

from competitive import load
from run_v7 import stress_cases
from run_v8 import evaluate
from tadq.data import DATE, Y, sha
from tadq.evaluation import metrics, partitions, reconcile, splits
from tadq.research.autonomous import (centered_ridge, contamination_interval,
                                      minimum_contamination, project_mixture)
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate, fit_design, matrix, quality


def histogram(code, size):
    n = np.bincount(code, minlength=size)
    return n / n.sum()


def mixture_screen(train, val, design, x, xv, g, y, cfg, seed):
    rows, views, blocks = [], [], {}
    for name, cols in cfg['views'].items():
        idx = [design['nums'].index(c) for c in cols]
        a, b = x[:, idx], xv[:, idx]
        aa, bb = np.c_[a, x[:, np.array(idx)+len(design['nums'])]], np.c_[b, xv[:, np.array(idx)+len(design['nums'])]]
        rff = RBFSampler(gamma=.5/len(cols), n_components=cfg['rff_components'], random_state=seed)
        ra, rb = rff.fit_transform(aa), rff.transform(bb)
        blocks[name] = (aa, bb, ra, rb)
        # Split each projection at a source median; keep missing as its own state.
        cut = train[cols].median()
        def code(frame):
            values = frame[cols]
            return np.where(values.isna(), 2, values.gt(cut)) @ (3**np.arange(len(cols)))
        zs, zt = code(train), code(val)
        k = 3**len(cols)
        views.append((histogram(zs[y==0], k), histogram(zs[y==1], k), histogram(zt, k)))
    for mode, i in [('linear', 0), ('rff', 2)]:
        blocks['all'] = tuple(np.column_stack([v[j] for n,v in blocks.items() if n!='all']) for j in range(4))
        for name, features in blocks.items():
            a, b = features[i:i+2]
            f0, f1 = [a[y==j].mean(axis=0) for j in (0,1)]
            p = project_mixture(f0,f1,b.mean(axis=0))
            historical = []
            for m in np.unique(g):
                for j, f in enumerate((f0,f1)):
                    historical.append(np.linalg.norm(a[(g==m)&(y==j)].mean(axis=0)-f))
            # Pooled references are not an independent stability check; also store pairwise range.
            drift = max(historical)
            ratio = p['separation']/drift if drift>1e-10 and np.unique(g).size>1 else None
            rows.append(dict(view=name, basis=mode, historical_drift=float(drift), ratio=ratio,
                             eligible=ratio is not None and ratio>=cfg['min_temporal_separation_ratio'], **p))
    bands = []
    for eps in cfg['contamination']:
        sets = [contamination_interval(*v,eps) for v in views]
        valid = all(s is not None for s in sets)
        lo,hi = (max(s[0] for s in sets), min(s[1] for s in sets)) if valid else (1,0)
        bands.append(dict(eps=eps, views=dict(zip(cfg['views'],sets)), clean=[lo,hi] if lo<=hi else None,
                          total=[(1-eps)*lo, (1-eps)*hi+eps] if lo<=hi else None))
    return rows, bands, {str(r):minimum_contamination(views,r) for r in (.18,.20,.28)}


def cohort(train, val):
    # A financial cross, not a panel: units can be different in every cell/month.
    cut = train.AVANCE_CUO_TOT.median()
    def counts(f):
        x = np.where(f.AVANCE_CUO_TOT.isna(),2,f.AVANCE_CUO_TOT.gt(cut))
        z = np.where(f.NROENT_USO_TARJ_RCC.isna(),2,f.NROENT_USO_TARJ_RCC.gt(0))
        ids = x*3+z
        n = np.bincount(ids,minlength=9)
        pos = np.bincount(ids,weights=f[Y],minlength=9)
        h = n.reshape(3,3)/n.sum()
        dep = h-h.sum(axis=1)[:,None]*h.sum(axis=0)[None,:]
        return n,pos,dep
    a,b,d0 = counts(train[train[DATE]==train[DATE].max()]); c,d,d1 = counts(val)
    r = (b+500*train.loc[train[DATE]==train[DATE].max(),Y].mean())/(a+500)
    return dict(dependence_tv=float(abs(d0-d1).sum()/2), last_source_rate=float(b.sum()/a.sum()),
                target_cohort_rate=float(c@r/c.sum()), composition_pp=float(100*((c/c.sum()-a/a.sum())@r)),
                cells=[dict(source=int(n), target=int(m), source_rate=float(p/n), target_rate=float(q/m))
                       for n,m,p,q in zip(a,c,b,d) if min(n,m)>=100])


def bounded(p, rate, w):
    return reconcile(np.clip(p,1e-6,1-1e-6),rate,w)


def fold(train, val, fields, cfg, v7, frozen, protocol):
    design = fit_design(train,fields,v7)
    a,b = np.column_stack(matrix(design,train)), np.column_stack(matrix(design,val))
    y, yt = train[Y].to_numpy(), val[Y].to_numpy()
    g,_ = pd.factorize(train[DATE],sort=True)
    beta,alpha = fit_shared(a,y,g,c=v7['C'])
    rates = np.bincount(g,weights=y)/np.bincount(g)
    trainp = expit(a@beta+alpha[g]); raw = expit(b@beta+np.median(alpha))
    q = quality(design,val,v7); w = q['weight']
    transported = np.array([expit(b@beta+h).mean() for h in alpha])
    rate = controlled_rate(rates,transported,w,v7['composition_cap'],.12)
    base = bounded(raw,rate,w)
    parts = list(partitions(len(val),20,frozen['partition_seeds']))
    arm = lambda p: evaluate(yt,p,parts)
    out = {'v7':arm(base)}
    sec = {}; step = perf_counter()
    fits, bands, eps = mixture_screen(train,val,design,a,b,g,y,cfg,frozen['seed'])
    for v in fits:
        if v['rate'] is not None:
            out[f"{v['basis']}_{v['view']}"] = arm(bounded(raw,v['rate'],w))
    sec['mixtures']=perf_counter()-step; step=perf_counter()
    # Historical common X, equal weight per month, transformed by source-only model.
    z=a@beta
    common = np.array([np.mean([expit(z[g==m]+h).mean() for m in np.unique(g)]) for h in alpha])
    common_rate = float(np.clip(np.median(common)+w*np.clip(np.median(transported-common),-.005,.005),1e-6,1-1e-6))
    out['standardized'] = arm(bounded(raw,common_rate,w))
    lo,hi=np.quantile(rates,[.25,.75]); winsor=np.clip(rates,lo,hi).mean()
    out['winsor_25'] = arm(bounded(raw,float(winsor),w))
    sec['macro']=perf_counter()-step; step=perf_counter()
    h = centered_ridge(a,y-trainp,g,cfg['ridge'])
    out['residual_ridge'] = arm(bounded(raw+b@h,rate,w))
    centered = y-trainp
    for m in np.unique(g):
        i = g==m
        centered[i] -= centered[i].mean()
    boost = HistGradientBoostingRegressor(max_iter=cfg['boost_rounds'], max_leaf_nodes=15,
               min_samples_leaf=150, learning_rate=.08, l2_regularization=10, early_stopping=False,
               random_state=frozen['seed']).fit(a,centered)
    def nonlinear(x,p,r,weight):
        corr=boost.predict(x); corr-=corr.mean()
        return bounded(p+cfg['boost_fraction']*corr,r,weight)
    out['residual_boost']=arm(nonlinear(b,raw,rate,w)); sec['micro']=perf_counter()-step
    stress=[]; step=perf_counter()
    if protocol=='rolling':
        for name,f,actual,_,_ in stress_cases(val,yt,base,fields,frozen['seed']):
            if name not in ('mask6_exact','block_ent','scale_income','mcar10','shock_intercept','top_shock','covariate_mix'):
                continue
            u=np.column_stack(matrix(design,f)); weight=quality(design,f,v7)['weight']; zz=u@beta
            r=controlled_rate(rates,np.array([expit(zz+h).mean() for h in alpha]),weight,v7['composition_cap'],.12)
            rp=expit(zz+np.median(alpha)); preds={'v7':bounded(rp,r,weight),
                'residual_ridge':bounded(rp+u@h,r,weight),'residual_boost':nonlinear(u,rp,r,weight)}
            row={k:metrics(actual,p,parts,20,probability=False)['mae'] for k,p in preds.items()}
            stress.append(dict(scenario=name,weight=weight,mae=row,regret={k:v-min(row.values()) for k,v in row.items()}))
    sec['stress']=perf_counter()-step
    return dict(metrics=out, moments=fits, contamination=bands, eps_required=eps, cohorts=cohort(train,val),
                stress=stress, quality=q, seconds=sec, matrix_mb=(a.nbytes+b.nbytes)/1e6)


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--out',type=Path,required=True); ap.add_argument('--resume',action='store_true')
    args=ap.parse_args(); data=Path('datos')
    cp,vp,fp=map(Path,['configs/autonomous/screen.json','configs/v7.json','configs/frozen.json'])
    cfg,v7,frozen=[json.loads(p.read_text()) for p in (cp,vp,fp)]
    paths=[cp,vp,fp,Path(__file__),data/'entrenamiento.csv',data/'diccionario.xlsx',*map(Path,[
        'src/tadq/research/autonomous.py','src/tadq/research/v7.py','src/tadq/research/regime.py',
        'src/tadq/evaluation.py','scripts/run_v8.py','scripts/run_v7.py','scripts/competitive.py','src/tadq/data.py',
        'experiments/v7-summary-v2/fold_metrics.csv'])]
    meta=dict(hashes={p.as_posix():sha(p) for p in paths}, versions=[platform.python_version(),np.__version__,pd.__version__,scipy.__version__,sklearn.__version__],config=cfg,seeds=frozen['partition_seeds'])
    args.out.mkdir(parents=True,exist_ok=args.resume); manifest=args.out/'manifest.json'
    if args.resume:
        if json.loads(manifest.read_text())!=meta: raise ValueError('Fingerprint distinto')
    else:
        manifest.write_text(json.dumps(meta,indent=2))
    frame,fields=load(data); ref=pd.read_csv(paths[-1]); start=perf_counter()
    for proto in ('rolling','embargo'):
        for month,t,v in splits(frame[DATE],proto):
            path=args.out/f'{proto}-{month}.json'
            if path.exists(): continue
            tic=perf_counter(); d=fold(frame.loc[t],frame.loc[v],fields,cfg,v7,frozen,proto)
            expected=ref[(ref.protocol==proto)&(ref.month==month)&(ref.method=='v7_full')].mae.iloc[0]
            if abs(d['metrics']['v7']['mae']-expected)>1e-8: raise ValueError('v7 no coincide')
            tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(d|dict(runtime_s=perf_counter()-tic),default=lambda x:x.item(),allow_nan=False)); tmp.replace(path)
            print(proto,month,round(perf_counter()-tic,2),flush=True)
    print('total',round(perf_counter()-start,2))


if __name__=='__main__': main()
