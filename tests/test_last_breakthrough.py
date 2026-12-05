import numpy as np


def test_bridge_rank_and_failure_modes(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from last_breakthrough import synthetic
    rows={r['world']:r for r in synthetic()}
    assert abs(rows['pure']['estimate']-rows['pure']['truth'])<.001
    assert rows['weak']['ratio']<.02 and rows['one_domain']['ratio']==0
    assert rows['proxy_drift']['rmse']<.001 and abs(rows['proxy_drift']['estimate']-rows['proxy_drift']['truth'])>.05
    assert rows['pure']['estimate']==rows['invisible']['estimate']


def test_exposure_offset_has_fixed_coefficient(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from last_breakthrough import days,intensity
    assert [days(f'2025-{m:02}') for m in range(5,10)]==[30,31,31,30,31]
    p=intensity(-1.5)
    assert np.isclose(intensity(-1.5+np.log(31/30)),1-(1-p)**(31/30))
