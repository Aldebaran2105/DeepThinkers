"""Synthetic sanity benchmark only; it is not empirical sensor validation."""

import numpy as np

from app.modules.occupancy.kalman import KalmanState, update


def main() -> None:
    state = KalmanState(np.array([10.0]), np.array([[4.0]]))
    for value in (11.0, 12.0, np.nan, 13.0):
        state = update(state, [value], [[1.0]], [[1.0]], process_covariance=[[0.2]], maximum=100)
    print({"source": "synthetic", "state": state.mean.tolist(), "covariance": state.covariance.tolist(),
           "updates": state.updates, "not_empirical_validation": True})


if __name__ == "__main__":
    main()
