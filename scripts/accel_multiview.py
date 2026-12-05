"""Neural financial views with cross-view attention and masked reconstruction."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.nn import functional as F
from scipy.special import expit
from sklearn.model_selection import train_test_split

from competitive import load
from run_v8 import evaluate
from tadq.data import DATE,Y,sha
from tadq.evaluation import partitions,reconcile,splits
from tadq.research.accel_repr import dfm,reference_moments,tensor
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate,fit_design,matrix,quality


def family(name):
    if 'TARJ' in name: return 'cards'
    if name.startswith(('AVANCE','MESES_PENDIENTES','NRO_CUO','PLAZO','MESES_VIG')): return 'term'
    if 'RCC' in name: return 'rcc'
    if 'HIST' in name or 'DESEM' in name or 'ANTIG' in name: return 'history'
    if 'ENT' in name or 'SALDO' in name: return 'ent'
    return 'other'


class MultiView(nn.Module):
    def __init__(self, idx, dim, rates, reconstruct):
        super().__init__(); self.idx=idx; self.reconstruct=reconstruct
        self.enc=nn.ModuleList(nn.Sequential(nn.Linear(len(i),16),nn.SiLU()) for i in idx)
        self.attention=nn.MultiheadAttention(16,2,batch_first=True); self.norm=nn.LayerNorm(16)
        self.latent=nn.Sequential(nn.Linear(len(idx)*16,24),nn.SiLU(),nn.Linear(24,12),nn.Tanh())
        self.head=nn.Linear(12,1,bias=False); self.decode=nn.Linear(12,dim) if reconstruct else None
        self.offset=nn.Parameter(torch.tensor(np.log(rates/(1-rates)),dtype=torch.float32))

    def forward(self,x):
        views=torch.stack([m(x[:,i]) for m,i in zip(self.enc,self.idx)],dim=1)
        z=self.norm(views+self.attention(views,views,views,need_weights=False)[0]); z=self.latent(z.flatten(1))
        return self.head(z).squeeze(1),z

    @torch.inference_mode()
    def predict(self,x):
        batches=[self(a) for a in x.split(2048)]; logits=torch.cat([s for s,z in batches]); features=torch.cat([z for s,z in batches]);
        return (logits+self.offset.quantile(.5)).sigmoid().numpy(),features.numpy()


def train(x,y,g,idx,seed,reconstruct):
    torch.manual_seed(seed); rng=np.random.default_rng(seed)
    rates=np.bincount(g,weights=y)/np.bincount(g); m=MultiView(idx,x.shape[1],rates,reconstruct)
    opt=torch.optim.AdamW(m.parameters(),lr=.0015,weight_decay=.01); yt=tensor(y); gt=torch.tensor(g)
    for j in range(18):
        for ix in np.array_split(rng.permutation(len(x)),max(1,len(x)//1536)):
            t=x[ix]; mask=(torch.rand_like(t)<.15) if reconstruct else None
            score,emb=m(t.masked_fill(mask,0.) if reconstruct else t)
            loss=F.binary_cross_entropy_with_logits(score+m.offset[gt[ix]],yt[ix]);
            if reconstruct: loss+=.15*F.smooth_l1_loss(m.decode(emb)[mask],t[mask])
            opt.zero_grad(set_to_none=True); loss.backward(); opt.step()
    return m.eval()


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--out',required=True,type=Path); a=ap.parse_args(); a.out.mkdir(parents=True)
    torch.set_num_threads(2); torch.set_num_interop_threads(1)
    vp,fp=map(Path,['configs/v7.json','configs/frozen.json']); v7,fr=[json.loads(x.read_text()) for x in (vp,fp)]; rows=[]; runtime=[]; data=Path('datos')
    paths=[vp,fp,Path(__file__),data/'entrenamiento.csv',data/'diccionario.xlsx',Path('src/tadq/research/accel_repr.py')]
    (a.out/'manifest.json').write_text(json.dumps(dict(torch=torch.__version__,hashes={x.as_posix():sha(x) for x in paths},seed=fr['seed']),indent=2))
    frame,fields=load(data)
    for proto in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],proto):
            tic=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; g,_=pd.factorize(tr[DATE],sort=True); y=tr[Y].to_numpy(); yt=va[Y].to_numpy()
            d=fit_design(tr,fields,v7); aa,b=np.column_stack(matrix(d,tr)),np.column_stack(matrix(d,va)); beta,alpha=fit_shared(aa,y,g,c=v7['C'])
            z=b@beta; raw=expit(z+np.median(alpha)); w=quality(d,va,v7)['weight']; h=np.bincount(g,weights=y)/np.bincount(g)
            anchor=controlled_rate(h,np.array([expit(z+t).mean() for t in alpha]),w,.005,.12)
            ids,ref=train_test_split(np.arange(len(g)),stratify=g*2+y,test_size=.25,random_state=fr['seed']); d=fit_design(tr.iloc[ids],fields,v7)
            x,xt=[tensor(np.column_stack(matrix(d,v))) for v in (tr,va)]; k=len(d['nums']); index={}
            for n,c in enumerate(d['nums']): index.setdefault(family(c),[]).extend([n,n+k])
            index['other'].extend(range(2*k,xt.shape[1])); parts=list(partitions(len(va),20,fr['partition_seeds'])); result=[]
            key=dict(protocol=proto,month=month)
            for name,aux in [('attention_views',False),('attention_denoise',True)]:
                start=perf_counter(); model=train(x[ids],y[ids],g[ids],list(index.values()),fr['seed'],aux)
                _,r=model.predict(x[ref]); prob,t=model.predict(xt); estimate=dfm(reference_moments(r,y[ref],g[ref]),t)
                rate=estimate['rate'] if estimate['rate'] is not None else anchor
                for method,fam,p,rr in [(name,'Atención multivista micro',prob,anchor),(name+'_dfm','Atención multivista DFM',raw,anchor+w*(rate-anchor))]:
                    result.append(key|dict(method=method,family=fam,separation=estimate['separation'],**evaluate(yt,reconcile(p,rr,w),parts)))
                runtime.append(key|dict(method=name,kind='fit_evaluate',seconds=perf_counter()-start))
            rows.extend(result); runtime.append(key|dict(method='fold_total',kind='wall',seconds=perf_counter()-tic)); print(proto,month,round(runtime[-1]['seconds'],2),flush=True)
            pd.DataFrame(result).to_csv(a.out/f'{proto}-{month}.csv',index=False)
    pd.DataFrame(rows).to_csv(a.out/'fold_metrics.csv',index=False); pd.DataFrame(runtime).to_csv(a.out/'runtime.csv',index=False)


if __name__=='__main__': main()
