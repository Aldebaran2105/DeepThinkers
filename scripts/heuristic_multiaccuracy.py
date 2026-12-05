"""Out-of-time, sign-consistent financial multiaccuracy at the archived macro."""
from pathlib import Path
import json

from nonlinear_fe import pd, np, expit, sha, score, reconcile, threadpool_limits
from scipy.special import logit

ROOT=Path('experiments/heuristic_attack')
FOLDS=[('rolling','2025-06'),('rolling','2025-07'),('rolling','2025-08'),('embargo','2025-07'),('embargo','2025-08')]
COLS=['MTOUSO_TARJETA_RCC','SALCAP_TOT_RCC','MESES_PENDIENTES_MAX','NRO_MESES_ACTIVO_ENT_ULT60M','AVANCE_CUO_TOT']
ARM={'ebm':'ebm_cap','fe':'lgb_fixed_effects','blend':'blend50'}


def masks(x, p, cuts, pc):
    out={}
    for c in COLS:
        a=x[c].to_numpy()
        l,h=cuts[c]
        out.update({c+':missing':~np.isfinite(a),c+':low':a<=l,c+':high':a>h})
    card=x[COLS[0]].to_numpy()
    out['card_positive']=card>0; out['card_zero']=card==0
    for i in range(10):
        out[f'risk{i}']=np.searchsorted(pc,p,side='right')==i
    for c in COLS[1:]:
        out[c+':high_card']=out[c+':high']&out['card_positive']; out[c+':low_no_card']=out[c+':low']&out['card_zero']
    return out


def select(records):
    """Use only eligible OOT months. Stop if sign, size or signal gate fails."""
    if len(records)<2: return [],[]
    moves=[]; audits=[]; cur=[r[0].copy() for r in records]; used=set()
    for step in range(4):
        candidates=[]
        for key in records[0][2]:
            if key in used: continue
            values=[]; denom=[]; sizes=[]; dispersions=[]; raw=[]
            for p,(_,y,m) in zip(cur,records):
                ix=m[key]; n=int(ix.sum()); sizes.append(n)
                if n>=max(1500,.025*len(y)):
                    e=y-p; centered=e-e.mean(); values.append(float(centered[ix].mean())); raw.append(float(e[ix].mean()))
                    dispersions.append(float(centered[ix].std())); denom.append(float((p[ix]*(1-p[ix])).mean()))
            eligible=(len(values)==len(records) and min(map(abs,values))>=.004 and (min(values)>0 or max(values)<0))
            audits.append(dict(step=step,group=key,n=sizes,raw=raw,centered=values,sd=dispersions,eligible=eligible))
            if eligible: candidates.append((min(map(abs,values)),key,float(np.mean(values)),float(np.mean(denom))))
        if not candidates: break
        _,key,avg,d=max(candidates); used.add(key)
        delta=float(np.clip(.25*avg/(d+.05),-.08,.08)); moves.append((key,delta))
        cur=[reconcile(expit(logit(np.clip(p,1e-12,1-1e-12))+delta*m[key]),float(p0.mean()),1)
             for p,(p0,_,m) in zip(cur,records)]
    return moves,audits


def run():
    cache=ROOT/'oot'; manifest=json.loads((cache/'manifest.json').read_text()); assert all(sha(cache/r['file'])==r['sha256'] for r in manifest['folds'])
    assert sha(Path('datos/entrenamiento.csv'))==manifest['inputs']['datos/entrenamiento.csv']
    x=pd.read_csv('datos/entrenamiento.csv',usecols=COLS,keep_default_na=False,na_values=['','NA'])
    archive=pd.read_csv('experiments/last_optimization/run/paired.csv').set_index(['protocol','month','mode','seed','method']); rows=[]; logs=[]
    for protocol,month in FOLDS:
        spec=next(d for d in manifest['folds'] if d['file']==f'{protocol}-{month}.npz')
        elig=[m for proto,m in FOLDS if proto==protocol and m in spec['history']]
        a=np.load(cache/spec['file'],allow_pickle=False); pred={}
        for name,base in ARM.items():
            p=a[name]; rate=float(a['rate']); pred[base]=p
            moves=[]; audits=[]
            if len(elig)>=2 and a['quality']>0:
                # Cut points use strictly earlier rows, with no target-month data.
                hist=[np.load(cache/f'{protocol}-{m}.npz',allow_pickle=False) for m in elig]
                src=x.iloc[np.concatenate([s['row'] for s in hist])]; cuts={c:np.nanquantile(src[c],[.25,.75]) for c in COLS}
                pc=np.quantile(np.concatenate([s[name] for s in hist]),np.arange(1,10)/10)
                records=[(s[name],s['y'],masks(x.iloc[s['row']],s[name],cuts,pc)) for s in hist]
                moves,audits=select(records)
                m=masks(x.iloc[a['row']],p,cuts,pc)
                if moves: p=reconcile(expit(logit(np.clip(p,1e-12,1-1e-12))+sum(v*m[k] for k,v in moves)),rate,1)
                for s in hist: s.close()
            assert abs(p.mean()-rate)<1e-11
            pred[base+'+multi']=p; logs.append(dict(protocol=protocol,month=month,model=base,eligible=elig,moves=moves,groups=audits))
        rr,_=score(a['y'],pred,20,range(81927,82055)); a.close()
        d=pd.DataFrame(rr).assign(protocol=protocol,month=month); keys=list(archive.index.names)
        base=d[d.method.isin(ARM.values())].set_index(keys); cols=['mae14','mae20','predicted_total','actual_total']; np.testing.assert_allclose(base[cols],archive.loc[base.index,cols],atol=1e-11,rtol=0)
        rows.append(d)
    d=pd.concat(rows); d['base']=d.method.str.replace('+multi','',regex=False)
    b=d[d.method.eq(d.base)].set_index(['protocol','month','mode','seed','base']); d=d.join(b.mae14.rename('base14'),on=b.index.names); d['delta14']=d.mae14-d.base14
    dest=ROOT/'a'; dest.mkdir(); d.to_csv(dest/'paired.csv',index=False)
    z=d.groupby(['protocol','month','mode','method'])[['mae14','delta14']].mean().reset_index(); z.to_csv(dest/'folds.csv',index=False)
    z=pd.concat([z.assign(block=z.protocol),z.query("protocol=='rolling' and month!='2025-07'").assign(block='normal')]); z.groupby(['block','mode','method'])[['mae14','delta14']].mean().to_csv(dest/'summary.csv')
    (dest/'audit.json').write_text(json.dumps(logs,indent=2)); print(z.query("mode=='operational' and method.str.endswith('+multi')").groupby(['block','method']).delta14.mean().to_string())


if __name__=='__main__':
    with threadpool_limits(limits=1): run()
