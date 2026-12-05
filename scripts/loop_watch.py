"""Offline wait/audit mode: no model, network, uploads, or implicit training."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import time


BASE = Path('reports/autonomous_final_loop')
STOP = BASE/'STOP_REQUESTED'
LIMA = timezone(timedelta(hours=-5))
FROZEN = {
    'submissions/final_primary.csv':'f447a7a37f853b1acb6da32860d869fbb02bc3902688411bd6f043540bc35a26',
    'artifacts/FINAL_COMPETITION_UPLOAD/DeepThinkers_EBM_RFF_Mediana_Acotada.csv':'d766793e89c9ea9816ae61c24a27723933bb2f525d8c97feb0c8a5754bd7ac82',
    'artifacts/FINAL_COMPETITION_UPLOAD/DeepThinkers_TADQ_v7_Conservador.csv':'9f7718ebe87697138f6caa9208ca84c581f38ecec0335bf79a8d447db22928a3',
    'artifacts/FINAL_PREDICTIVE_ATTACK_UPLOAD/DeepThinkers_RFF_Segmented.csv':'fedcedd8e0ae0889ffbcffff7d4e57d403f0742e4887805992fd67a858381cb4',
}


def audit():
    return [p for p, digest in FROZEN.items() if not Path(p).is_file() or hashlib.sha256(Path(p).read_bytes()).hexdigest()!=digest]


def watch():
    check_at = 0
    deadline = datetime(2026,12,4,17,tzinfo=LIMA)
    while True:
        now = datetime.now(LIMA)
        reasons = (['user_stop'] if STOP.exists() else []) + (['safety_cutoff'] if now>=deadline else [])
        if reasons or time.monotonic()>=check_at:
            errors = audit()
            reasons += ['frozen_hash_mismatch'] if errors else []
            row = dict(time_lima=now.isoformat(),state='stopped' if reasons else 'audit_wait',reasons=reasons,
                       hash_mismatches=errors,next_review_min=15 if not reasons else None,
                       research_resumed=False)
            with (BASE/'watch.jsonl').open('a',encoding='utf-8') as f:
                f.write(json.dumps(row)+'\n')
            if reasons:
                break
            check_at = time.monotonic()+900
        time.sleep(10)


if __name__=='__main__':
    watch()
