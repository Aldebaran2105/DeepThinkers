"""Reconstruct the two historical OOT vectors and score one fixed 50/50 blend."""
from nonlinear_fe import (ARCHIVE, CONFIGS, DATA, DATE, FOLDS, PARAMS, ROUNDS, STOP, Y,
                          lgb, load, np, pd, profile, reconcile, score, sha, splits, expit,
                          threadpool_limits)
from ensfinal_independent import fit, infer
from tadq.data import CATS
from datetime import datetime
import json
from pathlib import Path


def run():
    out = Path('experiments/last_optimization/run')
    out.mkdir(parents=True)
    frozen_fe = Path('experiments/nonlinear_fe/final/manifest.json')
    pins = json.loads(frozen_fe.read_text())['hashes']
    assert all(sha(Path(k)) == v for k, v in pins.items())
    screen, v7, fr, views, ebm, _ = [json.loads(p.read_text()) for p in CONFIGS]
    ebm['threads'] = 1
    data, fields = load(DATA)
    periods = data[DATE].dt.strftime('%Y-%m')
    assert set(periods) == {'2025-05', '2025-06', '2025-07', '2025-08'}
    grid = [(p, m, tr, te) for p in ('rolling','embargo') for m,tr,te in splits(data[DATE],p)]
    assert tuple((p,m) for p,m,_,_ in grid) == FOLDS
    keys = ['protocol','month','mode','seed']
    metrics = ['mae14','mae20','predicted_total','actual_total']
    references = {'ebm_cap': pd.read_csv(ARCHIVE).query('method=="ebm_cap" and panel=="historical14"').set_index(keys),
                  'lgb_fixed_effects': pd.read_csv(frozen_fe.parent/'paired.csv').query('method=="lgb_fixed_effects"').set_index(keys)}
    rows, covariance = [], []
    for history in dict.fromkeys(tuple(sorted(set(periods[tr]))) for _,_,tr,_ in grid):
        assert datetime.now(STOP.tzinfo) < STOP.replace(minute=40), 'No time for another replay'
        jobs = [(p,m,tr,te) for p,m,tr,te in grid if tuple(sorted(set(periods[tr]))) == history]
        tr = jobs[0][2]
        assert all(np.array_equal(tr,j[2]) for j in jobs)
        train = data.loc[tr,list(fields)].copy()
        levels = {c: pd.Index(train[c].dropna().unique()).sort_values() for c in CATS}
        def prep(df):
            for c, cats in levels.items(): df[c] = pd.Categorical(df[c], categories=cats)
            return df
        y = data.loc[tr,Y].to_numpy(float)
        g = periods[tr].to_numpy()
        cells = [(i,y[i].mean()) for m in history if len(i:=np.flatnonzero(g==m))]
        def fixed(z, _):
            p,d = profile(z,y,cells)
            return d,np.maximum(p*(1-p),1e-8)
        model_ebm = fit(data.loc[tr,[DATE,Y,*fields]],fields,v7,views['views'],ebm,fr['seed'])
        model_fe = lgb.train(PARAMS | {'objective':fixed},lgb.Dataset(prep(train),label=y,categorical_feature=list(CATS),params=PARAMS),num_boost_round=ROUNDS)
        for protocol, month, _, te in jobs:
            f = data.loc[te,list(fields)]
            eb = infer(model_ebm,f,screen)[0]['ebm_cap']; rate = float(eb.mean())
            fe = reconcile(expit(model_fe.predict(prep(f.copy()),raw_score=True)),rate,1)
            blend = .5*(eb+fe)
            np.testing.assert_allclose(blend.mean(),rate,rtol=0,atol=1e-12)
            truth = data.loc[te,Y].to_numpy()
            rr,_ = score(truth,{'ebm_cap':eb,'lgb_fixed_effects':fe,'blend50':blend},20,range(81927,82055))
            df = pd.DataFrame(rr).assign(protocol=protocol,month=month)
            for name, ref in references.items():
                v = df[df.method.eq(name)].set_index(keys)
                assert len(v)==256 and v.index.is_unique
                np.testing.assert_allclose(v[metrics],ref.loc[v.index,metrics],rtol=0,atol=1e-11)
            a,b = eb-truth,fe-truth
            covariance.append(dict(protocol=protocol,month=month,residual_corr=np.corrcoef(a,b)[0,1],
                  ebm_var=a.var(),fe_var=b.var(),blend_var=(blend-truth).var(),signed_pp=100*(rate-truth.mean())))
            rows.append(df)
            print(protocol,month,'both archives matched',flush=True)
    paired = pd.concat(rows,ignore_index=True)
    paired.to_csv(out/'paired.csv',index=False)
    p = paired.pivot(index=keys,columns='method',values='mae14').reset_index()
    p['delta'] = p.blend50-p.ebm_cap; p['win'] = p.delta < -1e-12; p['loss'] = p.delta > 1e-12
    fold = p.groupby(keys[:3])[['ebm_cap','lgb_fixed_effects','blend50','delta','win','loss']].mean().reset_index()
    fold.to_csv(out/'folds.csv',index=False)
    pd.DataFrame(covariance).to_csv(out/'covariance.csv',index=False)
    summary = pd.concat([fold.assign(block=fold.protocol),fold.query("protocol=='rolling' and month!='2025-07'").assign(block='normal')])
    summary = summary.groupby(['block','mode'])[['ebm_cap','lgb_fixed_effects','blend50','delta','win','loss']].mean()
    summary.to_csv(out/'summary.csv'); print(summary.round(5).to_string(),flush=True)
    paths = [Path(__file__),frozen_fe,ARCHIVE,*CONFIGS,*out.glob('*.csv')]
    (out/'manifest.json').write_text(json.dumps(dict(weight_ebm=.5,weight_fixed_effects=.5,hashes={p.as_posix():sha(p) for p in paths}),indent=2))


if __name__=='__main__':
    with threadpool_limits(limits=3): run()
