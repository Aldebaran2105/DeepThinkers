import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit
from scipy.stats import ks_2samp, spearmanr
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from t003_drift import load, PROXIES
from t003_outcomes import fit, monthly_metrics, SEEDS
from tadq.data import CATS, Y, sha
from tadq.evaluation import partitions, reconcile
from tadq.models import prepare, safe_ratio
from tadq.research.forensics import eps, fit_link
from tadq.research.regime import logits


def reconstruct(train, val, fields, meta):
    cols = [c for c in fields if c not in CATS]
    prep = ColumnTransformer([('num',make_pipeline(SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True),
                                                    StandardScaler()), cols),
                              ('cat',OneHotEncoder(handle_unknown='ignore'),list(CATS))])
    prep.fit(prepare(train[fields],CATS,'logistic'))
    b = [meta['coefficients'][n][1] for n in prep.get_feature_names_out()]
    return expit(prep.transform(prepare(val[fields],CATS,'logistic'))@b+np.median(list(meta['offsets'].values())))


def sensitivity(p, y, month):
    r=y.mean(); rows=[]; sets=list(partitions(len(y),20,SEEDS))
    for pp in [0,.1,.25,.5,1,2,5,10]:
        for sign in ([-1,1] if pp else [0]):
            q=reconcile(p,r+sign*pp/100,1)
            rows.append(dict(month=month,delta_pp=sign*pp,**monthly_metrics(y,q)))
    def mae(d):
        q=reconcile(p,r+d,1)
        return np.mean([abs(np.bincount(s,weights=q-y,minlength=20)).mean() for _,s,_ in sets])
    for objective in [10,15,20,30]:
        yield_row=dict(month=month,mae_goal=objective,oracle_at_zero=mae(0),triangle_limit_pp=objective*2000/len(y))
        for name, sign in [('under',-1),('over',1)]:
            yield_row[name+'_pp']=brentq(lambda d:mae(sign*d)-objective,0,.12)*100 if mae(0)<objective else None
        yield yield_row, rows


def signals(g):
    def ratio(a,b):return safe_ratio(g[a],g[b])
    return g.assign(vol_6_24=ratio('SALDO_STDDEV_ENT_ULT6M','SALDO_STDDEV_ENT_ULT24M'),
                    cmac_delta=g.SALDO_CMAC_ENTRE_SALDOTOT-g.SALDO_CMAC_ENTRE_SALDOTOT_3M,
                    remaining_le3=g.MESES_PENDIENTES_MAX.le(3).where(g.MESES_PENDIENTES_MAX.notna()).astype(float),
                    debt_income=ratio('SALCAP_TOT_RCC','INGRESO'),
                    card_debt=ratio('MTOUSO_TARJETA_RCC','SALCAP_TOT_RCC'),
                    advance_x_card=g.AVANCE_MONTO_MAX*g.NROENT_USO_TARJ_RCC.gt(0),
                    intensity_60m=ratio('NRO_DESEMBOLSOS_ENT_ULT60M','NRO_MESES_ACTIVO_ENT_ULT60M'))


def signatures(g,fields):
    a,b,c=g[5],g[6],g[7]; s,t=fit(a[fields],a[Y],b[fields],c[fields]); f,_=fit_link(s,b[Y].to_numpy(),'logistic_slope')
    p=f(t); u=np.random.default_rng(2026).random(len(t)); target=c[Y].mean()
    def match(fun):return fun(brentq(lambda z:fun(z).mean()-target,0,10))
    def stats(scores,y):
        cut=np.quantile(s,[.1,.2,.3,.4,.5,.6,.7,.8,.9]); tags=np.searchsorted(cut,scores); ry=b[Y].to_numpy()
        return np.r_[y.mean(),ks_2samp(s,scores).statistic,
                     *[ks_2samp(s[ry==j],scores[y==j]).statistic for j in [0,1]],
                     [y[tags==j].mean() for j in range(10)]]
    actual=stats(t,c[Y].to_numpy()); rows=[]
    def record(n,x,y):
        v=stats(x,y); rows.append(dict(scenario=n,rate=v[0],ks_x=v[1],ks0=v[2],ks1=v[3],
            decile_rmse=np.sqrt(np.mean((v[4:]-actual[4:])**2)),signature_rmse=np.sqrt(np.mean((v-actual)**2))))
    record('observed',t,c[Y].to_numpy()); rng=np.random.default_rng(420)
    y=b[Y].to_numpy(); n=len(t); m=round(n*target); idx=np.r_[rng.choice(np.flatnonzero(y==0),n-m),rng.choice(np.flatnonzero(y==1),m)]
    record('label_shift',s[idx],y[idx]); record('covariate_only',t,(u<p).astype(int))
    for name,q in [('common_logit',match(lambda z:expit(logits(p)+z))),('common_rr',match(lambda z:eps(p*(1+z)))),
                   ('only_high_propensity',match(lambda z:expit(logits(p)+z*(t>np.quantile(s,.7))))),
                   ('false_positive_augmentation',match(lambda z:p+(1-p)*min(z,1))),
                   ('calendar_31_to_31',p),('exposure_28_to_31_counterfactual',-np.expm1((31/28)*np.log1p(-p)))]:
        record(name,t,(u<q).astype(int))
    return pd.DataFrame(rows)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,required=True);out=ap.parse_args().out;out.mkdir(parents=True)
    groups,fields=load(); path=Path('experiments/t002/e023-e028-v4/results.json'); cache=json.loads(path.read_text())
    fingerprints={k.replace('\\','/'):v for k,v in cache['sources'].items()}
    assert all(sha(f'datos/{n}')==fingerprints[f'datos/{n}'] for n in ['entrenamiento.csv','diccionario.xlsx'])
    full,targets,grids=[],[],[]
    extra=['vol_6_24','cmac_delta','remaining_le3','debt_income','card_debt','advance_x_card','intensity_60m']
    slim=[c for c in fields if c not in PROXIES[:1]]; gs={i:signals(groups[i]) for i in range(5,9)}
    for proto,folds in cache['results'].items():
        for label,d in folds.items():
            month=int(label[-2:]); a=pd.concat([groups[int(k[5:7])] for k in d['propensity']['offsets']]); b=groups[month]; y=b[Y].to_numpy()
            p=reconstruct(a,b,fields,d['propensity']); metric=monthly_metrics(y,p)
            assert abs(metric['mae']-d['scores']['shared']['mae'])<1e-8
            # Independent absolute-count loop, same partition arrays, no benchmark metrics helper.
            direct=np.mean([np.mean([abs(sum(p[s==i])-sum(y[s==i])) for i in range(20)])
                            for _,s,_ in partitions(len(y),20,SEEDS)])
            assert abs(direct-metric['mae'])<1e-8
            for method,x in d['scores'].items():
                full.append(dict(protocol=proto,month=month,method=method,real_count=int(y.sum()),pred_count=x['rate']*len(y),**x))
            if proto=='rolling':
                for goal,steps in sensitivity(p,y,month): targets.append(goal)
                grids.extend(steps)
            fitmonths=[int(k[5:7]) for k in d['propensity']['offsets']]; tr=pd.concat([gs[i] for i in fitmonths]); te=gs[month]
            for name,cols,kind in [('logistic_base',slim,'logistic'),('logistic_signals',slim+extra,'logistic'),
                                   ('tree_base',slim,'lightgbm'),('tree_signals',slim+extra,'lightgbm')]:
                q,=fit(tr[cols],tr[Y],te[cols],name=kind); full.append(dict(protocol=proto,month=month,method=name,**monthly_metrics(y,q)))
    rows=[]
    candidates=[c for c in slim if c not in CATS]+extra
    for c in candidates:
        threshold=gs[5][c].quantile(.95)
        for m in range(5,9):
            z=gs[m][[c,Y]].dropna(); rows.append(dict(variable=c,month=m,p95_may=threshold,tail_share=z[c].gt(threshold).mean(),
                 rho=spearmanr(z[c],z[Y]).statistic,tail_rate=z.loc[z[c].gt(threshold),Y].mean()))
    for name,frame in [('models',pd.DataFrame(full)),('sensitivity',pd.DataFrame(grids)),('goals',pd.DataFrame(targets)),
                       ('signals',pd.DataFrame(rows)),('alternative_signatures',signatures(groups,slim))]:
        frame.to_csv(out/f'{name}.csv',index=False,mode='x')


if __name__=='__main__': main()
