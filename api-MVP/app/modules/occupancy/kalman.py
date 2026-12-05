"""Linear Kalman filter utilities; sensor fusion is conditional on observed, fresh channels."""

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np


@dataclass
class KalmanState:
    mean: np.ndarray
    covariance: np.ndarray
    updates: int = 0
    warmup_measurements: int = 6

    @property
    def warmup(self) -> bool:
        return self.updates < self.warmup_measurements


def sensor_is_fresh(observed_at: datetime | None, now: datetime, max_age: timedelta) -> bool:
    """Missing/future/over-age timestamps are rejected rather than treated as zero readings."""
    if observed_at is None:
        return False
    if observed_at.tzinfo is None or now.tzinfo is None:
        raise ValueError("sensor timestamps must be timezone-aware")
    age = now - observed_at
    return timedelta(0) <= age <= max_age


def update(state: KalmanState, observation, observation_matrix, observation_covariance, *,
           transition=None, process_covariance=None, maximum=None, observed=True,
           count_update=True) -> KalmanState:
    """Predict and update with Joseph covariance form; None/masked observations are skipped."""
    x, p = np.asarray(state.mean, dtype=float), np.asarray(state.covariance, dtype=float)
    f = np.eye(len(x)) if transition is None else np.asarray(transition, dtype=float)
    q = np.zeros_like(p) if process_covariance is None else np.asarray(process_covariance, dtype=float)
    x = f @ x
    p = f @ p @ f.T + q
    if observed:
        z = np.asarray(observation, dtype=float).reshape(-1)
        h = np.asarray(observation_matrix, dtype=float)
        r = np.asarray(observation_covariance, dtype=float)
        mask = np.isfinite(z)
        z, h = z[mask], h[mask]
        r = r[np.ix_(mask, mask)]
        if len(z):
            innovation_cov = h @ p @ h.T + r
            gain = np.linalg.solve(innovation_cov, h @ p).T
            x = x + gain @ (z - h @ x)
            identity = np.eye(len(x))
            residual = identity - gain @ h
            p = residual @ p @ residual.T + gain @ r @ gain.T
            if count_update:
                state.updates += 1
    if maximum is not None:
        x[0] = np.clip(x[0], 0, maximum)
    else:
        x[0] = max(0, x[0])
    x[1:] = np.maximum(x[1:], 0)
    return KalmanState(x, (p + p.T) / 2, state.updates)
