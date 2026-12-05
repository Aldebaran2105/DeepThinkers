"""History-only shared recovery: conditional Brier gate and monotone beta calibration."""
import argparse
import json
from pathlib import Path

from ensfinal_independent import (ARCHIVE, BASE, CONFIGS, DATA, DATE, FOLDS, Y,
                                  archive_verify, fit, infer, load, raw_scores,
                                  reconcile, score, sha, splits, threadpool_limits)
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit

CARD = 'MTOUSO_TARJETA_RCC'
SEEDS = range(81927, 82055)


def region(frame):
    x = frame[CARD].to_numpy(float)
    return np.where(np.isnan(x), 2, x > 0).astype(int)


def beta_design(p):
    p = np.clip(p, 1e-8, 1 - 1e-8)
    return np.column_stack([np.log(p), -np.log1p(-p), np.ones(len(p))])


def calibrate(records):
    y, p, v, g = map(np.concatenate, zip(*records))
    d = v - p
    num = np.bincount(g, weights=(y-p)*d, minlength=3)
    den = np.bincount(g, weights=d*d, minlength=3)
    weights = np.clip(num/(den+25.), 0, .5)
    x = beta_design(p)
    initial = np.array([1., 1., 0.])
    def loss(a):
        z = x@a
        h = a-initial
        return (np.mean(np.logaddexp(0,z)-y*z)+.01*(h@h)/2,
                x.T@(expit(z)-y)/len(y)+.01*h)
    opt = minimize(loss, initial, jac=True, method='L-BFGS-B', bounds=[(.05,4),(.05,4),(-3,3)])
    assert opt.success, opt.message
    return weights, opt.x


def main(out):
    out.mkdir(parents=True)
    screen, v7, fr, views, ebm, _ = [json.loads(p.read_text()) for p in CONFIGS]
    ebm['threads'] = 1
    data, fields = load(DATA)
    periods = data[DATE].dt.strftime('%Y-%m')
    assert set(periods)=={'2025-05','2025-06','2025-07','2025-08'}
    grid=[(p,m,tr,te) for p in ('rolling','embargo') for m,tr,te in splits(data[DATE],p)]
    assert tuple((p,m) for p,m,_,_ in grid)==FOLDS
    archive=pd.read_csv(ARCHIVE).query('method == @BASE and panel == "historical14"').set_index(['protocol','month','mode','seed'])
    pending={}; cache={}; rows=[]; meta=[]
    # Group identical training windows; earlier same-protocol targets become OOT calibration data.
    for history in dict.fromkeys(tuple(sorted(set(periods[tr]))) for _,_,tr,_ in grid):
        jobs=[(p,m,tr,te) for p,m,tr,te in grid if tuple(sorted(set(periods[tr])))==history]
        tr=jobs[0][2]
        assert all(np.array_equal(tr,j[2]) for j in jobs)
        b=fit(data.loc[tr,[DATE,Y,*fields]],fields,v7,views['views'],ebm,fr['seed'])
        for protocol,month,_,te in jobs:
            f=data.loc[te,list(fields)]
            bank,q=infer(b,f,screen)
            p=bank[BASE]; rate=float(p.mean()); w=q['quality']; g=region(f)
            _,s=raw_scores(b,f)
            v=reconcile(expit(s+np.median(b['alpha'])),rate,w)
            eligible=[m for p0,m in cache if p0==protocol and m in history]
            pred={BASE:p,'card_gate':p,'beta_oot':p}
            weights=beta=None
            if eligible and w>0:
                weights,beta=calibrate([cache[protocol,m] for m in eligible])
                t=weights[g]
                pred.update(card_gate=reconcile(p+(v-p)*t,rate,1),
                            beta_oot=reconcile(expit(beta_design(p)@beta),rate,1))
            for values in pred.values():
                np.testing.assert_allclose(values.mean(),rate,rtol=0,atol=1e-11)
            y=data.loc[te,Y].to_numpy()
            # Retrospective inner macro reconciliation isolates composition in the OOT training record.
            cache[protocol,month]=(y,reconcile(p,float(y.mean()),1),reconcile(v,float(y.mean()),1),g)
            scored,_=score(y,pred,20,SEEDS)
            panel=pd.DataFrame(scored).assign(protocol=protocol,month=month)
            archive_verify(panel,archive)
            rows.append(panel)
            meta.append(dict(protocol=protocol,month=month,source=list(history),eligible=eligible,
                             weights=weights.tolist() if weights is not None else None,
                             beta=beta.tolist() if beta is not None else None,signed_pp=100*(rate-y.mean())))
            print(protocol,month,eligible,flush=True)
        del b
    frame=pd.concat(rows,ignore_index=True)
    frame.to_csv(out/'paired.csv',index=False)
    by=frame.groupby(['protocol','month','mode','method'])[['mae14','mae20']].mean().reset_index()
    by.to_csv(out/'folds.csv',index=False)
    tb=pd.concat([by.assign(block=by.protocol),by.query("protocol=='rolling' and month!='2025-07'").assign(block='normal')])
    tb.groupby(['block','mode','method'])[['mae14','mae20']].mean().to_csv(out/'summary.csv')
    (out/'manifest.json').write_text(json.dumps(dict(folds=meta,hashes={p.as_posix():sha(p) for p in
          [Path(__file__),Path('scripts/ensfinal_independent.py'),ARCHIVE,*CONFIGS,*out.glob('*.csv')]}),indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    with threadpool_limits(limits=1):
        main(args.out)
