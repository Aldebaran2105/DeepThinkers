"""Package two locally verified candidates after an independent refit."""
import json
import shutil
import os
from pathlib import Path

from tadq.data import sha
from tadq.delivery import validate_csv


def main():
    root=Path('artifacts/final_competitive_research'); a=root/'delivery-a'; b=root/'delivery-b'
    ma,mb=[json.loads((p/'delivery_manifest.json').read_text()) for p in (a,b)]
    assert ma['selection_sha256']==mb['selection_sha256']==sha(Path('configs/final_competitive_research/delivery_selection.json'))
    assert ma['inputs']==mb['inputs'] and ma['results']==mb['results']
    adaptive=ma['results']['ebm_cap']; x,y=[p/adaptive['file'] for p in (a,b)]
    assert sha(x)==sha(y)==adaptive['sha256']
    v7=Path('submissions/tadq_v7_primary.csv'); v6=Path('submissions/final_primary.csv')
    assert sha(v7)=='9f7718ebe87697138f6caa9208ca84c581f38ecec0335bf79a8d447db22928a3'
    assert sha(v6)=='f447a7a37f853b1acb6da32860d869fbb02bc3902688411bd6f043540bc35a26'
    for f in (x,v7): validate_csv(f,Path('datos/plantilla_envio_reto3.csv'),Path('datos/mapa_lotes_reto3.csv'))
    dest=Path('artifacts/FINAL_COMPETITION_UPLOAD'); dest.mkdir()
    for f,n in [(x,x.name),(v7,'DeepThinkers_TADQ_v7_Conservador.csv')]:
        shutil.copyfile(f,dest/n); assert sha(f)==sha(dest/n)
    (root/'reproduction.json').write_text(json.dumps(dict(independent_refit=True,adaptive=adaptive,v7_sha256=sha(v7),submitted=False),indent=2))
    os.startfile(str(dest.resolve()))


if __name__=='__main__': main()
