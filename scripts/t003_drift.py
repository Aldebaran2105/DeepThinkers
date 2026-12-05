import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp, wasserstein_distance
from sklearn.decomposition import PCA
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split
from lightgbm import LGBMClassifier

from tadq.data import DATE, ID, Y, CATS, load_competition
from tadq.models import prepare
from tadq.research.forensics import histogram_distances, mmd

PAIRS = [(5,6),(6,7),(7,8),(8,9),(6,9),(7,9),(5,9)]
PROXIES = ['ANTIGÜEDAD_SF','TASA_MAX_ENT','TASA_MAXIMA_ACTUAL_ENT','MESES_VIG_CREORI_MIN']


def load():
    tr, te, fields, _ = load_competition(Path('datos'), {'lots':20,'min_size':3412,'max_size':3413})
    return {int(d.month):g.reset_index(drop=True) for d,g in pd.concat([tr, te]).groupby(DATE)}, list(fields)


def univariate(a,b,fields):
    for c in fields:
        x,y = a[c],b[c]
        row = dict(variable=c,missing_delta=y.isna().mean()-x.isna().mean())
        if c in CATS:
            n,m=x.fillna('__NA__').value_counts().align(y.fillna('__NA__').value_counts(),fill_value=0)
            row['tv']=.5*abs(n/n.sum()-m/m.sum()).sum()
        else:
            u,v=x.dropna().to_numpy(),y.dropna().to_numpy()
            e=np.r_[-np.inf,np.unique(np.quantile(u,np.arange(1,10)/10)),np.inf]
            n=np.r_[np.histogram(u,e)[0],x.isna().sum()];m=np.r_[np.histogram(v,e)[0],y.isna().sum()]
            sd=np.sqrt((np.var(u)+np.var(v))/2)
            row.update(ks=ks_2samp(u,v).statistic, wasserstein_sd=wasserstein_distance(u,v)/sd if sd else 0,
                       smd=(v.mean()-u.mean())/sd if sd else 0)
            for q in [.01,.05,.5,.95,.99,.999]:
                row[f'delta_q{q}']=np.quantile(v,q)-np.quantile(u,q)
        row['psi'],row['js']=histogram_distances(n,m)
        yield row


def drift(a,b,fields,seed):
    sample=pd.concat([a[fields].sample(16000,random_state=seed),b[fields].sample(16000,random_state=seed)])
    domain=np.repeat([0,1],16000)
    x,t,y,z=train_test_split(sample,domain,test_size=.35,stratify=domain,random_state=seed)
    cats=[c for c in CATS if c in fields]; vocab={c:sorted(x[c].dropna().unique()) for c in cats}
    x,t=(prepare(f,cats,'lightgbm',vocab) for f in [x,t])
    model=LGBMClassifier(n_estimators=100,num_leaves=12,min_child_samples=150,learning_rate=.08,
                         n_jobs=2,verbosity=-1,random_state=seed,deterministic=True,force_col_wise=True)
    model.fit(x,y)
    auc=roc_auc_score(z,model.predict_proba(t)[:,1]); rng=np.random.default_rng(seed)
    importance=[]
    for c in fields:
        f=t.copy(); f[c]=f[c].iloc[rng.permutation(len(f))].array
        importance.append((c,auc-roc_auc_score(z,model.predict_proba(f)[:,1])))
    # Robust PCA fit on detector-train only; compares fixed-size held-out subsets.
    cols=[c for c in fields if c not in cats]; xx,tt=x[cols],t[cols]
    med=xx.median(); scale=(xx.quantile(.75)-xx.quantile(.25)).replace(0,1)
    xa,ta=(((v.fillna(med)-med)/scale).clip(-8,8) for v in [xx,tt]); pca=PCA(n_components=8,random_state=seed).fit(xa)
    pc=pca.transform(ta); ia,ib=(rng.choice(np.flatnonzero(z==i),600,replace=False) for i in [0,1]); aa,bb=pc[ia],pc[ib]
    return dict(auc=auc,mmd2=mmd(aa,bb),pca_variance=pca.explained_variance_ratio_.sum(),
                pc1_ks=ks_2samp(aa[:,0],bb[:,0]).statistic,pc2_ks=ks_2samp(aa[:,1],bb[:,1]).statistic),importance


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);args=p.parse_args();out=args.out
    out.mkdir(parents=True); groups,fields=load(); audit, precision, drift_rows, multi, imp, corr=[],[],[],[],[],[]
    for month,g in groups.items():
        ids=g[ID].str.extract(r'^DL([0-9]+)$',expand=False)
        audit.append(dict(month=month,n=len(g),positive=int(g[Y].sum()) if g[Y].notna().all() else None,
                          missing_rows=g[fields].isna().any(axis=1).sum(),profile_duplicates=g[fields].duplicated().sum(),
                          malformed_ids=ids.isna().sum(),numeric_order=ids.astype('int64').is_monotonic_increasing,
                          negative_advance=g.AVANCE_MONTO_MAX.lt(0).sum(),balance_inversion=g.SALDO_VIGENTE.gt(g.SALCAP_TOT_RCC).sum(),
                          rate_inversion=g.TASA_MAXIMA_ACTUAL_ENT.gt(g.TASA_MAX_ENT).sum()))
        for c in fields:
            v=g[c].dropna(); d=dict(month=month,variable=c,missing=g[c].isna().sum(),distinct=v.nunique())
            if c in CATS:
                d['levels']='|'.join(sorted(v.unique()))
            else:
                d.update(min=v.min(),max=v.max(),mass_max=v.eq(v.max()).mean(),integer_share=np.isclose(v,np.round(v),rtol=0,atol=1e-8).mean(),
                         two_decimal_grid=np.isclose(v*100,np.round(v*100),rtol=0,atol=1e-7).mean())
            precision.append(d)
    cs={i:g[[c for c in fields if c not in CATS]].corr(method='spearman') for i,g in groups.items()}
    for i,j in PAIRS:
        a,b=groups[i],groups[j]; pair=f'{i:02}-{j:02}'
        drift_rows.extend(dict(pair=pair,**d) for d in univariate(a,b,fields))
        cx,cy=cs[i],cs[j]; inds=np.triu_indices(len(cx),1)
        corr.extend(dict(pair=pair,variable_a=cx.index[k],variable_b=cx.index[l],rho_ref=cx.iloc[k,l],rho_target=cy.iloc[k,l],delta=cy.iloc[k,l]-cx.iloc[k,l]) for k,l in zip(*inds))
        for mode, excl in [('all',[]),('no_age',PROXIES[:1]),('reduced',PROXIES)]:
            m,im=drift(a,b,[c for c in fields if c not in excl],2026)
            multi.append(dict(pair=pair,mode=mode,**m));imp.extend(dict(pair=pair,mode=mode,variable=c,auc_loss=v) for c,v in im)
    for n,r in [('integrity',audit),('precision',precision),('univariate',drift_rows),('multivariate',multi),('permutation',imp),('correlations',corr)]:
        pd.DataFrame(r).to_csv(out/f'{n}.csv',index=False,mode='x')


if __name__=='__main__':
    main()
