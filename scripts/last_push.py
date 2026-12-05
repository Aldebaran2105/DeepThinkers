"""No refits: historical post-processing screen, with E as labelled CatBoost sensitivity only."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit, logit

from tadq.data import sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts

OOT = Path('experiments/heuristic_attack/oot')
FUSION = Path('experiments/final_feature_fusion/a')
OUT = Path('experiments/last_push')


def run():
    m = json.loads((OOT/'manifest.json').read_text())
    histories = json.loads((FUSION/'manifest.json').read_text())
    w = json.loads(Path('experiments/heuristic_v2/a/weights.json').read_text())
    w = {(r['protocol'], r['month']): r['weights']['centered'] for r in w}
    rows=[]
    for f in m['folds']:
        path=OOT/f['file']; ep=FUSION/path.name
        assert sha(path)==f['sha256'] and sha(ep)==histories[ep.as_posix()]
        protocol,month=path.stem.split('-',1)
        with np.load(path,allow_pickle=False) as a, np.load(ep,allow_pickle=False) as b:
            ebm,fe,blend,y,row=(a[k] for k in ('ebm','fe','blend','y','row')); e=b['e']; rate=float(a['rate'])
            np.testing.assert_array_equal(b['row'],row)
        all_scores=np.vstack([ebm,fe,e]); logits=logit(np.clip(all_scores,1e-12,1-1e-12))
        scores=dict(ebm=ebm,fe=fe,blend50=blend,e=e,
                    logits2=reconcile(expit(logits[:2].mean(0)),rate,1),
                    logits3_E_sensitivity=reconcile(expit(logits.mean(0)),rate,1),
                    median3_E_sensitivity=reconcile(np.median(all_scores,axis=0),rate,1),
                    adaptive=ebm+w[protocol,month]*(fe-ebm))
        assert all(abs(p.mean()-rate)<1e-12 for p in scores.values())
        for seed,lot,order in partitions(len(y),20,range(81927,82055)):
            n=np.bincount(lot,minlength=20); yy=aggregate(y,lot,20)
            for k,p in scores.items():
                x=aggregate(p,lot,20)
                for r,z in [('fixed',round_counts(x,n)),('independent',np.clip(np.rint(x),0,n))]:
                    error=abs(z-yy)
                    rows.append(dict(protocol=protocol,month=month,seed=seed,scorer=k,rounding=r,
                        mae14=error[order[:14]].mean(),mae20=error.mean(),total=int(z.sum())))
    r=pd.DataFrame(rows); idx=['protocol','month','seed']; k=idx+['scorer','rounding']
    archive=pd.read_csv(FUSION/'paired.csv').query("mode=='operational'").set_index(idx+['method'])
    for arm, method in [('ebm','ebm_cap'),('fe','lgb_fixed_effects'),('blend50','blend50'),('e','e')]:
        t=r.query("scorer==@arm and rounding=='fixed'").set_index(idx)
        ref=archive.xs(method,level='method').loc[t.index]
        np.testing.assert_allclose(t[['mae14','mae20']],ref[['mae14','mae20']],atol=1e-11,rtol=0)
    for arm in ('e','ebm','blend50'):
        t=r.query("scorer==@arm and rounding=='fixed'").set_index(idx)
        r=r.join(t.mae14.rename('ref'),on=idx); r['delta_'+arm]=r.mae14-r.pop('ref')
    out=pd.concat([r.assign(block=r.protocol),r.query("protocol=='rolling' and month!='2025-07'").assign(block='normal')])
    s=out.groupby(['scorer','rounding','block'])[['mae14','delta_e','delta_ebm','delta_blend50']].mean()
    OUT.mkdir(parents=True); r.to_csv(OUT/'paired.csv',index=False); s.to_csv(OUT/'summary.csv')
    print(s['delta_e'].unstack().round(5).to_string())
    print(r.query("scorer=='ebm'").groupby(['rounding','protocol','month']).delta_ebm.mean().round(5).to_string())


if __name__=='__main__':
    run()
