import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit
from scipy.stats import norm, ks_2samp
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import KFold

from t003_drift import load, PROXIES
from tadq.data import CATS, Y, sha
from tadq.evaluation import metrics, partitions, reconcile
from tadq.models import fit_model, predict, safe_ratio
from tadq.research.forensics import bh, components, eps, fit_link, wilson
from tadq.research.regime import calibration, logits

SEEDS=[17,31,43,59,73,101,137,163,197,223]
CFG={'seed':2026,'logistic':{'C':1.,'max_iter':800},'threads':2,
     'lightgbm':{'n_estimators':100,'num_leaves':12,'min_child_samples':150,'learning_rate':.08,'reg_lambda':5}}


def fit(x,y,*targets,name='logistic'):
    model,vocab=fit_model(name,x,y,CATS,CFG)
    return [predict(model,vocab,name,t,CATS) for t in targets]


def monthly_metrics(y,p):
    m=metrics(y,p,list(partitions(len(y),20,SEEDS)),20)
    return {k:v for k,v in m.items() if k!='partitions'} | {'real_count':int(y.sum()),'pred_count':float(p.sum()),
        'mae_above_bound':m['mae']-m['mae_lower_bound']}


def segmentation(g,scores,fields):
    financial=['AVANCE_MONTO_MAX','SALCAP_TOT_RCC','INGRESO','SOW_ENT','NROENT_TOT_RCC',
               'ANTIGUEDAD_PRIMER_DESEM_ENT','NRO_DESEMBOLSOS_ENT_ULT60M','EDAD']
    bins=lambda x,q: np.r_[-np.inf,np.unique(np.nanquantile(x,q)),np.inf]
    edges={k:bins(g[5][k], [.25,.5,.75]) for k in financial}
    edges['decile']=bins(scores[5],np.arange(1,10)/10)
    tags,rows={},[]
    for month in range(5,9):
        f=g[month]; ys=f[Y]; tags[month]={c:pd.cut(f[c],edges[c],labels=False).fillna(-1).astype(int).astype(str) for c in financial}
        if month>5:
            tags[month]['decile']=pd.Series(pd.cut(scores[month],edges['decile'],labels=False)).astype(str)
        tags[month]['card']=f.NROENT_USO_TARJ_RCC.gt(0).where(f.NROENT_USO_TARJ_RCC.notna()).map({True:'yes',False:'no'}).fillna('missing')
        tags[month]['gender']=f.GENERO.fillna('missing')
        tags[month]['card_x_debt']=tags[month]['card']+'|'+tags[month]['SALCAP_TOT_RCC']
        tags[month]['advance_x_sow']=tags[month]['AVANCE_MONTO_MAX']+'|'+tags[month]['SOW_ENT']
        for name, groups in tags[month].items():
            for group,s in ys.groupby(groups):
                n,y=len(s),int(s.sum()); lo,hi=wilson(y,n)
                rows.append(dict(month=month,dimension=name,group=str(group),n=n,positive=y,rate=y/n,share=n/len(ys),lo95=lo,hi95=hi))
    table=pd.DataFrame(rows)
    rates=[]
    for a,b in [(5,6),(6,7),(7,8)]:
        j=table[table.month.eq(a)].merge(table[table.month.eq(b)],on=['dimension','group'],suffixes=('_a','_b'))
        j['delta']=j.rate_b-j.rate_a
        j['rr']=eps(j.rate_b)/eps(j.rate_a)
        j['odds_ratio']=np.exp(logits(j.rate_b)-logits(j.rate_a))
        j['contribution']=(j.share_b*j.rate_b-j.share_a*j.rate_a)
        j['within_symmetric']=.5*(j.share_a+j.share_b)*j.delta
        j['composition_symmetric']=.5*(j.rate_a+j.rate_b)*(j.share_b-j.share_a)
        ok=(j.n_a>=300)&(j.n_b>=300)
        j['p_descriptive']=np.nan; pooled=(j.positive_a+j.positive_b)/(j.n_a+j.n_b)
        se=np.sqrt(pooled*(1-pooled)*(1/j.n_a+1/j.n_b)); ok &= se.gt(0)
        j.loc[ok,'p_descriptive']=2*norm.sf(abs(j.loc[ok,'delta']/se[ok])); j['bh_within_dimension']=np.nan
        for _,z in j[ok].groupby('dimension'):
            j.loc[z.index,'bh_within_dimension']=bh(z.p_descriptive)
        rates.append(j)
    return table,pd.concat(rates,ignore_index=True),tags


def links(groups,scores,tags):
    rows,residual=[],[]
    for a,b in [(6,7),(7,8)]:
        fn, _=fit_link(scores[a],groups[a][Y].to_numpy(),'logistic_slope')
        p=fn(scores[b]); y=groups[b][Y].to_numpy()
        for dimension in ['decile','card_x_debt','advance_x_sow']:
            s=tags[b][dimension].to_numpy(); good=[k for k in np.unique(s) if (s==k).sum()>=300]
            for form in ['additive','multiplicative','logistic','logistic_slope','cloglog','segment_shrunk']:
                pred=np.full(len(y),np.nan)
                if form=='segment_shrunk':
                    # Other rows of the same segment are allowed only in this retrospective interaction diagnostic.
                    from sklearn.model_selection import StratifiedKFold
                    for tr,te in StratifiedKFold(2,shuffle=True,random_state=2026).split(p,y):
                        f,_=fit_link(p[tr],y[tr],'logistic_slope'); q=f(p)
                        for k in good:
                            t=tr[s[tr]==k]; v=te[s[te]==k]; n=len(t)
                            if n:
                                r=((y[t].sum()+500*q[t].mean())/(n+500)); pred[v]=reconcile(q[v],r,1) if len(v) else []
                    protocol='within_segment_crossfit_not_LOSO'
                else:
                    for k in good:
                        other=s!=k; f,_=fit_link(p[other],y[other],form); pred[~other]=f(p[~other])
                    protocol='LOSO'
                u=np.isfinite(pred); err=[]; weights=[]
                for k in good:
                    v=(s==k)&u; diff=float(pred[v].mean()-y[v].mean()); err.append(diff); weights.append(v.sum())
                    residual.append(dict(reference=a,target=b,dimension=dimension,form=form,group=k,n=v.sum(),residual=diff))
                i,j=calibration(pred[u],y[u]);rows.append(dict(reference=a,target=b,dimension=dimension,form=form,protocol=protocol,
                    mae=np.average(abs(np.asarray(err)),weights=weights),rmse=np.sqrt(np.average(np.square(err),weights=weights)),
                    brier=brier_score_loss(y[u],pred[u]),log_loss=log_loss(y[u],pred[u]),intercept=i,slope=j))
    return pd.DataFrame(rows),pd.DataFrame(residual)


def crossfit(g,fields):
    x=[g[i][fields] for i in (6,7)]; y=[g[i][Y].to_numpy() for i in (6,7)]
    domain=[np.empty(len(t)) for t in x]; p=[[np.empty(len(t)) for t in x] for _ in x]
    for v in zip(*(KFold(2,shuffle=True,random_state=2026).split(t) for t in x)):
        (ta,va),(tb,vb)=v
        a,b=x[0].iloc[va],x[1].iloc[vb]
        for i,t in enumerate([ta,tb]):
            p[i][0][va],p[i][1][vb]=fit(x[i].iloc[t],y[i][t],a,b)
        domain[0][va],domain[1][vb]=fit(pd.concat([x[0].iloc[ta],x[1].iloc[tb]]),
            np.r_[np.zeros(len(ta),int),np.ones(len(tb),int)],a,b,name='lightgbm')
    return y,p,domain


def decompositions(g,scores,fields,tags):
    y,p,e=crossfit(g,fields)
    delta=y[1].mean()-y[0].mean(); result=[]
    def record(name,mu,support=1.,**kw):
        result.append(dict(method=name,mu00=mu[0],mu01=mu[1],mu10=mu[2],mu11=mu[3],support=support,
                           **components(*mu,delta),**kw))
    record('common_may_score_with_observed_diagonals',[y[0].mean(),y[0].mean()+scores[7].mean()-scores[6].mean(),
            y[1].mean()+scores[6].mean()-scores[7].mean(),y[1].mean()])
    for interval in [(0,1),(.1,.9),(.25,.75)]:
        t=[(z>=interval[0])&(z<=interval[1]) for z in e]; name=str(interval); keep=np.mean([z.mean() for z in t]);
        record('crossfit_gcomp_'+name,[p[i][j][t[j]].mean() for i in range(2) for j in range(2)],keep)
        for cap in [3,10]:
            w=[np.minimum(np.exp(logits(e[0][t[0]]))*len(y[0])/len(y[1]),cap),
               np.minimum(np.exp(-logits(e[1][t[1]]))*len(y[1])/len(y[0]),cap)]
            ess=[z.sum()**2/(z@z) for z in w]
            record(f'density_ratio_{name}_cap{cap}',[y[0][t[0]].mean(),np.average(y[0][t[0]],weights=w[0]),
                   np.average(y[1][t[1]],weights=w[1]),y[1][t[1]].mean()],keep,ess_june=ess[0],ess_july=ess[1])
    for dim in ('decile','card_x_debt','advance_x_sow'):
        a,b=[g[m].groupby(tags[m][dim])[Y].agg(['mean','size']) for m in [6,7]]
        j=a.join(b,how='inner',lsuffix='0',rsuffix='1'); j=j[j.size0.ge(300)&j.size1.ge(300)]
        record('matched_cells_'+dim,[np.average(j[f'mean{i}'],weights=j[f'size{k}']) for i in range(2) for k in range(2)],
               .5*(j.size0.sum()/len(y[0])+j.size1.sum()/len(y[1])))
    return pd.DataFrame(result)


def plot(out,table,dec):
    matrix=table[table.dimension.eq('decile')].assign(group=lambda d:d.group.astype(int)+1).pivot(index='group',columns='month',values='rate')
    f,ax=plt.subplots(figsize=(6,5)); im=ax.imshow(matrix*100,aspect='auto'); ax.set(xticks=range(3),xticklabels=['Jun','Jul','Ago'],yticks=range(10),yticklabels=matrix.index,ylabel='Decil de score (mayo)');f.colorbar(im,label='% positivo');f.tight_layout();f.savefig(out/'deciles.png');plt.close(f)
    d=dec[dec.method.eq('crossfit_gcomp_(0, 1)')].iloc[0]; names=['composition','conditional','interaction','residual']; values=d[names].to_numpy(dtype=float)*100
    f,ax=plt.subplots(figsize=(8,4));ax.bar(range(4),values,bottom=np.r_[0,np.cumsum(values)[:-1]]);ax.bar(4,values.sum(),color='black');ax.set(xticks=range(5),xticklabels=['Composición','Condicional','Interacción','Residual','Total'],ylabel='puntos porcentuales');f.tight_layout();f.savefig(out/'waterfall.png');plt.close(f)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,required=True);ap.add_argument('--links-only',action='store_true');args=ap.parse_args();out=args.out;out.mkdir(parents=True)
    g,fields=load(); fields=[c for c in fields if c not in PROXIES[:1]]
    may=g[5]; scores=dict(zip(range(5,9),fit(may[fields],may[Y],*(g[i][fields] for i in range(5,9)))))
    table,diff,tags=segmentation(g,scores,fields)
    if not args.links_only:
        for name,t in [('segments',table),('contrasts',diff)]: t.to_csv(out/f'{name}.csv',index=False,mode='x')
        dec=decompositions(g,scores,fields,tags); dec.to_csv(out/'decomposition.csv',index=False,mode='x'); plot(out,table,dec)
    a,b=links(g,scores,tags)
    a.to_csv(out/'links.csv',index=False,mode='x');b.to_csv(out/'link_residuals.csv',index=False,mode='x')


if __name__=='__main__': main()
