"""Delivery figures from manifests and aggregate tables only."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd


def main():
    p=argparse.ArgumentParser()
    for name in ('summary','manifest','scenarios','out'):
        p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True)
    m=json.loads(a.manifest.read_text(encoding='utf-8'))
    c=pd.read_csv(a.summary/'calibration.csv')
    times=pd.read_csv(a.summary/'runtime.csv')
    s=pd.read_csv(a.scenarios)
    fig, axes=plt.subplots(2,2,figsize=(11,8),layout='constrained')
    ax=axes[0,0]
    for method in ('v6','median'):
        ax.plot(list(m['candidates'][method]['counts']),list(m['candidates'][method]['counts'].values()),'o-',label=method)
    ax.set(title='Octubre: conteos estimados',ylabel='Clientes por lote'); ax.tick_params(axis='x',rotation=70); ax.legend()
    ax=axes[0,1]; ax.plot([0,1],[0,1],':',color='.5')
    for month,g in c[(c.validation_protocol=='rolling')&(c.method=='v6')].groupby('month'):
        ax.plot(g.score,g.observed,'o-',label=month)
    ax.set(title='Calibración de v6, fuera de mes',xlabel='Probabilidad media',ylabel='Frecuencia observada'); ax.legend()
    ax=axes[1,0]
    for method,g in s.groupby('method'):
        ax.plot(g.shock_weight,g.weighted_loss,'o-',label=method)
    ax.set(title='Escenarios hipotéticos',xlabel='Peso supuesto del shock (+10 pp)',ylabel='MAE aproximado'); ax.legend(fontsize=7,ncol=2)
    ax=axes[1,1]
    times[times.validation_protocol=='rolling'].set_index('month')[['v6_fit_design_s','spline_s','lightgbm_s','catboost_s','aggregate_huber_s']].plot.bar(ax=ax)
    ax.set(title='Costo de ajuste y scoring por fold',ylabel='Segundos'); ax.legend(fontsize=7,ncol=2)
    fig.savefig(a.out/'delivery.png',dpi=155)
    plt.close(fig)


if __name__=='__main__': main()
