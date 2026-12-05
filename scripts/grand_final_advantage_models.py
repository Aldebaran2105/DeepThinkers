"""Retrospective joint density, structural features and aggregate audits."""
import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from scipy.special import expit, logit, logsumexp, softmax
from scipy.stats import spearmanr, t
from sklearn.linear_model import LogisticRegression
from sklearn.mixture import GaussianMixture

from grand_final_research import DATA, CONFIGS, RESEARCH, load, fit, infer, matrix, profile, generalization
from run_v8 import evaluate
from tadq.data import DATE, Y
from tadq.evaluation import partitions, reconcile, splits

CFG = Path('configs/grand_final/advantage_v2.json')
GRID = np.linspace(0,1,201)
FIELDS = ('MESES_PENDIENTES_MAX','AVANCE_CUO_TOT','NRO_DESEMBOLSOS_ENT_ULT60M','SOW_ENT','SALCAP_TOT_RCC','MTOUSO_TARJETA_RCC','NROENT_USO_TARJ_RCC')


def responsibilities(logp, rate):
    rate = float(np.clip(rate, 1e-12, 1-1e-12))
    return expit(logp[:,1]-logp[:,0]+logit(rate))


def marginal_nll(logp):
    return np.array([-np.logaddexp(logp[:,0]+np.log1p(-r), logp[:,1]+np.log(r)).mean()
                     for r in GRID[1:-1]])


def controls():
    f = np.array([[.72,.18,.10],[.12,.28,.60]])
    for r in (.12,.24,.31):
        obs = (1-r)*f[0]+r*f[1]
        p = profile(obs,f,GRID,0)
        assert np.isclose(GRID[p.argmin()],r)
        assert np.isclose(obs @ responsibilities(np.log(f.T),r),r)
        # Same X, different actual Y; the observational profiles must be identical.
        yield dict(case='label_shift', actual=r, identified=GRID[p.argmin()])
        yield dict(case='identical_x_changed_y', actual=r+.10, identified=GRID[p.argmin()])


def gmm(x, seed, k, limit):
    ix = np.random.default_rng(seed).choice(len(x),min(len(x),limit),replace=False)
    return GaussianMixture(k, covariance_type='diag', reg_covar=.05, random_state=seed).fit(x[ix])


def categorical_profile(train_codes, target_codes, y, groups, key, cfg, name):
    rows = []
    count = lambda x,k: np.bincount(x,minlength=k)+.5
    k = max(train_codes.max(),target_codes.max())+1
    norm = lambda a: a/a.sum()
    obs = norm(count(target_codes,k))
    pool = np.array([norm(count(train_codes[y==c],k)) for c in (0,1)])
    sources = [np.array([norm(count(train_codes[(y==c)&(groups==m)],k)) for c in (0,1)]) for m in np.unique(groups)]
    refs_dict = dict(pooled=pool, partial_pool=np.mean(sources+[pool],axis=0))
    for j, ref in enumerate(sources): refs_dict[f'source_{j}'] = ref
    for ref_name, refs in refs_dict.items():
        separation = np.linalg.norm(refs[1]-refs[0])
        for e in cfg['contamination']:
            dev = profile(obs,refs,GRID,e)
            best = int(dev.argmin()); ok = GRID[dev-dev.min()<=1e-5]
            rows.append(key|dict(representation=name, reference=ref_name, contamination=e,
                                 best_rate=GRID[best], min_dev=dev[best], near_opt_lo=min(ok), near_opt_hi=max(ok),
                                 width=max(ok)-min(ok), separation=separation,
                                 curvature=(dev[best-1]-2*dev[best]+dev[best+1])/.005**2 if 0<best<200 else np.nan,
                                 dev_18=dev[36],dev_28=dev[56]))
    return rows


def structure(x):
    a,b,h,s,d,u,n = x.T
    return np.column_stack([a,b,h,s,d,u,n,a*b,b*h,s*d,u*n])


def run(out):
    cfg = json.loads(CFG.read_text()); ctl = list(controls())
    pd.DataFrame(ctl).to_csv(out/'controls.csv',index=False)
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    screen,v7,fr,views,ebm = [json.loads(p.read_text()) for p in CONFIGS]
    rep = json.loads(RESEARCH.read_text())
    frame,fields=load(DATA)
    folds, prof, stability, priors, segments, effects, reliability, operations = ([] for _ in range(8))
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],protocol):
            key=dict(protocol=protocol,month=month)
            tr,va=frame.loc[i],frame.loc[j].drop(columns=Y); y=tr[Y].to_numpy(); truth=frame.loc[j,Y].to_numpy()
            groups=tr[DATE].to_numpy()
            b=fit(tr,fields,v7,views['views'],ebm,fr['seed'])
            start=perf_counter(); bank,di=infer(b,va,screen); sec=perf_counter()-start
            operations.append(key|dict(case='clean_loaded',seconds=sec,status='ok',quality=di['quality']))
            x,tgt=(np.column_stack(matrix(b['d'],f)) for f in (tr,va))
            ii=[b['d']['nums'].index(c) for c in rep['latent_fields']]; a,z=x[:,ii],tgt[:,ii]
            ij=[b['d']['nums'].index(c) for c in FIELDS]; sx,sz=x[:,ij],tgt[:,ij]
            seed=cfg['seeds'][0]
            base=gmm(a,seed,rep['latent_states'],cfg['max_rows'])
            pz=base.predict_proba(z)
            for other_seed in cfg['seeds'][1:]:
                alt=gmm(a,other_seed,rep['latent_states'],cfg['max_rows']); az=alt.predict_proba(z)
                sim=pz.T@az/len(z); left,right=linear_sum_assignment(-sim)
                stability.append(key|dict(seed=other_seed,soft_l1=np.abs(pz[:,left]-az[:,right]).sum(axis=1).mean(),
                                          hard_agreement=(pz[:,left].argmax(1)==az[:,right].argmax(1)).mean()))
            ph=base.predict_proba(a); theta=np.stack([(ph[y==c].sum(0)+.5)/(sum(y==c)+ph.shape[1]/2) for c in (0,1)])
            # Soft GMM representation: independent diagnostic; soft counts here are not a multinomial likelihood.
            soft_rate=float(np.clip((pz.mean(0)-theta[0])@(theta[1]-theta[0])/max(np.sum((theta[1]-theta[0])**2),1e-12),0,1))
            joint=[gmm(a[y==c],seed,cfg['components'],cfg['max_rows']) for c in (0,1)]
            logdens=lambda arr: np.column_stack([m.score_samples(arr) for m in joint])
            jd,jt=logdens(a),logdens(z)
            nll=marginal_nll(jt); r=float(GRID[1:-1][nll.argmin()])
            jt_llr=jt[:,1]-jt[:,0]; jd_llr=jd[:,1]-jd[:,0]
            anchor=di['anchor']; final=bank['ebm_cap']
            prior_rate=None
            for center in [anchor,.28]:
                for scale in cfg['prior_scales']:
                    # Tempered likelihood, to make dependence on effective information transparent.
                    prior=t.logpdf(GRID[1:-1],df=3,loc=center,scale=scale)
                    for eff in (1,20,len(z)):
                        posterior=softmax(prior-eff*(nll-nll.min()))
                        rate=float(posterior @ GRID[1:-1]);
                        if center==anchor and scale==cfg['prior_scales'][0] and eff==20: prior_rate=rate
                        priors.append(key|dict(prior_center=center,scale=scale,n_eff=eff,posterior_mean=rate,mle=r,
                                               prior_mean=softmax(prior)@GRID[1:-1]))
            lm=LogisticRegression(max_iter=150).fit(sx,y)
            interaction=LogisticRegression(max_iter=150).fit(structure(sx),y)
            pm=lm.predict_proba(sz)[:,1]; pi=interaction.predict_proba(structure(sz))[:,1]
            common=final.mean()
            arms=dict(ebm_cap=final,v7=bank['v7'],soft_gmm=reconcile(final,soft_rate,1),joint=reconcile(responsibilities(jt,r),r,1),
                      joint_macro_ebm=reconcile(final,r,1),joint_no_shift=reconcile(responsibilities(jt,common),common,1),
                      joint_tempered=reconcile(final,prior_rate,1),financial_linear=reconcile(pm,common,1),financial_structural=reconcile(pi,common,1))
            parts=list(partitions(len(va),20,fr['partition_seeds']))
            folds.extend(key|dict(method=name,**evaluate(truth,p,parts)) for name,p in arms.items())
            for name,h,g in [('disc',lm.decision_function(sx),lm.decision_function(sz)),('joint',jd_llr,jt_llr),
                             ('soft_gmm',ph@theta[1]-ph@theta[0],pz@theta[1]-pz@theta[0])]:
                bins=np.unique(np.quantile(h,np.arange(1,8)/8));
                prof.extend(categorical_profile(np.searchsorted(bins,h),np.searchsorted(bins,g),y,groups,key,cfg,name))
            prof.extend(categorical_profile(ph.argmax(1),pz.argmax(1),y,groups,key,cfg,'hard_gmm'))
            card=va.MTOUSO_TARJETA_RCC; pend=va.MESES_PENDIENTES_MAX
            strata={'tarjeta_uso':card.gt(0)&card.notna(),'tarjeta_cero':card.eq(0),'tarjeta_faltante':card.isna(),
                    'pendiente_0_6':pend.between(0,6),'pendiente_mas_6':pend.gt(6),'pendiente_faltante':pend.isna()}
            sample=np.random.default_rng(seed).choice(len(z),min(len(z),4096),replace=False)
            contrib=b['ebm'].eval_terms(tgt[sample]); overall=np.abs(contrib).mean(axis=0)
            names=b['ebm'].term_names_
            effects.extend(key|dict(term=str(name),mean_abs=float(overall[k])) for k,name in enumerate(names))
            for name,mask in strata.items():
                mask=mask.to_numpy(); use=mask[sample]
                if mask.sum()<100 or use.sum()<30: continue
                means=np.abs(contrib[use]).mean(0)
                segments.append(key|dict(segment=name,n=mask.sum(),actual=truth[mask].mean(),estimate=final[mask].mean(),
                                         signed_pp=100*(final[mask]-truth[mask]).mean(),brier=((final[mask]-truth[mask])**2).mean(),
                                         global_term_rank_correlation=spearmanr(means,overall).statistic))
            for case,f in [('clean',va),('high_score_composition',va.loc[final>=np.quantile(final,.7)]),
                           ('missing_family',va.assign(**{c:np.nan for c in views['views']['tarjeta']})),
                           ('income_100x',va.assign(INGRESO=va.INGRESO*100))]:
                start=perf_counter(); p,d=infer(b,f,screen); latency=perf_counter()-start
                operations.append(key|dict(case=case,seconds=latency,status='ok',quality=d['quality']))
                reliability.append(key|dict(case=case,n=len(f),ebm_rate=p['ebm_cap'].mean(),v7_rate=p['v7'].mean(),
                                            quality=d['quality'],loo=d.get('influence',0),
                                            residual_independent_var=float((p['ebm_cap']*(1-p['ebm_cap'])).sum())))
            if protocol=='rolling' and month=='2025-08':
                start=perf_counter(); g=generalization(b,va,screen,final)
                operations.append(key|dict(case='suite_10_cases',seconds=perf_counter()-start,status='ok'))
                try:
                    start=perf_counter(); infer(b,va.drop(columns='INGRESO'),screen)
                    raise AssertionError('Esquema inválido aceptado')
                except ValueError:
                    operations.append(key|dict(case='reject_schema',seconds=perf_counter()-start,status='rejected'))
                start=perf_counter(); recovered,_=infer(b,va,screen); np.testing.assert_allclose(recovered['ebm_cap'],final)
                operations.append(key|dict(case='recover_with_approved_schema',seconds=perf_counter()-start,status='ok'))
            print(protocol,month,flush=True)
    for name, rows in [('experiment_master',folds),('profiles',prof),('state_stability',stability),('prior_sensitivity',priors),
                       ('segment_audit',segments),('ebm_effects',effects),('reliability_inputs',reliability),('operation_times',operations)]:
        pd.DataFrame(rows).to_csv(out/(name+'.csv'),index=False)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--out',type=Path,required=True); a=p.parse_args()
    a.out.mkdir(parents=True); run(a.out)
