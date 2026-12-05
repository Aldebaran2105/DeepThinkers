"""Metadata inventory and moment feasibility, never scored against TARGET."""
import argparse
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd

from competitive import load
from tadq.data import CATS, DATE, read_frame, sha


def classify(c, desc):
    c=str(c); s=desc.lower(); m=re.search(r'(?:ult|_)(\d+)m\b',c.lower())
    window=m[1]+'M' if m else ('toda historia' if 'ulttotal' in c.lower() or 'toda su historia' in s else 'no especificada')
    universe='ENT' if '_ENT' in c or c.endswith('ENT') else ('RCC/SF' if 'RCC' in c or 'sistema financiero' in s else 'cliente/no especificado')
    if c in {'FECHA','TARGET'}: kind='metadato'; unit='fecha' if c== 'FECHA' else 'binario'
    elif c in CATS: kind='categoría ordinal' if c.startswith('PEOR') else 'categoría';unit='categoría'
    elif c.startswith('ANTIG'): kind='antigüedad';unit='meses'
    elif 'STDDEV' in c: kind='desviación';unit='S/ (saldo)'
    elif 'COEF_VAR' in c or 'RATIO' in c or 'ENTRE' in c or c=='SOW_ENT' or c=='AVANCE_CUO_TOT': kind='ratio';unit='adimensional'
    elif c.startswith('NROENT') or 'NRO_PRODUCTOS' in c: kind='conteo distinto';unit='entidades/productos'
    elif 'PROM' in c: kind='promedio';unit='S/' if 'saldo' in s or 'monto' in s else ('meses' if 'plazo' in s else 'no confirmada')
    elif 'máxim' in s or 'mínim' in s or 'peor' in s: kind='extremo';unit='meses/cuotas/%, según definición'
    elif c.startswith('NRO_'): kind='conteo';unit='meses' if 'MESES' in c else 'eventos/créditos'
    elif c=='MONTO_DESEMBOLSADO_ENT': kind='suma';unit='S/'
    elif 'saldo' in s or c in ('INGRESO','MTOUSO_TARJETA_RCC'): kind='saldo/monto puntual';unit='S/'
    else: kind='otra';unit='años' if c=='EDAD' else 'no confirmada'
    compatibility='sin par aditivo certificado'
    if 'STDDEV' in c or 'COEF_VAR' in c: compatibility='STDDEV/CV misma ventana: media implícita solo si CV y denominador compatibles'
    if 'SALDO_CMAC' in c: compatibility='puntual vs promedio; no es suma de saldos, T003 ya evaluó diferencia'
    return dict(variable=c,description=desc,kind=kind,unit=unit,window=window,universe=universe,compatibility=compatibility)


def moment_screen(f,k,j):
    sd=lambda n:f[f'SALDO_STDDEV_ENT_ULT{n}M']
    cv=lambda n:f[f'SALDO_COEF_VAR_ENT_ULT{n}M']
    valid=(sd(k)>0)&(sd(j)>0)&(cv(k)>0)&(cv(j)>0)
    a,b,sa,sb=[x[valid].astype(float) for x in (sd(k)/cv(k),sd(j)/cv(j),sd(k),sd(j))]
    old=(j*b-k*a)/(j-k)
    # Both conventions under full windows and common CV scaling of exactly one.
    sse_pop=j*sb**2-k*sa**2-k*(j-k)/j*(a-old)**2
    sse_sample=(j-1)*sb**2-(k-1)*sa**2-k*(j-k)/j*(a-old)**2
    return dict(n=len(f),valid=int(valid.sum()),negative_mean=float((old<0).mean()),
                negative_sse_population=float((sse_pop < -1e-6).mean()),negative_sse_sample=float((sse_sample < -1e-6).mean()),
                ratio_cv_implied_quantiles=np.quantile(a/b,[.01,.5,.99]).tolist())


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args();data=Path('datos')
    book=pd.read_excel(data/'diccionario.xlsx',skiprows=5); tr,fields=load(data)
    test=read_frame(data/'prueba.csv',fields,CATS,False)
    audit=pd.DataFrame([classify(c,d) for c,d in zip(book.Variable,book['Descripción'])])
    audit.loc[audit.variable.eq('PEOR_ATRASO_RCC'),'unit']='días'
    audit.loc[audit.variable.eq('AVANCE_MONTO_MAX'),'unit']='% de amortización'
    audit.loc[audit.variable.str.startswith('TASA'),'unit']='tasa; escala no certificada'
    audit['availability']='corte declarado; rezagos y metodología no certificados'
    a.out.mkdir(parents=True); audit.to_csv(a.out/'inventory.csv',index=False,mode='x')
    rows=[dict(month=str(m.date()),recent=k,long=j,**moment_screen(f,k,j)) for m,f in pd.concat([tr,test]).groupby(DATE) for k,j in ((6,12),(12,24))]
    pd.DataFrame(rows).to_csv(a.out/'moment_checks.csv',index=False,mode='x')
    (a.out/'fingerprints.json').write_text(json.dumps({str(f):sha(f) for f in [Path(__file__),data/'diccionario.xlsx',data/'entrenamiento.csv',data/'prueba.csv']},indent=2))
    print(len(audit),'variables; varianzas negativas hipotéticas:',round(min(r['negative_sse_population'] for r in rows),4),round(max(r['negative_sse_population'] for r in rows),4))


if __name__=='__main__': main()
