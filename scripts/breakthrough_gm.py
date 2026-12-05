"""Compact GMNet: full covariance, multiple spaces, CKA and a matched diagonal control."""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit
sys.path.append(str(Path('artifacts/acceleration/deps-torch').resolve()))
import torch
from torch import nn

import max_direct as md
from run_v8 import evaluate


class GM(nn.Module):
    def __init__(self,d,full):
        super().__init__(); self.full=full; self.m=3 if full else 1; self.k=12 if full else 36; self.d=4
        self.encoder=nn.Sequential(nn.Linear(d,32),nn.LeakyReLU(),nn.Linear(32,self.m*self.d),nn.Sigmoid())
        self.centers=nn.Parameter(torch.rand(self.m,self.k,self.d)); self.log_diag=nn.Parameter(torch.full((self.m,self.k,self.d),-1.55))
        self.lower=nn.Parameter(torch.zeros(self.m,self.k,self.d,self.d)); self.norm=nn.BatchNorm1d(36)
        self.head=nn.Sequential(nn.Linear(36,16),nn.LeakyReLU(),nn.Linear(16,1),nn.Sigmoid())

    def features(self,x):
        z=self.encoder(x).reshape(-1,self.m,self.d)
        diag=self.log_diag.clamp(-3.5,1); L=torch.diag_embed(diag.exp())
        if self.full: L=L+torch.tril(self.lower,-1)*.15
        delta=(z[:,:,None,:]-self.centers[None]).permute(1,2,3,0)
        sol=torch.linalg.solve_triangular(L,delta,upper=False)
        ll=-.5*sol.square().sum(2)-diag.sum(-1)[...,None]-.5*self.d*np.log(2*np.pi)
        return self.norm(ll.clamp(-60,12).exp().permute(2,0,1).reshape(len(x),36)),z

    def forward(self,x,penalty=False):
        b,n,d=x.shape; feat,z=self.features(x.reshape(-1,d)); p=self.head(feat.reshape(b,n,-1).mean(1)).flatten()
        if not penalty or not self.full: return p,0.
        z=z[:512]-z[:512].mean(0); mats=z.transpose(0,1)
        reg=[]
        for i in range(self.m):
            for j in range(i):
                u,v=mats[i],mats[j]
                reg.append((u.T@v).square().sum()/((u.T@u).norm()*(v.T@v).norm()).clamp_min(1e-8))
        return p,torch.stack(reg).mean()


def run(out):
    torch.set_num_threads(2); torch.use_deterministic_algorithms(True)
    md.CONFIG.update(bag=160,batch=12)
    steps=420; frame,fields=md.load(Path('datos')); v7,fr=[json.loads(Path(p).read_text()) for p in ('configs/v7.json','configs/frozen.json')]; rows=[]; aux=[]
    for protocol in ('rolling','embargo'):
        for month,i,j in md.splits(frame[md.DATE],protocol):
            tick=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; y=tr[md.Y].to_numpy(); truth=va[md.Y].to_numpy(); seed=fr['seed']
            d=md.fit_design(tr,fields,v7); x,z=[np.column_stack(md.matrix(d,f)) for f in (tr,va.drop(columns=md.Y))]; g=pd.factorize(tr[md.DATE])[0]
            beta,alpha=md.fit_shared(x,y,g,c=v7['C']); pcc=expit(z@beta+np.median(alpha)); hist=np.median([y[g==m].mean() for m in np.unique(g)])
            rng=np.random.default_rng(seed+1); grouped=[tuple(rng.permutation(np.flatnonzero((g==m)&(y==c))) for c in (0,1)) for m in np.unique(g)]
            held=[tuple(a[:len(a)//5] for a in cell) for cell in grouped]; pools=[tuple(a[len(a)//5:] for a in cell) for cell in grouped]
            controls=md.app(rng,held,256); parts=list(md.partitions(len(truth),20,fr['partition_seeds'])); key=dict(protocol=protocol,month=month)
            x,z=[torch.from_numpy(a.astype('float32')) for a in (x,z)]
            rows.append(key|dict(method='historical',**evaluate(truth,md.reconcile(pcc,hist,1),parts)))
            for name,full,mix in [('diagonal',False,False),('full_cka',True,False),('full_cka_mix',True,True)]:
                torch.manual_seed(seed); rng=np.random.default_rng(seed); model=GM(x.shape[-1],full); opt=torch.optim.AdamW(model.parameters(),lr=.002)
                for k in range(steps):
                    a,r=md.app(rng,pools,md.CONFIG['batch']); bag=x[a]
                    if mix and k%2==0:
                        b,s=md.app(rng,pools,md.CONFIG['batch']); alpha=rng.beta(1,1,size=len(a)); cut=np.rint(alpha*a.shape[1]).astype(int)
                        # Row union, not interpolating financial rows; recompute true prevalence from sampled classes.
                        m1=np.arange(a.shape[1])<cut[:,None]; bag=torch.where(torch.as_tensor(m1[...,None]),bag,x[b]); r=(np.where(m1,y[a],y[b])).mean(1)
                    p,cka=model(bag,True); loss=nn.functional.l1_loss(p,torch.tensor(r,dtype=p.dtype))+.01*cka
                    opt.zero_grad(); loss.backward(); opt.step()
                model.eval()
                with torch.no_grad():
                    a,r=controls; ctl=np.concatenate([model(x[batch])[0].numpy() for batch in np.array_split(a,16)])
                    feat=torch.cat([model.features(batch)[0] for batch in z.split(2048)]); rate=float(model.head(feat.mean(0)))
                    check=z[:160]; torch.testing.assert_close(model(check[None])[0],model(check.flip(0)[None])[0])
                rows.append(key|dict(method=name,**evaluate(truth,md.reconcile(pcc,rate,1),parts)))
                aux.append(key|dict(method=name,control_mae=float(abs(r-ctl).mean()),rate=rate))
            for n,a in [('folds',rows),('controls',aux)]: pd.DataFrame(a).to_csv(out/(n+'.csv'),index=False)
            print(protocol,month,round(perf_counter()-tick,1),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True);run(a.out)
