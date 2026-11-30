"""
Layer 1 — Raw evidence telemetry schema.
Neutral geometric measurements only; no threat or intent semantics.
"""

from typing import Any, Dict, List, Optional, TypedDict


class PoseTelemetry(TypedDict, total=False):
    torso_angle: float
    hip_height_ratio: float
    knee_bend_ratio: float
    head_orientation: str
    body_compactness: float
    ground_proximity: float
    arm_elevation: float
    stability_score: float
    aspect_ratio: float
    bbox_width: float
    bbox_height: float


class MotionTelemetry(TypedDict, total=False):
    motion_speed: float
    motionless_duration: float
    vertical_drop_detected: bool
    descent_velocity: float
    trajectory_variance: float
    prolonged_stationary: bool


class FloorProximityTelemetry(TypedDict, total=False):
    floor_proximity_confidence: float
    sustained_ground_duration: float
    impact_probability: float
    descent_velocity: float
    motion_continuity: float
    floor_plane_verified: bool


class TrackTelemetryBundle(TypedDict, total=False):
    track_id: int
    zone: str
    pose: PoseTelemetry
    motion: MotionTelemetry
    floor: FloorProximityTelemetry
    environmental_context: Dict[str, Any]


def empty_pose_telemetry() -> PoseTelemetry:
    return {
        "torso_angle": 0.0,
        "hip_height_ratio": 0.5,
        "knee_bend_ratio": 1.0,
        "head_orientation": "unknown",
        "body_compactness": 0.0,
        "ground_proximity": 0.0,
        "arm_elevation": 0.0,
        "stability_score": 1.0,
        "aspect_ratio": 0.5,
        "bbox_width": 0.0,
        "bbox_height": 0.0,
    }


def empty_motion_telemetry() -> MotionTelemetry:
    return {
        "motion_speed": 0.0,
        "motionless_duration": 0.0,
        "vertical_drop_detected": False,
        "descent_velocity": 0.0,
        "trajectory_variance": 0.0,
        "prolonged_stationary": False,
    }


def empty_floor_telemetry() -> FloorProximityTelemetry:
    return {
        "floor_proximity_confidence": 0.0,
        "sustained_ground_duration": 0.0,
        "impact_probability": 0.0,
        "descent_velocity": 0.0,
        "motion_continuity": 1.0,
        "floor_plane_verified": False,
    }
