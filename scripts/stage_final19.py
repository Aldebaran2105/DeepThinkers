"""Check frozen files and stage only selected, independently reproduced local CSVs."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from deliver_final19 import ROOT
from deliver_fe50 import FROZEN, MAP, TEMPLATE, validate_csv
from final19 import sha


def verify_previous():
    pins = {Path(p):h for p,h in FROZEN.items()}
    for tag in ('fe50_reproduction','fe_reproduction','feature_fe_reproduction'):
        r = Path('artifacts')/tag
        a = next((r/'a').glob('*.csv')); b = next((r/'b').glob('*.csv'))
        assert a.read_bytes()==b.read_bytes()
        pins[a] = json.loads((r/'a'/'manifest.json').read_text())['sha256']
    assert len(pins)==7
    for p,h in pins.items():
        assert sha(p)==h
        validate_csv(p,TEMPLATE,MAP)
    return set(pins.values())


if __name__=='__main__':
    hashes=verify_previous(); print('7 CSV previos validados')
    keys=sys.argv[1:]; assert len(keys)==len(set(keys))<=3
    if keys:
        stage=Path('artifacts/FINAL19_UPLOAD'); stage.mkdir(exist_ok=True)
        existing=list(stage.glob('*.csv')); assert len(existing)+len(keys)<=3
        for p in existing:
            h=sha(p); assert h not in hashes; hashes.add(h); validate_csv(p,TEMPLATE,MAP)
        targets=[]
        for key in keys:
            r=ROOT/key; a=next((r/'a').glob('*.csv')); b=next((r/'b').glob('*.csv'))
            assert a.read_bytes()==b.read_bytes()
            m=json.loads((a.parent/'manifest.json').read_text()); h=sha(a)
            assert m==json.loads((b.parent/'manifest.json').read_text()) and m['sha256']==h
            assert m['lock_sha256']==sha(r/'lock.json') and m['total']==13524 and h not in hashes
            validate_csv(a,TEMPLATE,MAP); targets.append((a,h)); hashes.add(h)
        temp_root=Path(os.environ['LOCALAPPDATA'])/'Temp'/'opencode'
        stamp=ROOT/'upload_folder.txt'
        if existing:
            tmp=Path(stamp.read_text()); assert tmp.parent==temp_root and tmp.is_dir()
            assert {p.name for p in tmp.iterdir()}=={p.name for p in existing}
            assert all(sha(tmp/p.name)==sha(p) for p in existing)
        else:
            tmp=Path(tempfile.mkdtemp(prefix='DeepThinkers_FINAL19_UPLOAD_',dir=temp_root))
            with stamp.open('x') as f: f.write(str(tmp))
        for a,h in targets:
            with (stage/a.name).open('xb') as f: f.write(a.read_bytes())
            dest=Path(shutil.copy2(a,tmp/a.name)); assert sha(dest)==h
            validate_csv(dest,TEMPLATE,MAP)
            print(a.name,h)
        subprocess.Popen(['explorer.exe',str(tmp)])
        print(tmp)
