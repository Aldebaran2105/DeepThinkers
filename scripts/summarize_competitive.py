"""Aggregate checkpoints and compare strategies without opening private prediction rows."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def write(frame, path):
    frame.to_csv(path, index=False, mode='x')


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--run',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--selection-only',action='store_true',help='Summarize completed rolling and embargo; exclude LOMO')
    a=p.parse_args()
    rows=[]; stress=[]; calibration=[]; simulations=[]; times=[]
    for f in sorted(a.run.glob('*.json')):
        if f.name=='run.json': continue
        protocol, month=f.stem.split('-',1)
        if a.selection_only and protocol=='lomo': continue
        d=json.loads(f.read_text())
        key=dict(validation_protocol=protocol,month=month)
        rows.extend(key|r for r in d['rows'])
        stress.extend(key|r for r in d['stress'])
        calibration.extend(key|r for r in d['calibration'])
        times.append(key|dict(history=';'.join(d['history']),runtime=d['runtime'],failures=';'.join(d['failures']))|d['timing'])
        if d['simulation']: simulations.append(key|d['simulation'])
    expected=5 if a.selection_only else 9
    if len(times)!=expected: raise ValueError(f'Se esperan {expected} folds completos, recibidos {len(times)}')
    a.out.mkdir(parents=True)
    folds=pd.DataFrame(rows)
    write(folds,a.out/'fold_metrics.csv')
    write(pd.DataFrame(calibration),a.out/'calibration.csv')
    write(pd.DataFrame(simulations),a.out/'micro_limit.csv')
    write(pd.DataFrame(times),a.out/'runtime.csv')
    s=pd.DataFrame(stress)
    clean=s[s.scenario=='clean'].set_index(['month','method']).mae
    s['degradation']=s.mae-s.set_index(['month','method']).index.map(clean)
    s['degradation_relative']=s.degradation/s.set_index(['month','method']).index.map(clean)
    write(s,a.out/'stress.csv')
    robustness=s[s.scenario!='clean'].groupby('method').agg(stress_score=('regret','mean'),worst_stress_regret=('regret','max'))
    write(robustness.reset_index(),a.out/'stress_summary.csv')
    summary=folds.groupby(['phase','method','validation_protocol'],sort=True).agg(
        mean_MAE=('mae','mean'), median_MAE=('mae','median'),worst_MAE=('mae','max'),
        prevalence_error=('abs_rate_error','mean'),bias=('bias_count','mean'),
        ROC_AUC=('auc','mean'), PR_AUC=('pr_auc','mean'),Brier=('brier','mean'),LogLoss=('log_loss','mean')).reset_index()
    piv=folds.pivot(index=['phase','method','validation_protocol'],columns='month',values='mae').rename(
        columns={'2025-06':'MAE_Jun','2025-07':'MAE_Jul','2025-08':'MAE_Aug'})
    summary=summary.join(piv,on=['phase','method','validation_protocol']).drop(columns=['2025-05'],errors='ignore')
    summary['J']=summary.mean_MAE+.25*summary.worst_MAE
    summary['stress_score']=summary.method.map(robustness.stress_score).where(summary.phase.eq('T008')&summary.validation_protocol.eq('rolling'))
    summary['seed']=2026
    summary['experiment_id']=summary.phase+'-'+summary.method.str.replace('/','-',regex=False)+'-'+summary.validation_protocol
    summary['status']='measured'
    oracle=summary[(summary.phase=='T005')&summary.method.str.endswith('/oracle')].copy()
    oracle['micro']=oracle.method.str.split('/').str[0]
    oracle=oracle.set_index(['micro','validation_protocol']).mean_MAE
    summary['micro_method']=summary.method.str.split('/').str[0].where(summary.phase.isin(['T005','T005_raw']), 'v6')
    summary.loc[summary.method.eq('median_uniform'),'micro_method']='uniform'
    summary['oracle_MAE']=summary.set_index(['micro_method','validation_protocol']).index.map(oracle)
    summary['oracle_MAE']=summary.oracle_MAE.where(~summary.phase.eq('T007'))
    hypotheses={'T005':'Propensión con tasa fija','T005_raw':'Calibración y discriminación sin corregir',
        'T006':'Ancla histórica robusta','T006_sensitivity':'Sensibilidad retrospectiva de tasa',
        'T007':'Mediana de mezcla ante shock','T008':'Integración de tasa y composición'}
    summary['hypothesis']=summary.phase.map(hypotheses)
    summary['model']=summary.method
    summary['macro_method']=summary.method.str.split('/').str[-1].where(summary.phase.ne('T005_raw'))
    summary['calibration']='none fitted on validation'
    summary['reconciliation']=np.where(summary.phase.isin(['T005','T006','T006_sensitivity']),'logistic offset',None)
    summary['runtime']=np.nan  # Per-fold/family runtime, not an isolated per-arm timing.
    summary['decision']=np.where(summary.phase.isin(['T005','T006_sensitivity','T005_raw']),'diagnostic','benchmark')
    summary['reason']='Only three rolling months; no fresh holdout'
    decisions={('T008','v6'):('primary','Retain reference; no stable improvement in historical or synthetic comparisons'),
               ('T008','median_uniform'):('fallback','Robust to unavailable features; no shock forecasting claim'),
               ('T006','huber'):('research','Improvement confined to already examined August'),
               ('T008','ensemble_v6'):('not promoted','Marginal or absent gains at identical macro rate')}
    for (phase,method),(decision,reason) in decisions.items():
        summary.loc[summary.phase.eq(phase)&summary.method.eq(method),['decision','reason']]=[decision,reason]
    summary.loc[summary.phase.eq('T007'),['decision','reason']]=['not promoted','Scenario weights not identified']
    write(summary,a.out/'experiment_master.csv')
    panel=summary[(summary.validation_protocol=='rolling') & summary.phase.eq('T008')].sort_values('J')
    print(panel[['method','MAE_Jun','MAE_Jul','MAE_Aug','mean_MAE','J']].round(2).to_string(index=False))
    raw=summary[summary.validation_protocol.eq('rolling') & summary.MAE_Jun.notna() &
                summary.phase.isin(['T006','T008','T007'])].copy()
    for phase,name in [('T006','median'),('T006','v6')]:
        raw=raw[~(raw.phase.eq(phase)&raw.method.eq(name))]  # same action as integrated reference
    ids=raw.phase+' '+raw.method
    raw['frontier_mean_worst']=[not ((raw.mean_MAE<=r.mean_MAE)&(raw.worst_MAE<=r.worst_MAE)&
                                ((raw.mean_MAE<r.mean_MAE-1e-8)|(raw.worst_MAE<r.worst_MAE-1e-8))).any()
                                for _,r in raw.iterrows()]
    write(raw[['phase','method','mean_MAE','worst_MAE','J','frontier_mean_worst','stress_score']],a.out/'pareto.csv')
    fig,ax=plt.subplots(figsize=(8,5),layout='constrained')
    ax.scatter(raw.mean_MAE,raw.worst_MAE,c=np.where(raw.frontier_mean_worst,'#008080','#9ea9b5'))
    for (_,r),name in zip(raw.iterrows(),ids):
        if r.frontier_mean_worst or r.method in ('v6','median_uniform'):
            ax.annotate(name,(r.mean_MAE,r.worst_MAE),xytext=(5,5),textcoords='offset points',fontsize=8)
    ax.set(xlabel='MAE rolling medio',ylabel='Peor MAE rolling',title='Frontera descriptiva media–máximo')
    fig.savefig(a.out/'pareto.png',dpi=155); plt.close(fig)

    fig,axes=plt.subplots(2,2,figsize=(11,8),layout='constrained')
    v=folds[(folds.phase=='T008') & (folds.method=='v6') & (folds.validation_protocol=='rolling')]
    axes[0,0].plot(v.month,100*v.actual_rate,'o-',label='Observada')
    axes[0,0].plot(v.month,100*v.rate,'o-',label='TADQ v6'); axes[0,0].legend(); axes[0,0].set_ylabel('Prevalencia (%)')
    panel.set_index('method')[['MAE_Jun','MAE_Jul','MAE_Aug']].plot.barh(ax=axes[0,1],title='MAE rolling (clientes)')
    sub=folds[(folds.phase=='T006_sensitivity') & (folds.validation_protocol=='rolling')].copy()
    sub['pp']=sub.method.str.extract(r'_([+-][\d.]+)pp')[0].astype(float)
    for name,d in sub.groupby('month'):
        d=d.sort_values('pp'); axes[1,0].plot(d.pp,d.mae,label=name)
    axes[1,0].set(xlabel='Error de prevalencia (pp)',ylabel='MAE'); axes[1,0].legend()
    pivot=s.groupby(['scenario','method']).regret.mean().unstack().sort_values('v6',ascending=False).head(10)
    im=axes[1,1].imshow(pivot,aspect='auto',cmap='YlOrRd')
    axes[1,1].set_xticks(range(len(pivot.columns)),pivot.columns,rotation=20)
    axes[1,1].set_yticks(range(len(pivot.index)),pivot.index)
    axes[1,1].set_title('Regret medio por escenario'); fig.colorbar(im,ax=axes[1,1])
    fig.savefig(a.out/'benchmark.png',dpi=155)
    plt.close(fig)


if __name__=='__main__': main()
