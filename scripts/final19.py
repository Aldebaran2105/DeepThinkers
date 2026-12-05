"""Three fixed challengers. Historical evaluation only; preserve the original macro."""
import argparse
import json
from importlib.metadata import version
from pathlib import Path

from scipy.special import logit

from feature_heuristics import (DATA, DATE, OOT, PARAMS, ROUNDS, SEEDS, Y, augment, categories,
    expit, fit_reference, lgb, load, np, pd, prepare, profile, reconcile, score, sha, splits, threadpool_limits)
from nonlinear_fe import CONFIGS
from tadq.evaluation import aggregate, partitions
from tadq.research.v7 import fit_design, matrix

ROOT = Path('experiments/final19')
FUSION = Path('experiments/final_feature_fusion/a')
BAG = (1729, 2718, 31415)
CAT = dict(iterations=240, depth=5, learning_rate=.06, l2_leaf_reg=8., random_seed=1729,
           thread_count=2, verbose=False, allow_writing_files=False)
SHRINK = 5000


def source_offset(y, periods):
    offset = np.empty_like(y)
    for m in sorted(set(periods)):
        i = periods==m
        offset[i] = logit((y[i].sum()+SHRINK*y.mean())/(i.sum()+SHRINK))
    return offset


def train(arm, frame, fields):
    x = frame[list(fields)]; y = frame[Y].to_numpy(float)
    g = frame[DATE].dt.strftime('%Y-%m').to_numpy(); refs = fit_reference(x,g)
    if arm=='b':
        levels = categories(x); t = prepare(x,levels,refs,'e')
        cells = [(i,y[i].mean()) for m in sorted(set(g)) if len(i:=np.flatnonzero(g==m))]
        def obj(z,_):
            p,d = profile(z,y,cells)
            return d,np.maximum(p*(1-p),1e-8)
        ds = lgb.Dataset(t,label=y,categorical_feature=list(levels),params=PARAMS)
        models = [lgb.train(PARAMS|dict(objective=obj,seed=seed,feature_fraction_seed=seed),ds,
                            num_boost_round=ROUNDS) for seed in BAG]
        def predict(z):
            z = prepare(z[list(fields)],levels,refs,'e')
            return np.mean([expit(m.predict(z,raw_score=True)) for m in models],axis=0)
        return predict
    _,v7,fr,_,ebm,_ = [json.loads(p.read_text()) for p in CONFIGS]
    design = fit_design(frame,fields,v7)
    def transform(z):
        z = z[list(fields)]
        a = augment(z,refs,'e').iloc[:,len(fields):].to_numpy(dtype=np.float32)
        return np.column_stack([*(v.astype(np.float32) for v in matrix(design,z)),a])
    t = transform(x)
    if arm=='a':
        from interpret.glassbox import ExplainableBoostingClassifier
        from joblib import parallel_config
        model = ExplainableBoostingClassifier(**ebm['ebm'],random_state=fr['seed'],n_jobs=1)
        with parallel_config(backend='threading'):
            model.fit(t,y)
        return lambda z: expit(model.decision_function(transform(z)))
    from catboost import CatBoostClassifier, Pool
    model = CatBoostClassifier(**CAT).fit(Pool(t,label=y,baseline=source_offset(y,g)))
    # CatBoost Pool baseline is training-only; predict without any calendar offset.
    return lambda z: expit(model.predict(transform(z),prediction_type='RawFormulaVal',thread_count=2))


def evaluate(arm,out):
    out.mkdir(parents=True)
    oot = json.loads((OOT/'manifest.json').read_text()); pins = json.loads((FUSION/'manifest.json').read_text())
    assert all(sha(Path(p))==h for p,h in oot['inputs'].items())
    assert all(sha(Path(p))==h for p,h in pins.items())
    ref = pd.read_csv(FUSION/'paired.csv'); keys=['protocol','month','mode','seed','method']
    ref = ref.set_index(keys)
    f,fields = load(DATA); dates=f[DATE]; months=dates.dt.strftime('%Y-%m')
    assert set(months)=={'2025-05','2025-06','2025-07','2025-08'}
    grid=[(p,m,tr,te) for p in ('rolling','embargo') for m,tr,te in splits(dates,p)]; assert len(grid)==5
    rows, corr = [], []
    for hist in dict.fromkeys(tuple(sorted(set(months[tr]))) for _,_,tr,_ in grid):
        jobs = [j for j in grid if tuple(sorted(set(months[j[2]])))==hist]; tr=jobs[0][2]
        assert all(np.array_equal(tr,j[2]) for j in jobs)
        predict = train(arm,f.loc[tr],fields)
        for proto,m,_,te in jobs:
            file=f'{proto}-{m}.npz'; path=OOT/file
            assert sha(path)==next(v['sha256'] for v in oot['folds'] if v['file']==file)
            with np.load(path,allow_pickle=False) as z:
                ebm,fe,blend,y,row=(z[k] for k in ('ebm','fe','blend','y','row')); rate=float(z['rate'])
            with np.load(FUSION/file,allow_pickle=False) as z:
                e=z['e']; np.testing.assert_array_equal(z['row'],row)
            np.testing.assert_array_equal(f.loc[te].index,row)
            np.testing.assert_array_equal(f.loc[te,Y],y)
            raw=predict(f.loc[te,list(fields)])
            assert np.isfinite(raw).all() and ((0<=raw)&(raw<=1)).all()
            q=reconcile(raw,rate,1); assert abs(q.mean()-rate)<1e-12
            bank=dict(ebm_cap=ebm,lgb_fixed_effects=fe,blend50=blend,e=e,new=q)
            if arm=='c': bank['cat_e50']=(q+e)/2
            rr,_=score(y,bank,20,SEEDS)
            rows.extend(dict(protocol=proto,month=m,**r) for r in rr)
            def lot_error(p):
                err=y-p; err-=err.mean()
                return np.concatenate([aggregate(err,lots,20) for _,lots,_ in partitions(len(y),20,SEEDS)])
            errors = [lot_error(bank[k]) for k in ('new','e','ebm_cap','lgb_fixed_effects')]
            corr.append(dict(protocol=proto,month=m,**dict(zip(('vs_e','vs_ebm','vs_fe'),np.corrcoef(errors)[0,1:]))))
        print(arm,hist,'completo',flush=True)
        del predict
    r=pd.DataFrame(rows); ctrl=r[r.method.isin(['ebm_cap','lgb_fixed_effects','blend50','e'])].set_index(keys)
    cols=['mae14','mae20','predicted_total','actual_total']
    np.testing.assert_allclose(ctrl[cols],ref.loc[ctrl.index,cols],atol=1e-11,rtol=0)
    for k in ('e','ebm_cap','blend50'):
        b=r[r.method.eq(k)].set_index(keys[:-1]); r=r.join(b.mae14.rename(k),on=keys[:-1]); r['delta_'+k]=r.mae14-r[k]
    assert r.groupby(keys[:-1]).predicted_total.nunique().max()==1
    r.to_csv(out/'paired.csv',index=False); pd.DataFrame(corr).to_csv(out/'correlations.csv',index=False)
    cols=['mae14','mae20','delta_e','delta_ebm_cap','delta_blend50']
    idx=['mode','protocol','month','method']
    f=r.groupby(idx)[cols].mean().reset_index()
    f['mc95_e_halfwidth']=1.96*r.groupby(idx).delta_e.std().to_numpy()/np.sqrt(128)
    f['mc95_ebm_halfwidth']=1.96*r.groupby(idx).delta_ebm_cap.std().to_numpy()/np.sqrt(128)
    f.to_csv(out/'folds.csv',index=False)
    s=pd.concat([f.assign(block=f.protocol),f.query("protocol=='rolling' and month!='2025-07'").assign(block='normal')])
    s=s.groupby(['mode','method','block'])[cols].mean(); s.to_csv(out/'summary.csv')
    files=[Path(__file__),Path('scripts/feature_heuristics.py'),Path('scripts/nonlinear_fe.py'),
           FUSION/'manifest.json',OOT/'manifest.json',*CONFIGS,*out.glob('*.csv')]
    pkgs=['lightgbm','numpy','pandas','scipy','scikit-learn']+({'a':['interpret-core'],'b':[],'c':['catboost']}[arm])
    (out/'manifest.json').write_text(json.dumps(dict(arm=arm,versions={p:version(p) for p in pkgs},
        hashes={p.as_posix():sha(p) for p in files}),indent=2))
    print(s.loc['operational'].unstack('block').round(5).to_string(),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('arm',choices='abc')
    p.add_argument('--out',type=Path); a=p.parse_args()
    with threadpool_limits(limits=3): evaluate(a.arm,a.out or ROOT/a.arm)
