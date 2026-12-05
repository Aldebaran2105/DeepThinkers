"""Reproduce frozen OOT scores once; save aligned arrays locally, never September."""
from pathlib import Path
import json
from nonlinear_fe import CONFIGS, DATA, DATE, Y, PARAMS, ROUNDS, lgb, load, np, pd, profile, reconcile, score, sha, splits, expit, threadpool_limits
from ensfinal_independent import fit, infer
from tadq.data import CATS

OUT=Path('experiments/heuristic_attack/oot')
ARCH=Path('experiments/last_optimization/run/paired.csv')


def run():
    OUT.mkdir(parents=True,exist_ok=False)
    screen,v7,fr,views,ebm,_=[json.loads(p.read_text()) for p in CONFIGS]; ebm['threads']=1
    f,fields=load(DATA); mo=f[DATE].dt.strftime('%Y-%m'); assert set(mo)=={'2025-05','2025-06','2025-07','2025-08'}
    grid=[(p,m,tr,te) for p in ('rolling','embargo') for m,tr,te in splits(f[DATE],p)]
    ref=pd.read_csv(ARCH).set_index(['protocol','month','mode','seed','method']); meta=[]
    for hist in dict.fromkeys(tuple(sorted(set(mo[tr]))) for _,_,tr,_ in grid):
        jobs=[(p,m,tr,te) for p,m,tr,te in grid if tuple(sorted(set(mo[tr])))==hist]; tr=jobs[0][2]
        assert all(np.array_equal(tr,j[2]) for j in jobs)
        x=f.loc[tr,list(fields)].copy(); levels={c:pd.Index(x[c].dropna().unique()).sort_values() for c in CATS}
        def prep(d):
            for c,cats in levels.items(): d[c]=pd.Categorical(d[c],categories=cats)
            return d
        y=f.loc[tr,Y].to_numpy(float); g=mo[tr].to_numpy(); cells=[(i,y[i].mean()) for m in hist if len(i:=np.flatnonzero(g==m))]
        def objective(z,_):
            p,d=profile(z,y,cells); return d,np.maximum(p*(1-p),1e-8)
        b=fit(f.loc[tr,[DATE,Y,*fields]],fields,v7,views['views'],ebm,fr['seed'])
        l=lgb.train(PARAMS|{'objective':objective},lgb.Dataset(prep(x),label=y,categorical_feature=list(CATS),params=PARAMS),num_boost_round=ROUNDS)
        for protocol,month,_,te in jobs:
            t=f.loc[te,list(fields)]; eb,diag=infer(b,t,screen); p=eb['ebm_cap']; rate=p.mean()
            q=reconcile(expit(l.predict(prep(t.copy()),raw_score=True)),rate,1); h=(p+q)*.5
            truth=f.loc[te,Y].to_numpy(); rr,_=score(truth,{'ebm_cap':p,'lgb_fixed_effects':q,'blend50':h},20,range(81927,82055))
            d=pd.DataFrame(rr).assign(protocol=protocol,month=month).set_index(ref.index.names)
            cols=['mae14','mae20','predicted_total','actual_total']; np.testing.assert_allclose(d[cols],ref.loc[d.index,cols],rtol=0,atol=1e-11)
            path=OUT/f'{protocol}-{month}.npz'; tmp=path.with_suffix('.tmp.npz')
            np.savez(tmp,ebm=p,fe=q,blend=h,y=truth,row=t.index.to_numpy(),quality=diag['quality'],rate=rate); tmp.replace(path)
            meta.append(dict(file=path.name,history=list(hist),sha256=sha(path),n=len(t)))
            print(protocol,month,len(t),'archive exact',flush=True)
        del b,l
    paths=[Path(__file__),ARCH,DATA/'entrenamiento.csv',DATA/'diccionario.xlsx',Path('scripts/nonlinear_fe.py'),Path('scripts/last_optimization.py'),*CONFIGS]
    (OUT/'manifest.json').write_text(json.dumps(dict(folds=meta,inputs={p.as_posix():sha(p) for p in paths}),indent=2))


if __name__=='__main__':
    with threadpool_limits(limits=3): run()
