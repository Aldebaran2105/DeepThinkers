"""Historical supervised temporal contrast; no official inference."""
import argparse
import json
from pathlib import Path
import sys
from itertools import combinations

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.model_selection import train_test_split

sys.path.append(str(Path('artifacts/acceleration/deps-torch').resolve()))
import torch
from torch import nn
from torch.nn import functional as F

from competitive import load
from max_segment import private_scores, rate_rff
from run_v8 import evaluate
from tadq.data import DATE, Y, sha
from tadq.evaluation import partitions, reconcile, splits
from tadq.research.v7 import fit_design, matrix, quality

CONFIG=Path('configs/high_risk_challenger.json')


def temporal_loss(z,y,g,t):
    same=y[:,None]==y
    pos=same & (g[:,None]!=g)
    keep=pos.any(dim=1)
    if not keep.any():return z.sum()*0
    logits=z@z.T/t
    denom=logits.masked_fill(~(pos | ~same),-torch.inf).logsumexp(dim=1)
    return (denom[keep]-(logits*pos).sum(dim=1)[keep]/pos.sum(dim=1)[keep]).mean()


def fit(x,y,g,ids,cfg,seed,weight):
    torch.manual_seed(seed); rng=np.random.default_rng(seed)
    enc=nn.Sequential(nn.Linear(x.shape[1],cfg['width']),nn.LayerNorm(cfg['width']),nn.GELU(),nn.Linear(cfg['width'],cfg['embedding']))
    head=nn.Linear(cfg['embedding'],1); opt=torch.optim.AdamW([*enc.parameters(),*head.parameters()],lr=.002)
    cells=[ids[(g[ids]==k)&(y[ids]==c)] for k in np.unique(g) for c in (0,1)]
    for _ in range(cfg['steps']):
        ix=np.concatenate([rng.choice(a,cfg['cell_batch']) for a in cells]); h=enc(x[ix]); z=F.normalize(h,dim=-1)
        loss=F.binary_cross_entropy_with_logits(head(h).ravel(),torch.as_tensor(y[ix],dtype=h.dtype))
        if weight:loss=loss+weight*temporal_loss(z,torch.as_tensor(y[ix]),torch.as_tensor(g[ix]),cfg['temperature'])
        opt.zero_grad();loss.backward();opt.step()
    return enc.eval(),head.eval()


def features(model,x):
    enc,head=model
    with torch.inference_mode():
        h=torch.cat([enc(b) for b in x.split(4096)])
        return F.normalize(h,dim=-1).numpy().astype(float),head(h).ravel().numpy().astype(float)


def run(out):
    torch.set_num_threads(2);torch.use_deterministic_algorithms(True)
    cfg=json.loads(CONFIG.read_text());fr,v7=[json.loads(Path(p).read_text()) for p in ('configs/frozen.json','configs/v7.json')]
    data=Path('datos');frame,fields=load(data); assert set(frame[DATE].dt.strftime('%Y-%m'))=={f'2025-0{i}' for i in range(5,9)}
    baseline=Path('experiments/final_competitive_research/portfolio/fold_metrics.csv')
    prior=pd.read_csv(baseline).query("method=='ebm_cap'").set_index(['protocol','month']);rows=[];protos=[];sim=[];cache={}
    for proto in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],proto):
            tr,va=frame.loc[i],frame.loc[j]; truth=va[Y].to_numpy();y=tr[Y].to_numpy();g,months=pd.factorize(tr[DATE],sort=True)
            key=dict(protocol=proto,month=month,n_sources=len(months),contrast_active=len(months)>1)
            base=prior.loc[(proto,month)];anchor=float(base.rate);parts=list(partitions(len(va),20,fr['partition_seeds']))
            for seed in cfg['seeds']:
                ids,cal=train_test_split(np.arange(len(y)),stratify=g*2+y,random_state=seed,test_size=cfg['calibration_fraction'])
                d=fit_design(tr.iloc[ids],fields,v7); x,t=[torch.from_numpy(np.column_stack(matrix(d,f)).astype('float32')) for f in (tr,va.drop(columns=Y))]
                w=quality(d,va,v7)['weight']; scores={}
                for name in ('bce','contrast'):
                    weight=cfg['contrast_weight'] if name=='contrast' and len(months)>1 else 0.
                    tag=(tuple(months),seed,weight)
                    if tag not in cache:
                        mod=fit(x,y,g,ids,cfg,seed,weight); cache[tag]=(mod,*features(mod,x[cal]))
                    mod,h,s=cache[tag];z,tlog=features(mod,t); refs=[]; source=[];calibrated=[]; separations=[]
                    for k in np.unique(g):
                        use=g[cal]==k; r=float(y[cal][use].mean()); source.append(r)
                        centers=np.array([h[use&(y[cal]==c)].mean(0) for c in (0,1)]);refs.append(centers)
                        _,sep=rate_rff(*centers,z.mean(0));separations.append(sep)
                        # Prior calibration of the class-balanced head using only reserved source rows.
                        from scipy.optimize import brentq
                        s0=s[use]; off=brentq(lambda a:expit(s0+a).mean()-r,-100,100)
                        calibrated.append(expit(tlog+off).mean())
                    refs=np.array(refs); raw=np.median([rate_rff(*centers,z.mean(0))[0] for centers in refs]); gap=np.median(separations)
                    daily=float(np.median(calibrated)); cap=anchor+w*np.clip(.25*(raw-anchor),-.003,.003) if gap>=.05 else anchor
                    zz=np.array([z[truth==c].mean(0) for c in (0,1)])
                    drift=np.linalg.norm(refs-zz,axis=-1); hist=[np.linalg.norm(a-b,axis=1) for a,b in combinations(refs,2)]
                    protos.append(key|dict(seed=seed,encoder=name,separation=gap,source_drift=np.mean(hist) if hist else np.nan,
                                          destination_drift_y0=drift[:,0].mean(),destination_drift_y1=drift[:,1].mean(),
                                          normalized_destination_drift=drift.mean()/max(gap,1e-12),raw_prototype_rate=raw,pcc_rate=daily))
                    for suffix,r in [('fixed',anchor),('pcc',daily),('prototype',raw),('cap',cap)]:
                        a=reconcile(expit(tlog),float(np.clip(r,.001,.999)),w); k=name+'_'+suffix; scores[k]=a
                        rows.append(key|dict(seed=seed,method=k,**evaluate(truth,a,parts)))
                for row in private_scores(truth,scores|{'ebm_cap':scores['bce_fixed']},range(cfg['simulation_start'],cfg['simulation_start']+cfg['simulation_seeds'])):
                    if row['method']=='ebm_cap':continue
                    row['delta14_vs_bce_fixed']=row.pop('delta14');row['beat_bce_fixed']=row.pop('beat_principal');sim.append(key|dict(seed=seed,**row))
            print(proto,month,flush=True)
    f=pd.DataFrame(rows); f['signed_pp']=100*(f.rate-f.actual_rate)
    master=f.pivot_table(index='method',columns='protocol',values='mae'); rr=f.query("protocol=='rolling'")
    master['normal']=rr.query("month!='2025-07'").groupby('method').mae.mean();master['oracle']=rr.groupby('method').oracle_mae.mean()
    master['macro_mae_pp']=rr.groupby('method').signed_pp.apply(lambda p:p.abs().mean());master['seed_sd_rate_pp']=100*f.groupby(['method','protocol','month']).rate.std().groupby('method').mean()
    master.loc['archived_ebm_cap',list(master.columns[:5])]=[prior.xs('embargo').mae.mean(),prior.xs('rolling').mae.mean(),prior.xs('rolling').drop('2025-07').mae.mean(),prior.xs('rolling').oracle_mae.mean(),100*(prior.xs('rolling').rate-prior.xs('rolling').actual_rate).abs().mean()]
    for name,t in [('fold_metrics',f),('master',master.reset_index()),('prototype_drift',pd.DataFrame(protos)),('sim14',pd.DataFrame(sim))]:t.to_csv(out/(name+'.csv'),index=False)
    lock=json.loads(Path('configs/final_predictive_attack/seg_cap.json').read_text())['sha256']; assert all(sha(Path(p))==h for p,h in lock.items())
    new=Path('artifacts/FINAL_PREDICTIVE_ATTACK_UPLOAD/DeepThinkers_RFF_Segmented.csv'); assert sha(new)=='fedcedd8e0ae0889ffbcffff7d4e57d403f0742e4887805992fd67a858381cb4'
    paths=[CONFIG,Path(__file__),baseline,Path('configs/frozen.json'),Path('configs/v7.json'),data/'entrenamiento.csv',data/'diccionario.xlsx',*out.glob('*.csv')]
    (out/'manifest.json').write_text(json.dumps(dict(torch=torch.__version__,verified_pins=len(lock),experimental_csv=sha(new),sha256={p.as_posix():sha(p) for p in paths}),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True);run(a.out)
