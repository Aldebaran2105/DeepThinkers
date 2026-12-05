"""Flag severely degraded feature coverage; no rate adjustment or automatic export."""
import argparse
import json
from pathlib import Path

import pandas as pd

from tadq.data import CATS, DATE, RESERVED, read_frame


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--data',type=Path,default=Path('datos'))
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    fields=[c for c in pd.read_excel(a.data/'diccionario.xlsx',sheet_name='Diccionario',skiprows=5)['Variable']
            if c not in RESERVED]
    h=read_frame(a.data/'entrenamiento.csv',fields,CATS,True)
    t=read_frame(a.data/'prueba.csv',fields,CATS,False)
    baseline=h[fields].isna().groupby(h[DATE]).mean().max()
    current=t[fields].isna().mean()
    d=(current-baseline).sort_values(ascending=False)
    out={'threshold_missing_increase_pp':5,'maximum_missing_increase_pp':float(100*d.max()),
         'warnings':[{'feature':c,'increase_pp':float(100*x)} for c,x in d.items() if x>.05],
         'interpretation':'Operational review only. Not a regime signal and not a complete drift or quality test.'}
    with a.out.open('x',encoding='utf-8') as f: json.dump(out,f,indent=2)
    print('Missingness-only warnings:',len(out['warnings']))


if __name__=='__main__': main()
