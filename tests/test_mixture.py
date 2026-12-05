import pytest

from tadq.research.mixture import compatible_prevalence


def test_identifiable_and_sensitivity():
    m = compatible_prevalence([[1, 0], [0, 1]], [0, 1], [.7, .3], .1)
    assert m['l1_error'] == pytest.approx(0)
    assert m['low'] == pytest.approx(.25)
    assert m['high'] == pytest.approx(.35)


def test_ambiguous_despite_perfect_fit():
    m = compatible_prevalence([[.5, .5], [.5, .5]], [0, 1], [.5, .5], 0)
    assert m == {'l1_error': 0, 'low': 0, 'high': 1, 'midpoint': .5}
