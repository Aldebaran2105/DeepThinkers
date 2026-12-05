"""Summarize Grand Final evidence and verify prior delivery without refitting."""
import argparse
import hashlib
import importlib.metadata as metadata
import json
import platform
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd


def sha(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def audit(out, research, tables):
    ex = Path('experiments/grand_final')
    previous = Path('experiments/final_competitive_research')
    delivery = Path('artifacts/final_competitive_research')
    selection = Path('configs/final_competitive_research/delivery_selection.json')
    pins = json.loads(selection.read_text())['sha256']
    assert all(sha(Path(path)) == expected for path, expected in pins.items()), 'Dependencia congelada modificada'
    a, b = [json.loads((delivery/f'delivery-{k}/delivery_manifest.json').read_text()) for k in ('a','b')]
    assert a['selection_sha256'] == b['selection_sha256'] == sha(selection)
    assert a['results'] == b['results'] and a['inputs'] == b['inputs']
    frozen = {delivery/f'delivery-{k}/model.joblib': m['model_sha256'] for k,m in [('a',a),('b',b)]}
    for k in ('a','b'):
        frozen[delivery/f'delivery-{k}'/a['results']['ebm_cap']['file']] = a['results']['ebm_cap']['sha256']
    upload = Path('artifacts/FINAL_COMPETITION_UPLOAD')
    principal = upload/a['results']['ebm_cap']['file']
    backup = upload/'DeepThinkers_TADQ_v7_Conservador.csv'
    frozen[principal] = a['results']['ebm_cap']['sha256']
    frozen[backup] = pins['submissions/tadq_v7_primary.csv']
    assert all(sha(path) == expected for path, expected in frozen.items())
    for path, total in [(principal, 13524), (backup, 13319)]:
        table = pd.read_csv(path)
        assert list(table.columns) == ['ID_LOTE','TOTAL_ESTIMADO']
        assert set(table.ID_LOTE) == {f'L{i:02d}' for i in range(1,21)} and len(table)==20
        counts = table.TOTAL_ESTIMADO
        assert pd.api.types.is_integer_dtype(counts) and (counts>=0).all() and counts.sum()==total
    history = pd.read_csv(previous/'experiment_master.csv')
    hist = history[history.method.isin(['v6','rff10','cap','direct','ebm_cap','ebm_att_logit']) |
                   ((history.method=='v7')&(history.branch=='portfolio'))]
    folds = pd.read_csv(research/'fold_metrics.csv')
    assert not folds.duplicated(['method','month','protocol']).any()
    assert folds.groupby('method').size().eq(5).all()
    base = pd.read_csv(previous/'portfolio/fold_metrics.csv')
    key = ['method','protocol','month']
    check = folds[folds.method.isin(['v7','ebm_cap'])].merge(base, on=key, validate='one_to_one')
    assert len(check)==10
    np.testing.assert_allclose(check.mae_x, check.mae_y, rtol=0, atol=1e-8)
    summary = folds.groupby(['method','protocol']).mae.mean().unstack()
    summary['normal'] = folds.query("protocol=='rolling' and month!='2025-07'").groupby('method').mae.mean()
    summary['oracle'] = folds.query("protocol=='rolling'").groupby('method').oracle_mae.mean()
    v = summary.to_numpy()
    mask = [not np.any(np.all(v<=r+1e-8, axis=1)&np.any(v<r-1e-8, axis=1)) for r in v]
    out.mkdir(parents=True, exist_ok=True)
    tables.mkdir(parents=True, exist_ok=True)
    for name, table, index in [('historical_audit',hist,False), ('experiment_master',summary,True),
                               ('pareto_candidates',summary.loc[mask],True), ('fold_metrics',folds,False)]:
        table.to_csv(tables/(name+'.csv'), index=index, mode='x')
    paths = [*Path('configs/grand_final').glob('*.json'), *Path('scripts').glob('grand_final_*.py'),
             Path('tests/test_grand_final.py'), Path('requirements-win-py312.txt'), selection,
             *Path('reports/grand_final').glob('*.md'), *research.glob('*.csv'),
             *(ex/'decisions-v2').glob('*.csv'), *ex.glob('*.csv'), *tables.glob('*.csv'),
             previous/'portfolio/fold_metrics.csv', delivery/'reproduction.json',
             *Path('BASES-DATATHON').glob('*.pdf'), *Path('GUIAS').glob('*.pdf')]
    # interpret-core is vendored in the original environment; query its distribution metadata there.
    vendored = list(metadata.distributions(path=['artifacts/acceleration/deps-ebm']))
    manifest = dict(base_git=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
                    worktree_not_fully_tracked=True, python=platform.python_version(), system=platform.system(),
                    dependencies={d:metadata.version(d) for d in ('numpy','pandas','scipy','scikit-learn','joblib','pytest','openpyxl')},
                    vendored={d.metadata['Name']:d.version for d in vendored},
                    validated_prior_delivery=True, no_official_refit_in_grand_final=True,
                    frozen_hashes={p.as_posix():h for p,h in frozen.items()},
                    sha256={p.as_posix():sha(p) for p in sorted(set(paths))})
    with (out/'reproducibility_manifest.json').open('x',encoding='utf-8') as f:
        json.dump(manifest,f,indent=2,ensure_ascii=False)
    print(summary.round(4).to_string())


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--research', type=Path, required=True)
    p.add_argument('--tables', type=Path, required=True)
    args = p.parse_args()
    audit(args.out,args.research,args.tables)
