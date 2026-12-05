import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.special import softmax
from threadpoolctl import threadpool_limits

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from final_jcpot import solve, source_atoms


def test_weighted_entropic_closed_form_for_one_target_atom():
    # With a single column each plan is fixed by h, so no transport solver is needed
    # to compute the optimum independently. Unequal q tests the entropy correction.
    c = np.array([0, 0, 1, 1])
    qs = [np.array([.9, .1, .6, .4]), np.array([.4, .6, .15, .85])]
    costs = [np.array([[0.], [2.], [1.], [.2]]), np.array([[2.], [0.], [1.], [.2]])]
    eps = .7
    free_energy = np.mean([np.bincount(c, weights=q * (m[:, 0] + eps*np.log(q)))
                           for q, m in zip(qs, costs)], axis=0)
    got = solve(costs, [c, c], qs, [1.], eps)
    expected = softmax(-free_energy / eps)
    assert got.converged
    np.testing.assert_allclose(got.proportions, expected, atol=1e-8)
    for coupling, q in zip(got.couplings, qs):
        np.testing.assert_allclose(coupling[:, 0], q * expected[c], atol=1e-8)


def test_recover_label_shift_and_both_marginals_for_two_sources():
    target = np.array([.23, .14, .63])
    c = np.array([0, 0, 1])
    q = np.array([.23/.37, .14/.37, 1.])
    m = np.array([[0., 2., 6.], [2., 0., 6.], [6., 6., 0.]])
    got = solve([m, m+.01], [c, c], [q, q], target, .1)
    assert got.converged
    np.testing.assert_allclose(got.proportions, [.37, .63], atol=1e-6)
    for coupling in got.couplings:
        np.testing.assert_allclose(coupling.sum(axis=0), target, atol=1e-8)
        np.testing.assert_allclose(coupling.sum(axis=1), q*got.proportions[c], atol=1e-8)


def test_non_convergence_and_missing_class_are_not_silently_accepted():
    m = np.array([[0., 1.], [1., 0.], [1., 0.]])
    got = solve([m], [np.array([0, 0, 1])], [[.9, .1, 1.]], [.8, .2], .2, max_iter=1)
    assert not got.converged
    assert got.column_l1 > 1e-2
    with pytest.raises(ValueError, match='Invalid source'):
        solve([m], [np.array([0, 0, 0])], [[.9, .1, 1.]], [.8, .2], .2)


def test_source_atoms_preserve_empirical_mass_within_classes():
    y = np.repeat([0, 1], [9, 7])
    x = np.repeat([0., 1., 2., 3.], [3, 6, 5, 2])[:, None]
    with threadpool_limits(limits=1):
        centers, labels, q = source_atoms(x, y, 4, 2026)
    order = np.argsort(centers[:, 0])
    np.testing.assert_array_equal(labels[order], [0, 0, 1, 1])
    np.testing.assert_allclose(q[order], [3/9, 6/9, 5/7, 2/7])
