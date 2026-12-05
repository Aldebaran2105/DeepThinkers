"""Frozen experimental seg_cap export, never submits."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

import max_segment as ms
from tadq.data import LOT, VALUE, load_competition, sha
from tadq.delivery import counts, validate_csv

LOCK=Path('configs/final_predictive_attack/seg_cap.json')
NAME='DeepThinkers_RFF_Segmented.csv'


def freeze():
    original=json.loads(Path('configs/final_competitive_research/delivery_selection.json').read_text())['sha256']
    previous=json.loads(Path('artifacts/grand_final/v2/manifest.json').read_text())['verified_frozen_hashes']
    assert all(sha(Path(k))==v for k,v in (original|previous).items())
    paths=[*ms.CONFIGS,ms.CFG,ms.REV_CFG,ms.RESEARCH,Path(__file__),Path('scripts/max_segment.py'),
           Path('scripts/grand_final_advantage_models.py'),Path('scripts/grand_final_research.py'),
           Path('experiments/predictive_breakthrough/panel/folds.csv')]
    LOCK.parent.mkdir(parents=True,exist_ok=True)
    with LOCK.open('x',encoding='utf-8') as fd:
        json.dump(dict(method='seg_cap',status='experimental_only',historical_evidence='121.28 rolling / 173.27 embargo / 18.64 normal',
                       sha256=original|previous|{p.as_posix():sha(p) for p in paths}),fd,indent=2)


def run(out):
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    lock=json.loads(LOCK.read_text()); assert lock['method']=='seg_cap'
    assert all(sha(Path(k))==v for k,v in lock['sha256'].items())
    screen,v7,fr,views,ebm=[json.loads(p.read_text()) for p in ms.CONFIGS]
    cfg,rev,rep=[json.loads(p.read_text()) for p in (ms.CFG,ms.REV_CFG,ms.RESEARCH)]
    tr,va,fields,lots=load_competition(ms.DATA,fr['competition']); assert va[ms.DATE].dt.strftime('%Y-%m').eq('2025-09').all()
    b=ms.fit(tr,fields,v7,views['views'],ebm,fr['seed']); ref=ms.train_refs(tr,fields,b,views,fr['seed'],cfg)
    ix=[b['d']['nums'].index(c) for c in rep['latent_fields']]; h=ms.matrix(b['d'],tr)[0][:,ix]; y=tr[ms.Y].to_numpy()
    joint=ix,[ms.gmm(h[y==c],rev['seeds'][0],rev['components'],rev['max_rows']) for c in (0,1)]
    infer=lambda f:ms.predict(b,f,ref,screen,cfg,joint)[0]['seg_cap']
    p=infer(va); assert np.isfinite(p).all() and ((p>=0)&(p<=1)).all()
    template=ms.DATA/'plantilla_envio_reto3.csv'; mapping=ms.DATA/'mapa_lotes_reto3.csv'
    sheet=pd.read_csv(template,dtype={LOT:'string'}); assert len(sheet)==20
    c=counts(p,lots,sheet[LOT]); np.testing.assert_array_equal(c,counts(infer(va.iloc[::-1])[::-1],lots,sheet[LOT]))
    out.mkdir(parents=True); dest=out/NAME
    sheet.assign(**{VALUE:c}).to_csv(dest,index=False,mode='x',lineterminator='\n'); validate_csv(dest,template,mapping)
    (out/'manifest.json').write_text(json.dumps(dict(csv_sha256=sha(dest),lock_sha256=sha(LOCK),total=int(c.sum()),rate=float(p.mean()),
        inputs={n:sha(ms.DATA/n) for n in ('entrenamiento.csv','prueba.csv','diccionario.xlsx',mapping.name,template.name)}),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--freeze',action='store_true');p.add_argument('--out',type=Path)
    a=p.parse_args(); freeze() if a.freeze else run(a.out)
