"""Historical portfolio, class-stable views and compatible cross-fitted references."""
import argparse
import itertools
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.special import logit
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.kernel_approximation import RBFSampler

import max_segment as ms
from run_v7 import stress_cases
from tadq.data import sha
from tadq.delivery import fit_v6, scores
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits
from tadq.research.v7 import fit_design, fit_models, infer as infer_v7, matrix

CONFIG=Path('configs/predictive_breakthrough/screen.json')
FROZEN=('ebm_cap','v7_frozen','v6_frozen')


def consensus(a,b):
    """Require distinct estimators to agree in sign; use smaller signal, not sum."""
    a,b=np.asarray(a),np.asarray(b)
    return np.where(a*b>0,np.sign(a)*np.minimum(abs(a),abs(b)),0.)


def views_fit(ref, floor):
    bank={}
    for group in range(5):
        sources=[val[0] for (_,g),val in ref[2].items() if g==group]
        if not sources: continue
        mu=np.array(sources).reshape(len(sources),2,-1,32)
        sep=np.median(np.linalg.norm(mu[:,1]-mu[:,0],axis=-1),axis=0)
        # Relative drift of both class references. Median across source pairs, then worst class.
        drift=np.median([np.linalg.norm(a-b,axis=-1) for a,b in itertools.combinations(mu,2)],axis=0).max(0) if len(mu)>1 else sep
        weights=1/(floor+(drift/np.maximum(sep,.025))**2)
        weights=weights/weights.mean()
        bank[group]=(mu,weights)
    return bank


def stable_segments(b,f,g,p,bank,screen,w):
    x=np.column_stack(matrix(b['d'],f)); z=np.column_stack([r.transform(x[:,ix]) for _,ix,r in b['mappers']]); out=p.copy()
    for k,(mu,weights) in bank.items():
        use=g==k
        if use.sum()<500: continue
        d=mu[:,1]-mu[:,0]; t=z[use].mean(0).reshape(-1,32)
        sep=(d*d).sum(2)
        den=sep@weights
        valid=(sep.sum(1)>=.10**2)&(den>1e-12)
        if not valid.any(): continue
        r=np.clip((((t-mu[:,0])*d).sum(2)@weights)[valid]/den[valid],0,1)
        a=p[use].mean(); shrink=1/(1+(np.ptp(r) if len(r)>1 else .1)/.1)
        rate=a+w*shrink*np.clip(screen['weight']*(np.median(r)-a),-screen['cap'],screen['cap'])
        out[use]=reconcile(p[use],rate,1)
    return out


def score_x(design,frame):
    return np.column_stack(matrix(design,frame))


def cf_fit(tr,fields,cfg,v7,seed):
    y=tr[ms.Y].to_numpy(); m=pd.factorize(tr[ms.DATE],sort=True)[0]; bank=[]
    split=StratifiedKFold(cfg['crossfit_folds'],shuffle=True,random_state=seed)
    for k,(fit,held) in enumerate(split.split(y,m*2+y)):
        rng=np.random.default_rng(seed+k)
        d=fit_design(tr.iloc[fit],fields,v7)
        # A third, never-fit block for identical-column outcome controls on both reference arms.
        cal,ctl=[],[]
        for label in np.unique(m*2+y):
            cell=rng.permutation(held[(m*2+y)[held]==label]); mid=len(cell)*2//3
            cal.extend(cell[:mid]);ctl.extend(cell[mid:])
        cal,ctl=np.array(cal),np.array(ctl)
        clf=LogisticRegression(max_iter=200).fit(score_x(d,tr.iloc[fit]),y[fit]); scores=clf.decision_function(score_x(d,tr))
        rf=RBFSampler(gamma=.5,n_components=48,random_state=seed)
        loc,scale=np.mean(scores[fit]),max(np.std(scores[fit]),.05)
        transform=lambda s: ((s-loc)/scale).reshape(-1,1)
        emb=rf.fit_transform(transform(scores)); refs=[]
        for source in np.unique(m):
            off=[cal[(m[cal]==source)&(y[cal]==c)] for c in (0,1)]
            ins=[rng.choice(fit[(m[fit]==source)&(y[fit]==c)],len(off[c]),replace=False) for c in (0,1)]
            test=[ctl[(m[ctl]==source)&(y[ctl]==c)] for c in (0,1)]
            refs.append((source,[(scores[idxs[0]],scores[idxs[1]],emb[idxs[0]].mean(0),emb[idxs[1]].mean(0)) for idxs in (off,ins)],test))
        bank.append((d,clf,rf,loc,scale,scores,refs))
    return bank


def cf_rates(bank,f,controls=None):
    result=[]
    for k,(d,clf,rf,loc,scale,s,refs) in enumerate(bank):
        z=clf.decision_function(score_x(d,f)); rff=lambda q: rf.transform(((q-loc)/scale).reshape(-1,1)).mean(0)
        target=rff(z)
        for month,arms,test in refs:
            for name,(a,b,u,v) in zip(('cf','ins'),arms):
                calc=lambda zz,tt:[ms.rate_rff(u,v,tt)[0],ms.score_density(a,b,zz,1.25),ms.sweep(a,b,zz,.12)[0]]
                result.append((name,calc(z,target)))
                if controls is not None:
                    # Same source cohort, same independent mixture, and equal calibration sizes.
                    r=.25; n1=min(len(test[1]),len(test[0])//3); q=s[np.r_[test[0][:3*n1],test[1][:n1]]]; vals=calc(q,rff(q))
                    controls.append(dict(split=k,source_index=month,reference=name,truth=r,rff=vals[0],kde=vals[1],sweep=vals[2]))
    return {f'{calc}_{name}':float(np.nanmedian(np.array([v for n,v in result if n==name])[:,j]))
            for name in ('cf','ins') for j,calc in enumerate(('rffscore','kde','sweep'))}


def subscore(y,bank,seeds):
    allmae={k:[] for k in bank}; allerr={k:[] for k in bank}
    for _,lot,order in partitions(len(y),20,seeds):
        n=np.bincount(lot,minlength=20); t=aggregate(y,lot,20)
        for k,p in bank.items():
            err=(round_counts(aggregate(p,lot,20),n)-t)[order[:14]]
            allmae[k].append(np.abs(err).mean()); allerr[k].extend(err)
    base=np.array(allmae['ebm_cap']); floor=np.minimum(allmae['ebm_cap'],allmae['v7_frozen']); original=np.minimum(floor,allmae['v6_frozen'])
    e=np.asarray(allerr['ebm_cap']); e=e.reshape(-1,14); e=(e-e.mean(1,keepdims=True)).ravel()
    for k,a in allmae.items():
        z=np.asarray(a); p=np.minimum(z,floor); v=np.asarray(allerr[k]).reshape(-1,14); v=(v-v.mean(1,keepdims=True)).ravel()
        yield dict(method=k,mae14=z.mean(),win_main=(z<base).mean(),portfolio_min=p.mean(),delta_replace_v6=(p-original).mean(),
                   replace_win=(p<original).mean(),replace_loss=(p>original).mean(),centered_error_corr=np.corrcoef(e,v)[0,1],
                   **{f'lt_{v}':(z<v).mean() for v in (10,15,20,25)})


def run(out):
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    cfg=json.loads(CONFIG.read_text()); old=json.loads(ms.CFG.read_text()); screen,v7,fr,views,ebm=[json.loads(p.read_text()) for p in ms.CONFIGS]
    rev=json.loads(ms.REV_CFG.read_text()); rep=json.loads(ms.RESEARCH.read_text()); v6=json.loads(Path('configs/t002.json').read_text())
    previous=json.loads(Path('artifacts/v7-v1/manifest.json').read_text())['method']
    frame,fields=ms.load(ms.DATA); all_folds=[]; all_scores=[]; all_controls=[]
    for proto in ('rolling','embargo'):
        for month,i,j in splits(frame[ms.DATE],proto):
            key=dict(protocol=proto,month=month); tr,va=frame.loc[i],frame.loc[j]; seed=fr['seed']; y=va[ms.Y].to_numpy()
            b=ms.fit(tr,fields,v7,views['views'],ebm,seed); ref=ms.train_refs(tr,fields,b,views,seed,old)
            full6=fit_v6(tr,fields,v6); full7=fit_models(tr,fields,v7)
            ix=[b['d']['nums'].index(c) for c in rep['latent_fields']]; h=matrix(b['d'],tr)[0][:,ix]; yy=tr[ms.Y].to_numpy()
            joint=(ix,[ms.gmm(h[yy==c],rev['seeds'][0],rev['components'],rev['max_rows']) for c in (0,1)])
            weights=views_fit(ref,cfg['view_drift_floor']); cross=cf_fit(tr,fields,cfg,v7,seed)
            def predict(f,controls=None):
                z=f.drop(columns=ms.Y,errors='ignore'); arms,g,_=ms.predict(b,z,ref,screen,old,joint); p=arms['ebm_cap']; base=p.mean()
                _,diag=ms.infer(b,z,screen); w=diag['quality']; anchor=diag['anchor']
                result={k:arms[k] for k in ('ebm_cap','seg_cap','seg_hetero','rev_blend','rev_tempered')}
                result.update(v6_frozen=scores(full6,z,'v6'),v7_frozen=infer_v7(full7,z,previous)[0])
                stable=stable_segments(b,z,g,p,weights,screen,w) if w else p
                result['stable_segment']=stable
                for scale in cfg['cap_scales']:
                    result[f'seg_scale_{scale:g}']=p+scale*(arms['seg_hetero']-p)
                    delta=consensus(stable.mean()-base,arms['rev_tempered'].mean()-base)
                    # Keep segment composition, but constrain its aggregate delta by joint confirmation.
                    result[f'confirmed_{scale:g}']=reconcile(stable,float(base+scale*delta),1)
                raw=cf_rates(cross,z,controls) if w else {f'{k}_{r}':anchor for k in ('rffscore','kde','sweep') for r in ('cf','ins')}
                for k,r in raw.items():
                    if not np.isfinite(r): r=anchor
                    result[k]=reconcile(p,float(np.clip(anchor+w*(r-anchor),.001,.999)),w)
                    result[k+'_cap']=reconcile(p,anchor+w*np.clip(screen['weight']*(r-anchor),-screen['cap'],screen['cap']),w)
                return result
            controls=[]; bank=predict(va,controls); all_controls.extend(key|d for d in controls)
            scenarios=[('observed',y,bank)]
            if proto=='rolling':
                for name,f,t,_,_ in stress_cases(va,y,bank['v7_frozen'],fields,seed):
                    if name in cfg['stress']:
                        scenarios.append((name,t,bank if name in ('low_demand','shock_intercept','top_shock') else predict(f)))
            for name,truth,preds in scenarios:
                parts=list(partitions(len(truth),20,fr['partition_seeds']))
                for method,p in preds.items():
                    vals=ms.evaluate(truth,p,parts) if name=='observed' else dict(mae=np.mean([np.abs(aggregate(p-truth,l,20)).mean() for _,l,_ in parts]),rate=p.mean(),actual_rate=truth.mean())
                    all_folds.append(key|dict(method=method,scenario=name,signed_pp=100*(p-truth).mean(),**vals))
                all_scores.extend(key|dict(scenario=name,**r) for r in subscore(truth,preds,range(cfg['seed_start'],cfg['seed_start']+cfg['simulation_seeds'])))
            for name,data in [('folds',all_folds),('paired_14',all_scores),('same_source_controls',all_controls)]:
                pd.DataFrame(data).to_csv(out/(name+'.csv'),index=False)
            print(proto,month,flush=True)
    inputs=[CONFIG,ms.CFG,*ms.CONFIGS,ms.REV_CFG,ms.RESEARCH,Path('configs/t002.json'),Path('artifacts/v7-v1/manifest.json'),Path(__file__),Path('scripts/max_segment.py'),ms.DATA/'entrenamiento.csv',ms.DATA/'diccionario.xlsx',*out.glob('*.csv')]
    (out/'manifest.json').write_text(json.dumps({p.as_posix():sha(p) for p in inputs},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True);run(a.out)
