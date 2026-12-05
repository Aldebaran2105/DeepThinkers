"""Postprocess verified historical probabilities; no model training or official data."""
import argparse
from pathlib import Path
import json
import numpy as np
import pandas as pd
from tadq.data import sha
from tadq.evaluation import partitions, round_counts

ROOT=Path('experiments/heuristic_attack/oot')
GRID=np.arange(21)/20
SEEDS=range(81927,82055)


def collect(profiles):
    m=json.loads((ROOT/'manifest.json').read_text()); x=Path('datos/entrenamiento.csv')
    assert sha(x)==m['inputs'][x.as_posix()]
    if profiles: card=pd.read_csv(x,usecols=['MTOUSO_TARJETA_RCC'],keep_default_na=False,na_values=['NA','']).iloc[:,0].to_numpy()
    out={}
    for f in m['folds']:
        path=ROOT/f['file']; assert sha(path)==f['sha256']; proto, month=path.stem.split('-',1)
        with np.load(path,allow_pickle=False) as z:
            p,q,base,y,row=[z[k] for k in ('ebm','fe','blend','y','row')]
            np.testing.assert_allclose((p+q)*.5,base,atol=1e-14,rtol=0)
            d=q-p; assert abs(d.mean())<1e-12
            if profiles:
                c=card[row]; groups=np.where(np.isnan(c),2,(c>0).astype(int)); groupdiff=[d*(groups==j) for j in range(3)]; groupdiff=[a-a.mean() for a in groupdiff]
            buf=[]
            for seed,lots,order in partitions(len(y),20,SEEDS):
                agg=lambda w:np.bincount(lots,weights=w,minlength=20)
                size=np.bincount(lots,minlength=20); b=agg(base); yy=agg(y)
                g=np.stack([agg(a) for a in groupdiff]) if profiles else None
                buf.append((seed,b,agg(d),g,yy,size,order[:14]))
        out[proto,month]=(f['history'],buf)
    assert len(out)==5
    return out


def obj(rows,w,center=False,group=False):
    err=[]
    for _,b,d,g,y,n,o in rows:
        x=b+((w-.5)@g if group else (w-.5)*d)
        if center: loss=np.abs((x-y)-(x-y).sum()*n/n.sum())
        else: loss=np.abs(round_counts(x,n)-y)
        err.append(loss[o].mean())
    return np.mean(err)


def learn(refs,mode):
    center=mode=='centered'; group=mode=='profile'; size=3 if group else 1
    if not refs:return np.full(3,.5) if group else .5
    def cost(w,ref): return obj(ref,w,center,group)+.20*np.sum((w-.5)**2)
    if mode=='domain':
        return np.mean([min(GRID,key=lambda w:(cost(w,r),abs(w-.5))) for r in refs])
    if group:
        w=np.full(size,.5); r=sum(refs,[])
        # One deterministic coordinate pass; shrink financial groups toward the 50/50 rule.
        for j in range(size):
            candidates=[w.copy() for _ in range(11)]
            for z,t in zip(candidates,GRID[::2]):z[j]=t
            w=min(candidates,key=lambda z:(cost(z,r),sum((z-.5)**2)))
        return w
    return min(GRID,key=lambda w:(np.mean([cost(w,r) for r in refs]),abs(w-.5)))


def evaluate(line,out):
    out.mkdir(parents=True,exist_ok=False); data=collect(line=='a'); rows=[]; learned=[]
    for (proto,month),(history,buf) in data.items():
        refs=[r for (p,m),(_,r) in data.items() if p==proto and m in history]
        if line=='a':
            ws={mode:learn(refs,mode) for mode in ('global','centered','domain','profile')}; learned.append(dict(protocol=proto,month=month,eligible=len(refs),weights={k:np.asarray(v).tolist() for k,v in ws.items()}))
        else:
            # Remove the inherited macro error; never learn a global demand shift from a lot residual.
            residual=[(y-b)-(y-b).sum()*n/n.sum() for r in refs for _,b,_,_,y,n,_ in r]
            empirical=float(np.median(residual)) if residual else 0.
            learned.append(dict(protocol=proto,month=month,eligible=len(refs),centered_median=empirical))
        for seed,b,d,g,y,n,o in buf:
            bank={'blend50':round_counts(b,n)}
            if line=='a':
                for k,w in ws.items(): bank[k]=round_counts(b+((w-.5)@g if k=='profile' else (w-.5)*d),n)
                assert len({int(z.sum()) for z in bank.values()})==1
            else:
                bank['independent']=np.clip(np.rint(b),0,n)
                bank['empirical']=np.clip(np.rint(b+empirical),0,n) if refs else bank['blend50']
            for k,z in bank.items():
                e=np.abs(z-y); rows.append(dict(protocol=proto,month=month,seed=seed,method=k,mae14=e[o].mean(),mae20=e.mean(),signed_total=int((z-y).sum())))
    d=pd.DataFrame(rows); keys=['protocol','month','seed']; ref=d.query("method=='blend50'").set_index(keys)
    archive=pd.read_csv('experiments/last_optimization/run/paired.csv').query("method=='blend50' and mode=='operational'").set_index(keys)
    np.testing.assert_allclose(ref[['mae14','mae20']],archive.loc[ref.index,['mae14','mae20']],atol=1e-11,rtol=0)
    d=d.join(ref.mae14.rename('base'),on=keys); d['delta']=d.mae14-d.base; d['win']=d.delta<0; d['loss']=d.delta>0
    d.to_csv(out/'paired.csv',index=False); (out/'weights.json').write_text(json.dumps(learned,indent=2))
    f=d.groupby(keys[:2]+['method'])[['mae14','mae20','signed_total','delta','win','loss']].mean().reset_index(); f.to_csv(out/'folds.csv',index=False)
    s=pd.concat([f.assign(block=f.protocol),f.query("protocol=='rolling' and month!='2025-07'").assign(block='normal')]); s=s.groupby(['block','method'])[['mae14','delta','win','loss']].mean(); s.to_csv(out/'summary.csv'); print(s.round(6))


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('line',choices=['a','c']); a=p.parse_args(); evaluate(a.line,Path('experiments/heuristic_v2')/a.line)
