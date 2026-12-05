"""Historical paired screening; official inference is deliberately absent."""
import argparse
from itertools import combinations
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.linalg import solve
from scipy.optimize import brentq, minimize, minimize_scalar
from scipy.special import expit

import max_segment as m
from breakthrough import consensus, stable_segments, views_fit
from tadq.delivery import fit_v6, scores
from tadq.research.v7 import fit_models, infer as infer7
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits

CFG=Path('configs/final_predictive_attack/research.json')
CONTROLS=('ebm_cap','v7','v6')
POOL=(*CONTROLS,'seg_cap','seg_hetero','rev_tempered','rev_blend','confirmed')


def normalized_direction(A,d):
    z=solve(A,d,assume_a='pos'); return z/(z@d)


def moment_directions(cov,d,drifts,reg,lam):
    D=len(d); scale=max(np.trace(cov)/D,1e-10); A=cov+reg*scale*np.eye(D)
    diag=np.diag(np.diag(A)); out={'gls':normalized_direction(A,d),'diag':normalized_direction(diag,d)}
    if not len(drifts):return out|{'ellipsoid':out['diag'],'worst':out['diag']}
    # Match drift shape to sampling scale; lambda is a stress parameter, not estimated temporal covariance.
    H=np.asarray(drifts); H=H*np.sqrt(np.trace(diag)/max(np.sum(H*H)/len(H),1e-12))
    out['ellipsoid']=normalized_direction(diag+lam*(H.T@H)/len(H),d)
    invd=solve(diag,d,assume_a='pos'); invh=solve(diag,H.T,assume_a='pos'); G=H@invh; a=H@invd
    def obj(p):
        # For a simplex mixture of directional penalties, minimize d' A(p)^-1 d (maximizes constrained minimum).
        L=np.sqrt(np.maximum(lam*p,0)); b=L*a
        z=solve(np.eye(len(H))+(L[:,None]*G)*L,b,assume_a='pos'); x=invd-invh@(L*z)
        return d@x,-lam*(H@x)**2
    p0=np.full(len(H),1/len(H))
    r=minimize(obj,p0,jac=True,method='SLSQP',bounds=[(0,1)]*len(H),constraints=[{'type':'eq','fun':lambda p:p.sum()-1,'jac':lambda p:np.ones_like(p)}],options={'ftol':1e-10})
    out['worst']=normalized_direction(diag+lam*H.T@np.diag(r.x if r.success else p0)@H,d)
    return out


def elsa(s0,s1,st,rho):
    pi=(len(s0)+len(s1))/(len(s0)+len(s1)+len(st))
    def f(r):
        a,b=(1-r)/(1-rho),r/rho
        def h(s):return (2*s-1)/((a*a*(1-s)+b*b*s)/pi+(a*(1-s)+b*s)/(1-pi))
        return (1-r)*h(s0).mean()+r*h(s1).mean()-h(st).mean()
    lo,hi=.001,.999
    if f(lo)*f(hi)<=0:return brentq(f,lo,hi)
    return float(minimize_scalar(lambda r:f(r)**2,bounds=(lo,hi),method='bounded').x)


def score_rates(s0,s1,st,rho):
    gap=(s1>=.5).mean()-(s0>=.5).mean()
    softgap=s1.mean()-s0.mean()
    bb=np.clip(((st>=.5).mean()-(s0>=.5).mean())/gap,0,1) if abs(gap)>.015 else rho
    soft=np.clip((st.mean()-s0.mean())/softgap,0,1) if abs(softgap)>.015 else rho
    ml=minimize_scalar(lambda r:-np.log((1-r)*(1-st)/(1-rho)+r*st/rho).mean(),bounds=(.001,.999),method='bounded').x
    return bb,soft,ml,elsa(s0,s1,st,rho)


def fit_moments(x,y,month,g,rf,cfg):
    # Use at most 40 moments (eight per view) to keep covariance estimation tractable.
    z=rf(x); bank={}
    for k in (-1,0,1,2,3,4):
        block=g==k if k>=0 else np.ones(len(g),bool); source=[]
        for mo in np.unique(month):
            samples=[z[block&(month==mo)&(y==c)] for c in (0,1)]
            if min(map(len,samples))<250:continue
            centers=np.array([a.mean(0) for a in samples]); cov=sum(np.cov(a,rowvar=False) for a in samples)/2
            source.append((centers,cov))
        for j,(u,V) in enumerate(source):
            d=u[1]-u[0]
            if np.linalg.norm(d)<.035:continue
            drift=[a-u[c] for q,(mus,_) in enumerate(source) if q!=j for c,a in enumerate(mus)]
            dirs=moment_directions(V,d,drift,cfg['moment_regularization'],cfg['drift_multiplier'])
            bank.setdefault(k,[]).append((u[0],dirs))
        if len(source)>1:
            u=np.median([a for a,_ in source],axis=0); d=u[1]-u[0]
            if np.linalg.norm(d)>=.035:bank.setdefault(k,[]).append((u[0],{'class_median':d/(d@d)}))
    return bank


def panel(y,bank,seeds):
    vectors={k:[] for k in bank}; res={k:[] for k in bank}
    for _,lot,order in partitions(len(y),20,seeds):
        truth=aggregate(y,lot,20); sizes=np.bincount(lot,minlength=20)
        for k,p in bank.items():
            e=(round_counts(aggregate(p,lot,20),sizes)-truth)[order[:14]]
            vectors[k].append(abs(e).mean());res[k].append(e-e.mean())
    return {k:np.array(a) for k,a in vectors.items()},res


def run(out):
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    cfg=json.loads(CFG.read_text()); old=json.loads(m.CFG.read_text()); screen,v7,fr,views,ebm=[json.loads(p.read_text()) for p in m.CONFIGS]
    rev=json.loads(m.REV_CFG.read_text()); rep=json.loads(m.RESEARCH.read_text()); v6=json.loads(Path('configs/t002.json').read_text()); frame,fields=m.load(m.DATA)
    rows=[];port=[];audit=[]
    seeds=range(cfg['seed_start'],cfg['seed_start']+cfg['partitions'])
    for proto in ('rolling','embargo'):
        for month,i,j in splits(frame[m.DATE],proto):
            key=dict(protocol=proto,month=month);tr,va=frame.loc[i],frame.loc[j];f=va.drop(columns=m.Y); y=tr[m.Y].to_numpy(); yt=va[m.Y].to_numpy(); seed=fr['seed']
            b=m.fit(tr,fields,v7,views['views'],ebm,seed); ref=m.train_refs(tr,fields,b,views,seed,old); cut,clf,refs,_=ref
            old6=fit_v6(tr,fields,v6); old7=fit_models(tr,fields,v7); vi=views_fit(ref,.1)
            x=np.column_stack(m.matrix(b['d'],tr)); ix=[b['d']['nums'].index(c) for c in rep['latent_fields']]
            joint=ix,[m.gmm(x[y==c][:,ix],rev['seeds'][0],rev['components'],rev['max_rows']) for c in (0,1)]
            rf=lambda x:np.column_stack([r.transform(x[:,p])[:,:8] for _,p,r in b['mappers']])
            tm=tr[m.DATE].to_numpy(); moments=fit_moments(x,y,tm,m.groups(tr,cut),rf,cfg)
            def predict(X,extended=True):
                arms,g,_=m.predict(b,X,ref,screen,old,joint); p=arms['ebm_cap']; base=p.mean(); _,q=m.infer(b,X,screen); w=q['quality']; anc=q['anchor']
                stable=stable_segments(b,X,g,p,vi,screen,w) if w else p
                out={k:arms[k] for k in POOL if k in arms and k!='v7'}
                out.update(v7=infer7(old7,X,'v7_full')[0],v6=scores(old6,X,'v6'),confirmed=reconcile(stable,float(base+.5*consensus(stable.mean()-base,arms['rev_tempered'].mean()-base)),1))
                if not extended:return out
                xx=np.column_stack(m.matrix(b['d'],X)); z=rf(xx); ss=clf.decision_function(xx)
                for scope in ('global','seg'):
                    pred={}; er={}
                    for k in ([-1] if scope=='global' else np.unique(g)):
                        use=np.ones(len(g),bool) if k==-1 else g==k; tt=z[use].mean(0); a=p[use].mean(); pp={}; rr=[]
                        for u,W in moments.get(k,[]):
                            for name,v in W.items():pp.setdefault(name,[]).append(np.clip(v@(tt-u),0,1))
                        for (_,gg),(_,cal,_,_,rho) in refs.items():
                            if gg!=k or not w or use.sum()<500:continue
                            n0,n1=map(len,cal); rho=n1/(n0+n1)
                            ab=reconcile(expit(np.r_[cal[0],cal[1]]),rho,1); offset=np.median(m.logit(ab)-np.r_[cal[0],cal[1]])
                            rr.append(score_rates(ab[:n0],ab[n0:],expit(ss[use]+offset),rho))
                        for name in ('gls','diag','ellipsoid','worst','class_median'):
                            v=np.median(pp[name]) if name in pp else a
                            pred.setdefault(name,p.copy())[use]=reconcile(p[use],a+w*np.clip(.25*(v-a),-.003,.003),1)
                        vals=np.median(rr,axis=0) if rr else np.full(4,a)
                        for name,v in zip(('bbse','soft_bbse','mlls','elsa'),vals):
                            er.setdefault(name,p.copy())[use]=reconcile(p[use],float(np.clip(a+w*(v-a),.001,.999)),1)
                            er.setdefault(name+'_cap',p.copy())[use]=reconcile(p[use],a+w*np.clip(.25*(v-a),-.003,.003),1)
                        if scope=='global' and rr:
                            vv=np.array(rr)[:,3]; er['elsa_robust_cap']=reconcile(p,a+w*np.clip(.25*(np.median(vv)-a),-.003,.003)/(1+np.ptp(vv)/.10),1)
                        elif scope=='global':er['elsa_robust_cap']=p.copy()
                    out.update({scope+'_'+n:q for n,q in (pred|er).items()})
                return out
            pred=predict(f); cases=[('observed',yt,pred)]
            if proto=='rolling':
                for n,fx,yx,_,_ in m.stress_cases(va,yt,pred['v7'],fields,seed):
                    if n in ('low_demand','shock_intercept','top_shock','mask6_exact','mcar10'):cases.append((n,yx,pred if n in ('low_demand','shock_intercept','top_shock') else predict(fx.drop(columns=m.Y))))
                for feature,top in [('score',pred['v7']>=np.quantile(pred['v7'],.7)),('card',f.MTOUSO_TARJETA_RCC.gt(0).to_numpy())]:
                    for r in cfg['composition_weights']:
                        prob=np.where(top,r,1.); ix=np.random.default_rng(seed).choice(len(f),len(f),replace=True,p=prob/prob.sum()); name=f'{feature}_{r:g}'
                        fg=f.iloc[ix]; pp=predict(fg,extended=False); zz=yt[ix]; cases.append((name,zz,pp));
                        for k in CONTROLS:
                            audit.append(key|dict(scenario=name,method=k,truth=zz.mean(),rate=pp[k].mean(),selected_share=top[ix].mean(),original_share=top.mean(),card_share=fg.MTOUSO_TARJETA_RCC.gt(0).mean(),unique_share=len(np.unique(ix))/len(ix)))
            for n,truth,arms in cases:
                parts=list(partitions(len(truth),20,fr['partition_seeds'])); vs,res=panel(truth,arms,seeds)
                for k,p in arms.items():
                    q=vs[k]; mae=(m.evaluate(truth,p,parts)['mae'] if n=='observed' else np.mean([abs(aggregate(p-truth,l,20)).mean() for _,l,_ in parts]))
                    rows.append(key|dict(method=k,scenario=n,mae=mae,rate=p.mean(),actual=truth.mean(),signed_pp=100*(p-truth).mean(),mae14=q.mean(),lt15=(q<15).mean(),
                                         corr_centered=np.corrcoef(np.ravel(res[k]),np.ravel(res['ebm_cap']))[0,1]))
                base=np.min([vs[k] for k in CONTROLS],axis=0)
                for trio in combinations(POOL,3):
                    z=np.min([vs[k] for k in trio],axis=0); diff=z-base
                    port.append(key|dict(scenario=n,trio='+'.join(trio),mae14=z.mean(),delta=diff.mean(),win=(diff<0).mean(),loss=(diff>0).mean()))
            for n,a in [('folds',rows),('portfolios',port),('composition',audit)]:pd.DataFrame(a).to_csv(out/(n+'.csv'),index=False)
            print(proto,month,flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True);run(a.out)
