"""
Layer 2 — Soft state hypotheses from raw telemetry.
Ambiguous by design; avoids hard threat labels.
"""

from typing import Dict, List

from edge.schemas.interpretation_schema import PossibleState
from edge.schemas.telemetry_schema import FloorProximityTelemetry, MotionTelemetry, PoseTelemetry


def interpret_pose_states(
    pose: PoseTelemetry,
    motion: MotionTelemetry,
    floor: FloorProximityTelemetry,
) -> List[PossibleState]:
    """
    Map geometry to probabilistic posture hypotheses — not semantic threats.
    """
    states: List[PossibleState] = []

    torso = pose.get("torso_angle", 0)
    knee_ratio = pose.get("knee_bend_ratio", 0)
    ground = pose.get("ground_proximity", 0)
    compact = pose.get("body_compactness", 0)
    aspect = pose.get("aspect_ratio", 0.5)
    speed = motion.get("motion_speed", 0)
    hip_ratio = pose.get("hip_height_ratio", 0.5)

    if speed > 45:
        states.append({"state": "running", "confidence": 0.82})
    elif speed > 5:
        states.append({"state": "walking", "confidence": 0.78})

    if compact > 0.45:
        states.append({"state": "compact_upper_body", "confidence": min(0.75, 0.4 + compact)})

    if torso > 35 and knee_ratio < 0.35:
        states.append({"state": "leaning", "confidence": min(0.72, 0.35 + torso / 120)})
        states.append({"state": "bending", "confidence": min(0.65, 0.3 + torso / 100)})

    if knee_ratio > 0.45 and torso < 35:
        states.append({"state": "crouching", "confidence": min(0.7, 0.4 + knee_ratio * 0.5)})
        states.append({"state": "kneeling", "confidence": min(0.55, 0.3 + knee_ratio * 0.4)})

    if aspect >= 0.48 and knee_ratio > 0.35 and torso < 30:
        states.append({"state": "sitting", "confidence": 0.58})

    floor_conf = floor.get("floor_proximity_confidence", 0)
    if floor_conf > 0.5:
        if speed > 4:
            states.append({"state": "crawling", "confidence": min(0.6, floor_conf * 0.9)})
        else:
            states.append({"state": "lying", "confidence": min(0.65, floor_conf * 0.85)})
            states.append({"state": "low_height_stationary", "confidence": min(0.7, floor_conf)})

    impact_p = floor.get("impact_probability", 0)
    if impact_p > 0.6 and motion.get("prolonged_stationary"):
        states.append({"state": "possible_collapse", "confidence": min(0.75, impact_p)})
    elif impact_p > 0.4:
        states.append({"state": "rapid_descent", "confidence": impact_p * 0.8})

    if speed < 4 and not states:
        states.append({"state": "stationary", "confidence": 0.7})
    elif speed < 4:
        states.append({"state": "stationary", "confidence": 0.55})

    if hip_ratio < 0.45 and torso > 25:
        states.append({"state": "torso_lowered", "confidence": min(0.68, 0.4 + (50 - hip_ratio * 100) / 80)})

    if not states:
        states.append({"state": "upright", "confidence": 0.6})

    # Normalize and dedupe by state (keep max confidence)
    merged: Dict[str, float] = {}
    for s in states:
        st = s["state"]
        merged[st] = max(merged.get(st, 0), s["confidence"])

    result = [{"state": k, "confidence": round(v, 2)} for k, v in merged.items()]
    result.sort(key=lambda x: x["confidence"], reverse=True)
    return result[:6]


def compute_floor_proximity_telemetry(
    pose: PoseTelemetry,
    motion: MotionTelemetry,
    motionless_duration: float,
    vertical_drop: bool,
    floor_plane_verified: bool,
) -> FloorProximityTelemetry:
    """
    Rebuilt floor logic — proximity and impact probability, not emergency inference.
    """
    ground = pose.get("ground_proximity", 0)
    aspect = pose.get("aspect_ratio", 0.5)
    speed = motion.get("motion_speed", 0)
    descent = motion.get("descent_velocity", 0)

    proximity_conf = min(1.0, ground * 0.6 + (0.35 if aspect >= 1.05 else 0))
    if not floor_plane_verified:
        proximity_conf *= 0.45

    sustained = motionless_duration if proximity_conf > 0.35 else 0.0
    motion_continuity = 1.0 if speed > 4 else max(0.2, 1.0 - motionless_duration / 10.0)

    impact_prob = 0.0
    if vertical_drop and proximity_conf > 0.4:
        impact_prob = min(0.85, 0.5 + descent * 2.0)
    elif descent > 0.25 and proximity_conf > 0.5:
        impact_prob = min(0.7, 0.4 + descent)
    elif proximity_conf > 0.7 and motion.get("prolonged_stationary") and floor_plane_verified:
        impact_prob = min(0.55, proximity_conf * 0.6)

    return {
        "floor_proximity_confidence": round(proximity_conf, 2),
        "sustained_ground_duration": round(sustained, 1),
        "impact_probability": round(impact_prob, 2),
        "descent_velocity": round(descent, 3),
        "motion_continuity": round(motion_continuity, 2),
        "floor_plane_verified": floor_plane_verified,
    }


def verify_floor_plane(keypoints, conf, y2, frame_height: float = 540) -> bool:
    """True when hips/ankles indicate person is at true floor level, not desk height."""
    import numpy as np
    if y2 is not None and y2 < 0.60 * frame_height:
        return False
    hip_ys, ankle_ys = [], []
    for i in (11, 12):
        if conf[i] > 0.35:
            hip_ys.append(keypoints[i][1])
    for i in (15, 16):
        if conf[i] > 0.35:
            ankle_ys.append(keypoints[i][1])
    if hip_ys and ankle_ys:
        if np.mean(hip_ys) < 0.60 * frame_height and np.mean(ankle_ys) < 0.60 * frame_height:
            return False
    return True
