"""
Motion and trajectory telemetry — speed, stillness, descent.
"""

from typing import Deque, List, Optional, Tuple

from edge.schemas.telemetry_schema import MotionTelemetry, empty_motion_telemetry


def compute_avg_speed(history: List[Tuple[float, float, float]]) -> float:
    if len(history) < 2:
        return 0.0
    x0, y0, t0 = history[0]
    x1, y1, t1 = history[-1]
    dt = t1 - t0
    if dt <= 0:
        return 0.0
    dist = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    return dist / dt


def extract_motion_telemetry(
    speed: float,
    motionless_duration: float,
    vertical_drop_detected: bool,
    speed_history: Optional[List[float]] = None,
    last_shoulder_y: Optional[float] = None,
    prev_shoulder_y: Optional[float] = None,
    bbox_h: float = 100.0,
) -> MotionTelemetry:
    tel = empty_motion_telemetry()
    tel["motion_speed"] = round(float(speed), 2)
    tel["motionless_duration"] = round(float(motionless_duration), 1)
    tel["vertical_drop_detected"] = bool(vertical_drop_detected)
    tel["prolonged_stationary"] = motionless_duration > 4.0 and speed < 4.0

    descent_vel = 0.0
    if last_shoulder_y is not None and prev_shoulder_y is not None and bbox_h > 0:
        descent_vel = max(0.0, (last_shoulder_y - prev_shoulder_y) / bbox_h)
    tel["descent_velocity"] = round(descent_vel, 3)

    variance = 0.0
    if speed_history and len(speed_history) >= 3:
        import numpy as np
        variance = float(np.std(speed_history[-10:]))
    tel["trajectory_variance"] = round(variance, 2)
    return tel


def classify_motion_state(speed: float) -> str:
    """Neutral motion descriptor for display — not threat semantics."""
    if speed > 45.0:
        return "rapid_motion"
    if speed > 5.0:
        return "locomotion"
    if speed < 4.0:
        return "low_velocity"
    return "moderate_velocity"
