"""
Extract neutral geometric telemetry from YOLO pose keypoints.
No semantic threat or intent labels.
"""

import numpy as np
from typing import Optional, Tuple

from edge.schemas.telemetry_schema import PoseTelemetry, empty_pose_telemetry

FRAME_HEIGHT = 540


def get_joint_angle(p1, p2, p3) -> float:
    v1 = p1[:2] - p2[:2]
    v2 = p3[:2] - p2[:2]
    n1 = np.linalg.norm(v1)
    n2 = np.linalg.norm(v2)
    if n1 == 0 or n2 == 0:
        return 180.0
    dot_p = np.dot(v1, v2)
    cos_t = dot_p / (n1 * n2)
    return float(np.arccos(np.clip(cos_t, -1.0, 1.0)) * 180.0 / np.pi)


def extract_pose_telemetry(
    keypoints: np.ndarray,
    conf: np.ndarray,
    bbox_w: float,
    bbox_h: float,
    y1: float = 0,
    y2: Optional[float] = None,
) -> PoseTelemetry:
    """
    Layer 1: pure geometry from keypoints and bounding box.
    """
    tel = empty_pose_telemetry()
    tel["bbox_width"] = float(bbox_w)
    tel["bbox_height"] = float(bbox_h)
    aspect = bbox_w / float(bbox_h) if bbox_h > 0 else 1.0
    tel["aspect_ratio"] = round(aspect, 3)

    kp = keypoints
    has_shoulders = conf[5] > 0.35 and conf[6] > 0.35
    has_hips = conf[11] > 0.35 and conf[12] > 0.35
    has_knees = conf[13] > 0.35 and conf[14] > 0.35
    has_ankles = conf[15] > 0.35 and conf[16] > 0.35

    torso_angle = 0.0
    if has_shoulders and has_hips:
        sh_center = (kp[5] + kp[6]) / 2.0
        hip_center = (kp[11] + kp[12]) / 2.0
        torso_vec = sh_center - hip_center
        torso_len = np.linalg.norm(torso_vec)
        if torso_len > 0:
            dot_p = np.dot(torso_vec, [0, -1])
            torso_angle = float(np.arccos(np.clip(dot_p / torso_len, -1.0, 1.0)) * 180.0 / np.pi)
    tel["torso_angle"] = round(torso_angle, 1)

    knee_angles = []
    if has_hips and has_knees and has_ankles:
        if conf[11] > 0.35 and conf[13] > 0.35 and conf[15] > 0.35:
            knee_angles.append(get_joint_angle(kp[11], kp[13], kp[15]))
        if conf[12] > 0.35 and conf[14] > 0.35 and conf[16] > 0.35:
            knee_angles.append(get_joint_angle(kp[12], kp[14], kp[16]))
    avg_knee = float(np.mean(knee_angles)) if knee_angles else 180.0
    tel["knee_bend_ratio"] = round(min(1.0, max(0.0, 1.0 - (avg_knee / 180.0))), 2)

    hip_ys = []
    if has_hips:
        if conf[11] > 0.35:
            hip_ys.append(kp[11][1])
        if conf[12] > 0.35:
            hip_ys.append(kp[12][1])
    avg_hip_y = float(np.mean(hip_ys)) if hip_ys else (y1 + bbox_h * 0.5)
    tel["hip_height_ratio"] = round(min(1.0, max(0.0, avg_hip_y / FRAME_HEIGHT)), 2)

    head_orientation = "unknown"
    if conf[0] > 0.35 and has_shoulders:
        nose_y = kp[0][1]
        sh_y = (kp[5][1] + kp[6][1]) / 2.0
        if nose_y > sh_y + bbox_h * 0.05:
            head_orientation = "downward"
        elif nose_y < sh_y - bbox_h * 0.05:
            head_orientation = "upward"
        else:
            head_orientation = "level"
    tel["head_orientation"] = head_orientation

    arm_elev = 0.0
    if has_shoulders:
        sh_y = (kp[5][1] + kp[6][1]) / 2.0
        for wrist_idx in (9, 10):
            if conf[wrist_idx] > 0.35:
                if kp[wrist_idx][1] < sh_y:
                    arm_elev = max(arm_elev, min(1.0, (sh_y - kp[wrist_idx][1]) / max(bbox_h, 1)))
    tel["arm_elevation"] = round(arm_elev, 2)

    wrists_near_head = False
    if conf[0] > 0.35:
        head_pts = [0]
        if conf[1] > 0.35:
            head_pts.append(1)
        if conf[2] > 0.35:
            head_pts.append(2)
        head_y = float(np.mean([kp[pt][1] for pt in head_pts]))
        head_x = float(np.mean([kp[pt][0] for pt in head_pts]))
        for wrist_idx in (9, 10):
            if conf[wrist_idx] > 0.35:
                d = ((kp[wrist_idx][0] - head_x) ** 2 + (kp[wrist_idx][1] - head_y) ** 2) ** 0.5
                if d < 0.25 * bbox_h:
                    wrists_near_head = True
    compactness = 0.0
    if arm_elev > 0.3 or wrists_near_head:
        compactness = min(1.0, arm_elev + (0.35 if wrists_near_head else 0.0))
    tel["body_compactness"] = round(compactness, 2)

    ground_prox = 0.0
    if aspect >= 1.05 or torso_angle > 70.0:
        ground_prox = min(1.0, 0.5 + (aspect - 1.0) * 0.5)
    elif torso_angle > 35.0:
        ground_prox = min(0.6, torso_angle / 90.0)
    if y2 is not None and y2 > 0.55 * FRAME_HEIGHT:
        ground_prox = min(1.0, ground_prox + 0.25)
    if has_hips and has_ankles:
        ankle_ys = [kp[15][1] for i in (15, 16) if conf[i] > 0.35]
        if ankle_ys and float(np.mean(ankle_ys)) > 0.65 * FRAME_HEIGHT:
            ground_prox = min(1.0, ground_prox + 0.2)
    tel["ground_proximity"] = round(ground_prox, 2)

    tel["stability_score"] = round(max(0.0, 1.0 - compactness * 0.3), 2)
    return tel


def extract_pose_telemetry_fallback(bbox_w: float, bbox_h: float, y2: Optional[float] = None) -> PoseTelemetry:
    """BBox-only telemetry when keypoints unavailable."""
    tel = empty_pose_telemetry()
    aspect = bbox_w / float(bbox_h) if bbox_h > 0 else 1.0
    tel["aspect_ratio"] = round(aspect, 3)
    tel["bbox_width"] = float(bbox_w)
    tel["bbox_height"] = float(bbox_h)
    tel["torso_angle"] = 70.0 if aspect >= 1.05 else 15.0
    tel["knee_bend_ratio"] = 0.5 if aspect < 0.7 else 0.2
    tel["hip_height_ratio"] = 0.45 if y2 and y2 < 0.6 * FRAME_HEIGHT else 0.65
    tel["ground_proximity"] = min(1.0, max(0.0, (aspect - 0.9) * 2.0)) if aspect >= 1.0 else 0.1
    tel["head_orientation"] = "unknown"
    return tel
