from pathlib import Path
import importlib.util

import joblib
import pandas as pd

from tadq.data import DATE, ID, LOT, VALUE


def test_local_inference_with_unequal_lots(tmp_path):
    from argparse import Namespace

    spec = importlib.util.spec_from_file_location('frozen_pipeline', Path('scripts/frozen_pipeline.py'))
    pipeline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pipeline)
    path = lambda name: tmp_path / name
    joblib.dump(dict(selected='E000_median', baselines={'median': .5}, features=['x'],
                     models={}, target_month='2025-05'), path('artifact.joblib'))
    pd.DataFrame({ID: list('abcde'), DATE: ['2025-05-31'] * 5, 'x': range(5)}).to_csv(path('x.csv'), index=False)
    pd.DataFrame({ID: list('edcba'), LOT: ['b', 'b', 'b', 'a', 'a']}).to_csv(path('m.csv'), index=False)
    pd.DataFrame({LOT: ['b', 'a'], VALUE: [0, 0]}).to_csv(path('t.csv'), index=False)
    pipeline.inference(Namespace(artifact=path('artifact.joblib'), input=path('x.csv'), lot_map=path('m.csv'),
                                 template=path('t.csv'), output=path('out.csv'), competition=False))
    out = pd.read_csv(path('out.csv'))
    assert out.to_dict('list') == {LOT: ['b', 'a'], VALUE: [1, 1]}
