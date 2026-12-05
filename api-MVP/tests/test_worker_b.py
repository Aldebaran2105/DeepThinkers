import numpy as np

from datetime import UTC, datetime, timedelta

from app.modules.occupancy.kalman import KalmanState, sensor_is_fresh, update
from app.modules.queues.router import QueueSimulation, erlang_c, simulate_transient
from scripts.simulate_wavetec import simulate


def test_kalman_partial_missing_observation_and_joseph_covariance():
    state = KalmanState(np.array([5.0, 8.0]), np.eye(2))
    result = update(state, [7.0, np.nan], [[1, 0], [0, 1]], np.eye(2), maximum=6)
    assert result.mean[0] == 6
    assert result.mean[1] == 8
    assert np.allclose(result.covariance, result.covariance.T)
    assert result.updates == 1
    predicted = update(result, [np.nan, np.nan], np.eye(2), np.eye(2))
    assert predicted.updates == 1
    assert result.warmup
    now = datetime.now(UTC)
    assert not sensor_is_fresh(None, now, timedelta(minutes=5))
    assert not sensor_is_fresh(now - timedelta(minutes=10), now, timedelta(minutes=5))
    assert sensor_is_fresh(now, now, timedelta(minutes=5))


def test_erlang_c_stable_unstable_and_no_server():
    stable = erlang_c(4, 3, 2)
    assert stable["stable"] and 0 < stable["probability_wait"] < 1
    assert erlang_c(7, 3, 2)["stable"] is False
    assert erlang_c(1, 3, 0)["mean_wait_hours"] is None


def test_transient_sim_and_mock_stream_are_seed_deterministic():
    params = QueueSimulation(arrival_rate_per_hour=12, service_rate_per_hour_per_advisor=6,
                             active_advisors=2, pending_customers=3, horizon_minutes=60, seed=8)
    assert simulate_transient(params) == simulate_transient(params)
    assert simulate(17, 10) == simulate(17, 10)


def test_transient_does_not_invent_service_when_no_advisors():
    params = QueueSimulation(arrival_rate_per_hour=0, service_rate_per_hour_per_advisor=6,
                             active_advisors=0, pending_customers=4,
                             horizon_minutes=30, seed=11)
    result = simulate_transient(params)
    assert result["served"] == 0
    assert result["remaining_waiting"] == 4
    assert result["mean_wait_minutes"] is None
