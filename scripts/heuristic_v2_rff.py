"""Calibrate actual frozen RFF moment projections on source-only APP bags."""
from pathlib import Path
import json
from nonlinear_fe import CONFIGS, DATA, DATE, Y, load, np, pd, reconcile, sha, splits, expit, threadpool_limits
from ensfinal_independent import fit, infer
from tadq.research.v7 import matrix, controlled_rate
from tadq.evaluation import partitions, aggregate, round_counts
from sklearn.isotonic import IsotonicRegression

ROOT=Path('experiments/heuristic_v2/b')
OOT=Path('experiments/heuristic_attack/oot')


def l1(x,y):
    order=np.argsort(x,kind='stable'); x=x[order]; y=y[order]; u, first = np.unique(x,return_index=True)
    blocks=[]
    for j,k in enumerate(first):
        v=y[k:first[j+1] if j+1<len(first) else len(y)]
        blocks.append((j,j,v,float(np.median(v))))
        while len(blocks)>1 and blocks[-2][3]>blocks[-1][3]:
            a,b=blocks[-2:]; z=np.r_[a[2],b[2]]; blocks[-2:]=[(a[0],b[1],z,float(np.median(z))) ]
    m=np.empty(len(u))
    for i,j,_,a in blocks: m[i:j+1]=a
    return lambda z: np.interp(z,u,m)


def run():
    ROOT.mkdir(parents=True,exist_ok=False)
    screen,v7,fr,views,ebm,_=[json.loads(p.read_text()) for p in CONFIGS]
    manifest=json.loads((OOT/'manifest.json').read_text()); assert sha(DATA/'entrenamiento.csv')==manifest['inputs']['datos/entrenamiento.csv']
    f,fields=load(DATA); mo=f[DATE].dt.strftime('%Y-%m'); assert set(mo)=={'2025-05','2025-06','2025-07','2025-08'}
    grid=[(p,m,tr,te) for p in ('rolling','embargo') for m,tr,te in splits(f[DATE],p)]; assert len(grid)==5
    rows=[]; rates=[]; bags=[]
    for hist in dict.fromkeys(tuple(sorted(set(mo[tr]))) for _,_,tr,_ in grid):
        jobs=[j for j in grid if tuple(sorted(set(mo[j[2]])))==hist]; tr=jobs[0][2]; src=f.loc[tr]; yy=src[Y].to_numpy(); mm=mo[tr].to_numpy(); rng=np.random.default_rng(1729)
        # Disjoint reference and APP rows within each source×label. Official-style full
        # source references are separately replayed at each outer destination.
        select=np.ones(len(src),bool); pools={}
        for m in hist:
            for c in (0,1):
                ix=rng.permutation(np.flatnonzero((mm==m)&(yy==c))); reserve=ix[:len(ix)//4]; select[reserve]=False; pools[m,c]=reserve
        b=fit(src.iloc[select],fields,v7,views['views'],ebm,fr['seed'],with_ebm=False)
        full=fit(src,fields,v7,views['views'],ebm,fr['seed'],with_ebm=False)
        x=np.column_stack(matrix(b['d'],src)); z=x@b['beta']; transport=expit(z[:,None]+b['alpha']); mu=b['mu']; diff=mu[:,1]-mu[:,0]; den=(diff*diff).sum(1); assert (den>0).all()
        t=np.zeros((len(src),len(mu))); const=(mu[:,0]*diff).sum(1)/den
        for j,(_,ix,mapper) in enumerate(b['mappers']):t+=mapper.transform(x[:,ix])@((diff[:,j*32:(j+1)*32]/den[:,None]).T)
        prior=b['n'][:,1]/b['n'].sum(1); cards=src.MTOUSO_TARJETA_RCC.gt(0).to_numpy()
        def bag(m,r,n,odds):
            i=[]; k=int(round(r*n))
            for c,count in [(0,n-k),(1,k)]:
                pool=pools[m,c]; w=np.where(cards[pool],odds,1.); i.extend(rng.choice(pool,count,p=w/w.sum()))
            raw=t[i].mean(0)-const; med=np.median(np.clip(raw,0,1)); anchor=controlled_rate(prior,transport[i].mean(0),1,.005,.12)
            return (np.median(raw),med,anchor+np.clip(screen['weight']*(med-anchor),-screen['cap'],screen['cap']),np.ptp(raw),k/n)
        app=np.array([bag(m,r,n,1.) for m in hist for n in (1200,3500) for r in np.linspace(.08,.42,35) for _ in range(4)])
        stress=np.array([bag(m,r,n,odds) for m in hist for n in (1200,3500) for r in np.linspace(.08,.42,18) for odds in (.5,1.,2.)])
        cal={}
        for j,k in enumerate(('raw','median','cap')):
            a=app[:,j]; y=app[:,4]; lo,hi=a.min(),a.max()
            iso=IsotonicRegression(out_of_bounds='clip').fit(a,y); lad=l1(a,y)
            bias=float(np.median(y-a)); gap=float(np.quantile(app[:,3],.9))
            for tag,fn in [('l2',iso.predict),('l1',lad),('robust',lambda q:q+bias),('gap_l1',lad)]:
                def shrink(q,d,fn=fn,lo=lo,hi=hi,tag=tag,gap=gap):
                    q=np.asarray(q); fit=fn(np.atleast_1d(q)).reshape(q.shape)
                    return np.where((q>=lo)&(q<=hi)&((d<=gap+1e-12) if tag=='gap_l1' else True),q+.5*(fit-q),q)
                cal[k,tag]=shrink
                for regime,arr in [('app',app),('stress_joint',stress)]:
                    bags.append(dict(history='+'.join(hist),input=k,variant=tag,regime=regime,unique=len(np.unique(a)),
                        base_mae=np.mean(abs(arr[:,j]-arr[:,4])),mae=np.mean(abs(shrink(arr[:,j],arr[:,3])-arr[:,4]))))
        for proto,month,_,te in jobs:
            _,d=infer(full,f.loc[te,list(fields)],screen)
            path=OOT/f'{proto}-{month}.npz'; assert sha(path)==next(r['sha256'] for r in manifest['folds'] if r['file']==path.name)
            with np.load(path,allow_pickle=False) as zz: p=zz['blend']; truth=zz['y']; macro=float(zz['rate'])
            a=d['anchor']; guard=d['quality']; raw=np.median(d.get('raw_rates',[a])); med=np.median(d.get('rates',[a])); gap=np.ptp(d.get('raw_rates',[a]))
            cap=lambda r:a+guard*np.clip(screen['weight']*(r-a),-screen['cap'],screen['cap'])
            assert abs(cap(med)-macro)<1e-11
            pred={'blend50':p}; base_inputs=dict(raw=raw,median=med,cap=macro)
            for (name,tag),fn in cal.items():
                estimate=float(fn(base_inputs[name],gap))
                rate=(np.clip(estimate,a-guard*screen['cap'],a+guard*screen['cap']) if name=='cap' else cap(np.clip(estimate,0,1))) if guard else macro
                pred[name+'_'+tag]=reconcile(p,float(rate),1)
                rates.append(dict(protocol=proto,month=month,input=name,variant=tag,raw_input=base_inputs[name],corrected=estimate,fallback=estimate==base_inputs[name],rate=rate,baseline=macro,signed_pp=100*(rate-truth.mean())))
            for seed,lot,o in partitions(len(p),20,range(81927,82055)):
                n=np.bincount(lot,minlength=20); y=aggregate(truth,lot,20)
                for k,v in pred.items():
                    e=np.abs(round_counts(aggregate(v,lot,20),n)-y); rows.append(dict(protocol=proto,month=month,seed=seed,method=k,mae14=e[o[:14]].mean(),mae20=e.mean()))
            print(proto,month,'raw',raw,'capped',macro,flush=True)
    r=pd.DataFrame(rows); keys=['protocol','month','seed']; ref=r.query("method=='blend50'").set_index(keys)
    old=pd.read_csv('experiments/last_optimization/run/paired.csv').query("method=='blend50' and mode=='operational'").set_index(keys)
    np.testing.assert_allclose(ref[['mae14','mae20']],old.loc[ref.index,['mae14','mae20']],atol=1e-11,rtol=0)
    r=r.join(ref.mae14.rename('base'),on=keys); r['delta']=r.mae14-r.base
    r.to_csv(ROOT/'paired.csv',index=False); pd.DataFrame(rates).to_csv(ROOT/'rates.csv',index=False); pd.DataFrame(bags).to_csv(ROOT/'bag_summary.csv',index=False)
    s=pd.concat([r.assign(block=r.protocol),r.query("protocol=='rolling' and month!='2025-07'").assign(block='normal')]); s=s.groupby(['block','method'])[['mae14','delta']].mean(); s.to_csv(ROOT/'summary.csv'); print(s.round(5))
    paths=[Path(__file__),OOT/'manifest.json',*CONFIGS,*ROOT.glob('*.csv')]; (ROOT/'manifest.json').write_text(json.dumps({p.as_posix():sha(p) for p in paths},indent=2))


if __name__=='__main__':
    with threadpool_limits(limits=2):run()
