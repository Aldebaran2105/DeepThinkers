"""Public data only; retrospective stock seasonality, never a model input."""
import argparse
from pathlib import Path
from urllib.request import urlopen
import json
import numpy as np
import pandas as pd


def series(code, out):
    url=f'https://estadisticas.bcrp.gob.pe/estadisticas/series/api/{code}/json/2010-12/2025-09'
    with urlopen(url, timeout=25) as f:
        data=json.load(f)
    with (out/f'{code}.json').open('x',encoding='utf-8') as f:
        json.dump(data,f)
    months={m:i for i,m in enumerate('Ene Feb Mar Abr May Jun Jul Ago Sep Oct Nov Dic'.split(),1)}
    months['Set']=9
    idx=[f'{r["name"].split(".")[1]}-{months[r["name"].split(".")[0]]:02d}' for r in data['periods']]
    return pd.Series(pd.to_numeric([r['values'][0] for r in data['periods']],errors='coerce'),
                     index=pd.PeriodIndex(idx, freq='M'),name=code)


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);out=p.parse_args().out;out.mkdir(parents=True)
    s=series('PN00533MM',out); rate=series('PN07846NM',out)
    month=s.pct_change(fill_method=None)*100; annual=s.pct_change(12,fill_method=None)*100
    hist=month[month.index.year<=2024].dropna(); centered=hist-hist.groupby(hist.index.year).transform('median')
    median=centered.groupby(centered.index.month).median(); mad=(centered-centered.groupby(centered.index.month).transform('median')).abs().median()
    diag=pd.DataFrame({'median_mom':hist.groupby(hist.index.month).median(),'robust_seasonal_index_pp':median,
                       'n':hist.groupby(hist.index.month).size()})
    shock=(centered-centered.groupby(centered.index.month).transform('median')).abs()>3*1.4826*mad
    diag['shock_fraction']=shock.groupby(shock.index.month).mean()
    diag.to_csv(out/'seasonality.csv',mode='x'); print(diag.loc[7:9].round(3));
    base=pd.DataFrame({'stock':s,'mom_pct':month,'yoy_pct':annual,'tea_short_consumer':rate})
    base.to_csv(out/'monthly.csv',mode='x');print(base.loc['2025-06':'2025-09'].round(3))
    corr=pd.concat([month.rename('stock_mom'),rate.diff().shift(2).rename('rate_change_lag2')],axis=1).loc[:'2024-12'].corr(method='spearman').iloc[0,1]
    print('retrospective lag correlation',corr,'mad',mad)
    with (out/'summary.json').open('x') as f: json.dump(dict(rho_lag2=corr,mad=mad),f)


if __name__=='__main__': main()
