import random
from datetime import UTC, datetime, time

import numpy as np

from app.modules.occupancy.kalman import KalmanState, update
from app.modules.simulation.engine import (MEASUREMENT_MATRIX, BranchWorld, Ticket,
                                          arrival_probability_for_branch, kalman_measurement_vector,
                                          business_hours_open, observe, sensor_health,
                                          wavetec_observation)


def test_seeded_latent_state_and_observation_are_reproducible():
    def sample():
        world = BranchWorld(20, 3, random.Random(42))
        values = [world.advance() for _ in range(8)]
        measurements = [observe(world, values[-1]) for _ in range(3)]
        return values, measurements

    assert sample() == sample()


def test_sensor_contract_is_explicit_mock_and_partial_when_invalid():
    world = BranchWorld(10, 2, random.Random(9))
    observation = observe(world, world.advance())
    assert observation["source_mode"] == "MOCK"
    assert observation["measurement"] == "N=q+a+b"
    assert observation["synthetic"] is True
    if not observation["valid"]:
        assert observation["observed"] is None


def test_queue_and_camera_views_share_one_latent_snapshot():
    world = BranchWorld(1, 0, random.Random(123))
    active_before = len(world.tickets)
    latent = world.advance(arrival_probability=1)
    yolo = observe(world, latent)
    wavetec = wavetec_observation(latent, scenario="surge", tick=7)
    assert latent["physical"] == world.physical
    assert wavetec["waiting_tickets"] == latent["tickets_waiting"]
    assert wavetec["virtual_tickets"] == latent["virtual_tickets"]
    assert wavetec["completed_tickets"] == latent["completed_delta"]
    assert wavetec["started_delta"] == latent["started_delta"] == 1
    assert wavetec["source_mode"] == yolo["source_mode"] == "MOCK"
    assert wavetec["virtual_tickets"] <= wavetec["waiting_tickets"]
    assert (latent["tickets_total_active"] == active_before + latent["started_delta"]
            - latent["completed_delta"] - latent["abandoned_delta"])


def test_disconnected_sensor_is_offline_and_does_not_count_as_observation():
    class DisconnectedRng:
        @staticmethod
        def uniform(low, high):
            return 0.9 if low < 1 else 100

        @staticmethod
        def random():
            return 0.0

    world = BranchWorld(10, 1, DisconnectedRng())
    measurement = observe(world, {"physical": 4, "waiting": 2, "serving": 1})
    assert not measurement["connected"]
    assert not measurement["valid"]
    assert measurement["observed"] is None
    assert sensor_health(connected=False, valid=False, valid_observations=6) == "OFFLINE"
    assert sensor_health(connected=True, valid=False, valid_observations=5) == "WARMING_UP"
    assert sensor_health(connected=True, valid=True, valid_observations=6) == "HEALTHY"
    assert sensor_health(connected=True, valid=False, valid_observations=6) == "DEGRADED"


def test_ticket_lifecycle_tracks_completions_and_abandonments():
    world = BranchWorld(100, 3, random.Random(17))
    for _ in range(500):
        state = world.advance()
        assert state["tickets_in_service"] <= state["staff"]
    assert world.completed_total > 0
    assert world.abandoned_total > 0


def test_occupancy_is_not_clipped_to_branch_capacity():
    world = BranchWorld(1, 0, random.Random(22))
    for _ in range(30):
        latent = world.advance(arrival_probability=1)
    assert latent["physical"] > world.capacity


def test_kalman_measurement_matrix_and_partial_channels():
    np.testing.assert_array_equal(MEASUREMENT_MATRIX, [[1, 1, 1], [1, 0, 0], [0, 1, 0]])
    z = kalman_measurement_vector(None, {
        "physical_waiting_tickets": 2, "physical_serving_tickets": None,
    })
    assert np.isnan(z[0]) and z[1] == 2 and np.isnan(z[2])
    prior = KalmanState(np.array([1., 1., 1.]), np.eye(3))
    posterior = update(prior, z, MEASUREMENT_MATRIX, np.eye(3), count_update=False)
    assert posterior.updates == 0
    assert posterior.mean[0] > 1
    assert np.all(np.isfinite(posterior.mean))


def test_companion_arithmetic_and_virtual_waiting_exclusion():
    class QuietRng:
        @staticmethod
        def random():
            return 0.99

    world = BranchWorld(1, 1, QuietRng(), tickets=[
        Ticket(state="waiting", companions=2),
        Ticket(state="waiting", virtual=True),
        Ticket(state="serving", companions=1),
    ])
    latent = world.advance(arrival_probability=0)
    queue = wavetec_observation(latent, scenario="steady", tick=0,
                                waiting_error_sd=0, serving_error_sd=0)
    z = kalman_measurement_vector({"N": latent["physical"]}, queue)
    q, a, b = latent["physical_waiting_tickets"], latent["physical_serving_tickets"], latent["companions"]
    assert latent["virtual_tickets"] == 1
    assert latent["physical"] == q + a + b == 5
    np.testing.assert_array_equal(z, [5, 1, 1])


def test_wavetec_measurement_noise_is_configurable_and_seeded():
    latent = {"physical_waiting_tickets": 4, "physical_serving_tickets": 2,
              "tickets_waiting": 5, "tickets_in_service": 2, "completed_delta": 0,
              "staff": 3, "average_wait_seconds": 10, "average_service_seconds": 5,
              "virtual_tickets": 1}
    exact = wavetec_observation(latent, scenario="steady", tick=1,
                                waiting_error_sd=0, serving_error_sd=0)
    assert exact["physical_waiting_tickets"] == 4
    assert exact["physical_serving_tickets"] == 2
    noisy_a = wavetec_observation(latent, scenario="steady", tick=1,
                                  waiting_error_sd=2, serving_error_sd=3,
                                  rng=random.Random(31))
    noisy_b = wavetec_observation(latent, scenario="steady", tick=1,
                                  waiting_error_sd=2, serving_error_sd=3,
                                  rng=random.Random(31))
    assert noisy_a == noisy_b
    assert (noisy_a["physical_waiting_tickets"] != 4
            or noisy_a["physical_serving_tickets"] != 2)


def test_branch_arrival_profiles_are_stable_and_overridable():
    assert arrival_probability_for_branch("LIM-001", 0) == 0.18
    assert arrival_probability_for_branch("LIM-002", 1) == 0.98
    assert arrival_probability_for_branch("A", 1, {"A": 0.63}) == 0.63
    with np.testing.assert_raises(ValueError):
        arrival_probability_for_branch("A", 0, {"A": 1.1})


def test_default_profiles_create_congested_and_idle_branch_trajectories():
    busy = BranchWorld(40, 1, random.Random(11))
    idle = BranchWorld(40, 1, random.Random(12))
    for _ in range(120):
        busy_state = busy.advance(arrival_probability=arrival_probability_for_branch("LIM-002", 1))
        idle_state = idle.advance(arrival_probability=arrival_probability_for_branch("LIM-001", 0))
    assert busy_state["tickets_total_active"] > idle_state["tickets_total_active"]


def test_staffing_recommendation_proposes_only_supported_feasible_move():
    from app.modules.optimization.service import optimize_staffing

    result = optimize_staffing({
        "branches": [
            {"id": "idle", "available_staff": 3, "min_staff": 1,
             "demand": 0, "capacity": 40},
            {"id": "busy", "available_staff": 2, "min_staff": 1,
             "demand": 30, "capacity": 50},
        ],
        "transfers": [{"origin": "idle", "target": "busy", "max_staff": 1,
                       "travel_minutes": 10, "cost": 1}],
        "horizon_minutes": 60, "units_per_staff": 10, "budget": 10,
        "value_per_served_unit": 5,
    })
    assert result["status"] == "proposed"
    assert result["requires_human_approval"]
    assert result["transfers"] == [{"origin": "idle", "target": "busy", "max_staff": 1,
                                    "travel_minutes": 10, "cost": 1, "staff": 1}]
    assert result["optimized"]["staff_by_branch"] == {"idle": 2, "busy": 3}


def test_simulated_staff_for_recommendations_uses_current_status():
    from types import SimpleNamespace

    from app.modules.simulation.service import _available_staff

    assert _available_staff(SimpleNamespace(staff_present=0)) == 0
    assert _available_staff(SimpleNamespace(staff_present=2)) == 2
    assert _available_staff(SimpleNamespace(staff_present=None)) == 0


def test_business_hours_gate_arrivals_with_utc_boundaries():
    opening, closing = time(9), time(17)
    assert not business_hours_open(datetime(2026, 1, 1, 8, 59, tzinfo=UTC), opening, closing)
    assert business_hours_open(datetime(2026, 1, 1, 9, 0, tzinfo=UTC), opening, closing)
    assert not business_hours_open(datetime(2026, 1, 1, 17, 0, tzinfo=UTC), opening, closing)
    world = BranchWorld(10, 0, random.Random(90))
    world.tickets.append(Ticket())
    outside_hours = world.advance(arrival_probability=0)
    assert outside_hours["started_delta"] == 0
    assert outside_hours["tickets_total_active"] == 1


def test_simulated_value_and_cost_share_scenario_and_proposal_needs_approval():
    from app.modules.optimization.service import optimize_staffing
    from app.modules.simulation.service import _recommendation_content

    base = {
        "branches": [
            {"id": "idle", "available_staff": 3, "min_staff": 1,
             "demand": 0, "capacity": 40},
            {"id": "busy", "available_staff": 2, "min_staff": 1,
             "demand": 30, "capacity": 50},
        ],
        "transfers": [{"origin": "idle", "target": "busy", "max_staff": 1,
                       "travel_minutes": 10, "cost": 20}],
        "horizon_minutes": 60, "units_per_staff": 10, "budget": 100,
        "currency": "PEN",
    }
    conservative = optimize_staffing({**base, "value_per_served_unit": 0.1})
    demo_default = optimize_staffing({**base, "value_per_served_unit": 2.5})
    assert conservative["transfers"] == []
    assert demo_default["transfers"]
    assert conservative["baseline_no_transfer"] == demo_default["baseline_no_transfer"]
    assert demo_default["transfers"][0]["staff"] * demo_default["transfers"][0]["cost"] == 20
    proposal = _recommendation_content(demo_default, 2.5)
    assert proposal["requires_human_approval"] is True
    assert proposal["provenance"]["value_per_served_unit"] == 2.5
    assert proposal["provenance"]["observed_savings_or_profit"] is False
