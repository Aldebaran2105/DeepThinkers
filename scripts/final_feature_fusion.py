"""Final feature fusion: frozen folds, source-only maps, no official inference."""
import argparse
import json
from itertools import combinations
from pathlib import Path

from sklearn.kernel_approximation import RBFSampler

from feature_heuristics import (ARCH, DATA, DATE, OOT, SEEDS, Y, augment, categories, expit,
                                fit_fe, fit_reference, load, np, pd, prepare, reconcile,
                                score, sha, splits, threadpool_limits)
from nonlinear_fe import CONFIGS
from tadq.evaluation import aggregate, partitions
from tadq.research.final_portfolio import fit, infer
from tadq.research.multisource import project

ROOT = Path('experiments/final_feature_fusion')
E = Path('experiments/feature_heuristics/e')
RATIOS = ('rcc_balance_in_income_months', 'card_balance_in_income_months', 'card_entity_breadth',
          'rcc_balance_per_entity', 'disbursements_per_active_month_60m')
ABSOLUTE = ('SALCAP_TOT_RCC', 'INGRESO', 'MTOUSO_TARJETA_RCC', 'SALDO_VIGENTE')


def family(c):
    if c.endswith(('__zero', '__missing')): return 'indicators'
    if c.endswith(('__median_dist', '__profile_iqr')): return 'robust'
    if c in RATIOS: return 'financial'
    if c.endswith(('_pct', '__rank_minus_income')): return 'percentiles'
    raise ValueError(c)


def macro_x(x, refs):
    data = augment(x, refs, 'e')
    keys = [*ABSOLUTE, *RATIOS, *(c for c in data if c.endswith(('_pct','__rank_minus_income')))]
    return data[keys].to_numpy(float)


def joint_rff(x, seed):
    q = np.nanpercentile(np.where(np.isfinite(x), x, np.nan), [5,25,50,75,95], axis=0)
    med = np.nan_to_num(q[2]); spread = q[3]-q[1]
    scale = np.where(spread>0, spread, np.where(q[4]>q[0], q[4]-q[0], 1.))
    def design(a):
        missing = ~np.isfinite(a)
        return np.column_stack((np.where(missing, 0., np.clip((a-med)/scale, -5, 5)), missing))
    k = RBFSampler(gamma=.5/x.shape[1], n_components=32, random_state=seed).fit(design(x))
    return lambda a: k.transform(design(a))


def run(line, out=None):
    out = out or ROOT/line; out.mkdir(parents=True)
    manifest = json.loads((OOT/'manifest.json').read_text())
    assert all(sha(Path(p))==h for p,h in manifest['inputs'].items())
    e_manifest = json.loads((E/'manifest.json').read_text())
    assert all(sha(Path(p))==h for p,h in e_manifest['hashes'].items())
    old_e = pd.read_csv(E/'paired.csv').query("method=='e'").set_index(['protocol','month','mode','seed','method'])
    archive = pd.read_csv(ARCH).set_index(old_e.index.names)
    f, fields = load(DATA); dates = f[DATE]; months = dates.dt.strftime('%Y-%m')
    assert set(months)=={'2025-05','2025-06','2025-07','2025-08'}
    grid = [(p,m,tr,te) for p in ('rolling','embargo') for m,tr,te in splits(dates,p)]; assert len(grid)==5
    screen,v7,fr,views,ebm,_ = [json.loads(p.read_text()) for p in CONFIGS]
    rows, diagnostics, residuals = [], [], []
    for hist in dict.fromkeys(tuple(sorted(set(months[tr]))) for _,_,tr,_ in grid):
        jobs = [j for j in grid if tuple(sorted(set(months[j[2]])))==hist]; tr = jobs[0][2]
        assert all(np.array_equal(tr,j[2]) for j in jobs)
        x = f.loc[tr,list(fields)]; y = f.loc[tr,Y].to_numpy(float); periods = months[tr].to_numpy()
        refs = fit_reference(x,periods); levels = categories(x)
        if line == 'b':
            b = fit(f.loc[tr],fields,v7,views['views'],ebm,fr['seed'],with_ebm=False)
            mx = macro_x(x,refs); mapper = joint_rff(mx,fr['seed']); u = mapper(mx)
            new_mu = np.array([[u[(periods==m)&(y==i)].mean(0) for i in (0,1)] for m in hist])
        else:
            t = prepare(x,levels,refs,'e')
            groups = {k:[c for c in t if c in fields or family(c)!=k] for k in ('percentiles','robust','financial','indicators')} if line=='c' else {'e':list(t)}
            models = {k:fit_fe(t[cols],y,periods) for k,cols in groups.items()}
        for protocol,month,_,te in jobs:
            file = f'{protocol}-{month}.npz'
            assert sha(OOT/file)==next(r['sha256'] for r in manifest['folds'] if r['file']==file)
            with np.load(OOT/file,allow_pickle=False) as a:
                p, fe, blend, truth, idx = (a[k] for k in ('ebm','fe','blend','y','row')); rate = float(a['rate'])
            np.testing.assert_array_equal(idx,f.loc[te].index)
            np.testing.assert_array_equal(truth,f.loc[te,Y]); z = f.loc[te,list(fields)]
            bank = dict(ebm_cap=p,lgb_fixed_effects=fe,blend50=blend)
            if line=='b':
                pred, d = infer(b,z,screen)
                assert abs(pred['ebm_cap'].mean()-rate)<1e-11
                new = mapper(macro_x(z,refs)).mean(0)
                raw = np.asarray(d.get('raw_rates',[]))
                sep = np.square(b['mu'][:,1]-b['mu'][:,0]).sum(1)
                new_sep = np.square(new_mu[:,1]-new_mu[:,0]).sum(1)
                new_raw = np.array([project(mu,new)[1] for mu in new_mu])
                for k in ('joint', 'new_only'):
                    raw_rate = (raw*sep+new_raw*new_sep)/(sep+new_sep) if len(raw) and k=='joint' else new_raw
                    a,w = d['anchor'],d['quality']; med = np.median(np.clip(raw_rate,0,1))
                    r = a+w*np.clip(screen['weight']*(med-a),-screen['cap'],screen['cap']) if np.isfinite(med) else rate
                    bank[k] = reconcile(p,r,1) if abs(r-rate)>1e-13 else p
                    diagnostics.append(dict(protocol=protocol,month=month,method=k,original_raw=raw.tolist(),
                        projected_raw=raw_rate.tolist(),new_separation=new_sep.tolist(),baseline=rate,rate=r,
                        signed_pp=100*(r-truth.mean()),baseline_signed_pp=100*(rate-truth.mean())))
            else:
                dest = prepare(z,levels,refs,'e')
                for k, model in models.items():
                    bank[k] = reconcile(expit(model.predict(dest[groups[k]],raw_score=True)),rate,1)
                if line=='a':
                    e = bank['e']; bank.update(fusion3=(p+fe+e)/3, e50=(p+e)/2)
                    # Persist only locally, for later ablations/integration, never as predictors.
                    np.savez(out/file,e=e,row=idx)
                    for u,v in combinations(('ebm_cap','lgb_fixed_effects','e'),2):
                        er = [truth-bank[k] for k in (u,v)]
                        lot_er = [np.concatenate([aggregate(a-a.mean(),lot,20) for _,lot,_ in partitions(len(truth),20,SEEDS)]) for a in er]
                        residuals.append(dict(protocol=protocol,month=month,left=u,right=v,
                                              row_corr=np.corrcoef(er)[0,1],lot_centered_corr=np.corrcoef(lot_er)[0,1]))
            rr,_ = score(truth,bank,20,SEEDS)
            rows.extend(dict(protocol=protocol,month=month,**r) for r in rr)
        print(line,hist,'completo',flush=True)
    r = pd.DataFrame(rows); keys = list(old_e.index.names); metrics = ['mae14','mae20','actual_total','predicted_total']
    ix = r[r.method.isin(['ebm_cap','lgb_fixed_effects','blend50'])].set_index(keys)
    np.testing.assert_allclose(ix[metrics],archive.loc[ix.index,metrics],rtol=0,atol=1e-11)
    if line=='a':
        ix = r[r.method.eq('e')].set_index(keys)
        np.testing.assert_allclose(ix[metrics],old_e.loc[ix.index,metrics],rtol=0,atol=1e-11)
    base = r[r.method.eq('ebm_cap' if line=='b' else 'blend50')].set_index(keys[:-1])
    r = r.join(base.mae14.rename('reference'),on=keys[:-1]); r['delta'] = r.mae14-r.reference
    if line=='c':
        r = r.join(old_e.droplevel('method').mae14.rename('e_mae14'),on=keys[:-1]); r['delta_e'] = r.mae14-r.e_mae14
    r.to_csv(out/'paired.csv',index=False)
    if diagnostics: pd.DataFrame(diagnostics).to_json(out/'rates.json',orient='records',indent=2)
    if residuals: pd.DataFrame(residuals).to_csv(out/'residuals.csv',index=False)
    cols = ['mae14','mae20','delta']+(['delta_e'] if line=='c' else [])
    f = r.groupby(keys[:3]+['method'])[cols].mean().reset_index()
    f['mc95_halfwidth'] = r.groupby(keys[:3]+['method']).delta.std().to_numpy()*1.96/np.sqrt(128)
    f.to_csv(out/'folds.csv',index=False)
    s = pd.concat([f.assign(block=f.protocol),f.query("protocol=='rolling' and month!='2025-07'").assign(block='normal')])
    s = s.groupby(['mode','method','block'])[cols].mean(); s.to_csv(out/'summary.csv')
    inputs = [Path(__file__),Path('scripts/feature_heuristics.py'),OOT/'manifest.json',E/'manifest.json',ARCH,*CONFIGS,*out.glob('*.csv'),*out.glob('*.npz'),*out.glob('rates.json')]
    (out/'manifest.json').write_text(json.dumps({p.as_posix():sha(p) for p in inputs},indent=2))
    print(s.loc['operational'].unstack('block').round(6).to_string(),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('line',choices='abc')
    p.add_argument('--out',type=Path); args=p.parse_args()
    with threadpool_limits(limits=3): run(args.line,args.out)
