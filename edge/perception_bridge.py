"""
Bridge between YOLO pose frame data and Sentinel telemetry/reasoning stack.
Delegates event packaging to BehavioralPipeline for temporal interaction intelligence.
"""

from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from edge.behavioral_pipeline import BehavioralPipeline
from edge.reasoning.context_adjustment_engine import apply_context_adjustments
from edge.reasoning.evidence_accumulator import EvidenceAccumulator
from edge.reasoning.probabilistic_interpreter import (
    compute_floor_proximity_telemetry,
    interpret_pose_states,
    verify_floor_plane,
)
from edge.telemetry.environmental_context import infer_spatial_context
from edge.telemetry.motion_telemetry import (
    classify_motion_state,
    extract_motion_telemetry,
)
from edge.telemetry.pose_telemetry import (
    extract_pose_telemetry,
    extract_pose_telemetry_fallback,
)
from edge.telemetry.uncertainty_engine import build_uncertainty_metadata

FRAME_HEIGHT = 540
FLOOR_PROXIMITY_ALERT_THRESHOLD = 0.55

# Shared behavioral pipeline instance (temporal memory persists across frames)
_behavioral_pipeline = BehavioralPipeline(memory_window=30.0)


def get_behavioral_pipeline() -> BehavioralPipeline:
    return _behavioral_pipeline


def process_track_frame(
    track_id: int,
    keypoints: Optional[np.ndarray],
    conf: Optional[np.ndarray],
    bbox_w: float,
    bbox_h: float,
    x1: float,
    y1: float,
    y2: float,
    speed: float,
    motionless_duration: float,
    vertical_drop: bool,
    zone: str,
    trajectory: List[Tuple[float, float, float]],
    speed_history: List[float],
    last_shoulder_y: Optional[float],
    prev_shoulder_y: Optional[float],
) -> Dict[str, Any]:
    """Layer 1+2 per-track telemetry and soft interpretation."""
    has_kps = keypoints is not None and conf is not None

    if has_kps:
        pose = extract_pose_telemetry(keypoints, conf, bbox_w, bbox_h, y1=y1, y2=y2)
        floor_plane_ok = verify_floor_plane(keypoints, conf, y2, FRAME_HEIGHT)
    else:
        pose = extract_pose_telemetry_fallback(bbox_w, bbox_h, y2=y2)
        floor_plane_ok = y2 is None or y2 >= 0.60 * FRAME_HEIGHT

    motion = extract_motion_telemetry(
        speed=speed,
        motionless_duration=motionless_duration,
        vertical_drop_detected=vertical_drop,
        speed_history=speed_history,
        last_shoulder_y=last_shoulder_y,
        prev_shoulder_y=prev_shoulder_y,
        bbox_h=bbox_h,
    )

    traj_y = trajectory[-1][1] if trajectory else None
    env_ctx = infer_spatial_context(
        zone=zone,
        hip_height_ratio=pose.get("hip_height_ratio", 0.5),
        ground_proximity=pose.get("ground_proximity", 0),
        trajectory_y=traj_y,
        frame_height=FRAME_HEIGHT,
    )

    floor = compute_floor_proximity_telemetry(
        pose=pose,
        motion=motion,
        motionless_duration=motionless_duration,
        vertical_drop=vertical_drop,
        floor_plane_verified=floor_plane_ok,
    )

    possible_states = interpret_pose_states(pose, motion, floor)
    context_applied = env_ctx.get("desk_lean_likely") or env_ctx.get("counter_nearby")
    if context_applied:
        possible_states = apply_context_adjustments(possible_states, env_ctx)

    telemetry_quality = 0.9 if has_kps else 0.55
    interpretation = build_uncertainty_metadata(
        possible_states,
        telemetry_quality=telemetry_quality,
        context_downgrade_applied=context_applied,
    )

    primary_state = interpretation.get("primary_state", "unknown")
    floor_alert = (
        floor.get("floor_proximity_confidence", 0) >= FLOOR_PROXIMITY_ALERT_THRESHOLD
        and floor.get("floor_plane_verified", False)
    )

    return {
        "track_id": track_id,
        "pose": pose,
        "motion": motion,
        "floor": floor,
        "environmental_context": env_ctx,
        "interpretation": interpretation,
        "primary_state": primary_state,
        "motion_state": classify_motion_state(speed),
        "floor_proximity_active": floor_alert,
        "display_label": primary_state.replace("_", " "),
    }


def build_event_evidence_package(
    track_bundles: List[Dict[str, Any]],
    interactions: List[Dict],
    accumulator: EvidenceAccumulator,
    person_memory: Optional[Dict[int, Dict]] = None,
    active_ids: Optional[List[int]] = None,
    now: Optional[float] = None,
) -> Tuple[Dict, Dict, Dict, Dict]:
    """
    Build evidence via BehavioralPipeline (interaction + temporal + kinetic).
    """
    import time as _time
    pipeline = _behavioral_pipeline
    pm = person_memory or {}
    aids = active_ids or [b["track_id"] for b in track_bundles]
    ts = now if now is not None else _time.time()

    evidence_metadata, floor_evidence, scene_anomaly, videodb_meta, _scene_behavioral = (
        pipeline.build_event_package(
            track_bundles, pm, aids, accumulator, ts, legacy_interactions=interactions
        )
    )

    return evidence_metadata, floor_evidence, scene_anomaly, videodb_meta
