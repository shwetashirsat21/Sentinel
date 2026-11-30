import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2
import json
import time
import logging
import threading
import numpy as np
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from ultralytics import YOLO
from edge.database import insert_event
from edge.videodb_uploader import upload_event_async
from edge.perception_bridge import (
    build_event_evidence_package,
    get_behavioral_pipeline,
    process_track_frame,
)
from edge.reasoning.evidence_accumulator import EvidenceAccumulator

# Temporal + interaction evidence accumulation (plugin-extensible)
evidence_accumulator = EvidenceAccumulator()
behavioral_pipeline = get_behavioral_pipeline()

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("SentinelPipeline")

# -------------------------------
# Utility: Point in Polygon
# -------------------------------
def point_in_polygon(x, y, polygon):
    inside = False
    n = len(polygon)
    px, py = polygon[0]
    for i in range(1, n + 1):
        cx, cy = polygon[i % n]
        if ((cy > y) != (py > y)) and (x < (px - cx) * (y - cy) / (py - cy + 1e-9) + cx):
            inside = not inside
        px, py = cx, cy
    return inside

# -------------------------------
# Load Zones
# -------------------------------
with open("edge/zones.json") as f:
    ZONES = json.load(f)

def shrink_polygon(polygon, margin=8):
    poly = np.array(polygon)
    centroid = poly.mean(axis=0)
    new_poly = []
    for point in poly:
        direction = centroid - point
        norm = np.linalg.norm(direction)
        if norm == 0:
            new_poly.append(point.tolist())
        else:
            new_point = point + (direction / norm) * margin
            new_poly.append(new_point.tolist())
    return new_poly

for zone_name in ZONES:
    ZONES[zone_name] = shrink_polygon(ZONES[zone_name], margin=8)

# -------------------------------
# Config & State
# -------------------------------
SHOW_WINDOW = True
FRAME_SKIP = 3
TARGET_WIDTH = 960
TARGET_HEIGHT = 540
FPS = 30

FRAME_BUFFER_SECONDS = 10
FRAME_BUFFER_SIZE = FRAME_BUFFER_SECONDS * FPS
POST_EVENT_SECONDS = 5
POST_EVENT_FRAMES = POST_EVENT_SECONDS * FPS
COOLDOWN_SECONDS = 15

# Initialize YOLO Pose
model = YOLO("yolov8n-pose.pt")

# --- Phase 2: Visualization-only COCO object detector ---
ENABLE_OBJECT_VIZ = True  # Kill switch: set False to disable object overlays
try:
    object_model = YOLO("yolov8n.pt") if ENABLE_OBJECT_VIZ else None
    if object_model is not None:
        logger.info("[HUD] COCO object model (yolov8n.pt) loaded for visualization.")
except Exception as _obj_load_err:
    object_model = None
    logger.warning(f"[HUD] COCO object model failed to load: {_obj_load_err}. Continuing pose-only.")

# --- Phase 2: COCO category color map (BGR) ---
# Persons come from pose model only — skip class 0 in object model
COCO_CATEGORY_COLORS = {
    # Furniture — blue family
    'chair': (255, 180, 60), 'couch': (255, 180, 60), 'bed': (255, 180, 60),
    'dining table': (255, 180, 60), 'toilet': (255, 180, 60), 'potted plant': (255, 180, 60),
    # Electronics — orange family
    'tv': (0, 140, 255), 'laptop': (0, 140, 255), 'keyboard': (0, 140, 255),
    'mouse': (0, 140, 255), 'cell phone': (0, 140, 255), 'remote': (0, 140, 255),
    'microwave': (0, 140, 255), 'oven': (0, 140, 255),
    # Containers / misc — yellow/cyan family
    'bottle': (0, 220, 255), 'cup': (0, 220, 255), 'wine glass': (0, 220, 255),
    'bowl': (0, 220, 255), 'backpack': (0, 220, 255), 'handbag': (0, 220, 255),
    'suitcase': (0, 220, 255), 'book': (0, 220, 255),
}
COCO_DEFAULT_COLOR = (180, 180, 180)  # Gray fallback for uncategorized COCO classes

# Curated class set for performance (used if FPS drops)
COCO_CURATED_CLASSES = {'chair', 'couch', 'dining table', 'laptop', 'tv', 'keyboard',
                        'mouse', 'bottle', 'cup', 'backpack', 'potted plant', 'book', 'cell phone'}

# --- Phase 2: Gemini reasoning state (thread-safe) ---
_gemini_status_lock = threading.Lock()
_gemini_status = "Ready"  # Ready | Processing... | Summary Generated | Fallback
_gemini_status_time = 0.0  # timestamp when status last changed

def set_gemini_status(status):
    global _gemini_status, _gemini_status_time
    with _gemini_status_lock:
        _gemini_status = status
        _gemini_status_time = time.time()

def get_gemini_status():
    with _gemini_status_lock:
        s = _gemini_status
        t = _gemini_status_time
    # Auto-revert "Summary Generated" after ~5 seconds
    if s == "Summary Generated" and (time.time() - t) > 5.0:
        set_gemini_status("Ready")
        return "Ready"
    return s

# --- Phase 2: Pipeline status state ---
_pipeline_status = {
    "vision": "Running",
    "tracking": "Running",
    "telemetry": "Running",
    "behavior": "Running",
    "database": "Connected",
}

# --- Phase 2: FPS tracking ---
_fps_deque = deque(maxlen=30)
_last_frame_time = time.time()

def get_fps():
    if len(_fps_deque) < 2:
        return 0.0
    return len(_fps_deque) / (sum(_fps_deque) + 1e-9)

# --- Phase 2: HUD drawing helpers ---
def draw_hud_panel(frame, lines, x, y, min_width=220):
    """Draw a semi-transparent dark panel with text lines at (x, y)."""
    font = cv2.FONT_HERSHEY_SIMPLEX
    line_data = []
    max_w = min_width
    total_h = 8  # top padding
    for text, scale, thickness, color in lines:
        (tw, th), baseline = cv2.getTextSize(text, font, scale, thickness)
        max_w = max(max_w, tw + 20)
        total_h += th + baseline + 4
        line_data.append((text, scale, thickness, color, tw, th, baseline))
    total_h += 4  # bottom padding
    # Clamp to frame bounds
    fh, fw = frame.shape[:2]
    if x + max_w > fw:
        x = fw - max_w - 4
    if y + total_h > fh:
        y = fh - total_h - 4
    x = max(0, x)
    y = max(0, y)
    # Dark semi-transparent overlay
    overlay = frame.copy()
    cv2.rectangle(overlay, (x, y), (x + max_w, y + total_h), (20, 20, 20), -1)
    cv2.addWeighted(overlay, 0.75, frame, 0.25, 0, frame)
    # Border
    cv2.rectangle(frame, (x, y), (x + max_w, y + total_h), (60, 60, 60), 1)
    # Draw text lines
    cy = y + 8
    for text, scale, thickness, color, tw, th, baseline in line_data:
        cy += th + 2
        cv2.putText(frame, text, (x + 10, cy), font, scale, color, thickness, cv2.LINE_AA)
        cy += baseline + 2
    return max_w, total_h

def draw_object_overlays(frame, objects_list):
    """Draw COCO object boxes and labels (visualization only)."""
    font = cv2.FONT_HERSHEY_SIMPLEX
    for obj in objects_list:
        x1, y1, x2, y2 = obj['xyxy']
        color = obj['color']
        label = f"{obj['name']} {obj['conf']:.2f}"
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 1)
        (tw, th), baseline = cv2.getTextSize(label, font, 0.45, 1)
        lx, ly = x1, max(0, y1 - th - baseline - 6)
        cv2.rectangle(frame, (lx, ly), (lx + tw + 8, ly + th + baseline + 4), (30, 30, 30), -1)
        cv2.putText(frame, label, (lx + 4, ly + th + 2), font, 0.45, color, 1, cv2.LINE_AA)

def build_ai_status_lines(fps, person_count, active_ids, object_counts, behavior_str, gemini_str):
    """Build line tuples for the AI Status Panel."""
    white = (255, 255, 255)
    gray = (180, 180, 180)
    green = (80, 220, 80)
    cyan = (255, 220, 100)
    lines = [
        ("SENTINEL AI", 0.60, 2, cyan),
        (f"Mode          Demo", 0.42, 1, white),
        (f"FPS           {int(fps)}", 0.42, 1, green if fps >= 15 else (0, 180, 255)),
        ("Objects", 0.42, 1, white),
        (f"  Person: {person_count}", 0.40, 1, gray),
    ]
    # Object counts — top 6 by count
    sorted_objs = sorted(object_counts.items(), key=lambda kv: -kv[1])[:6]
    remaining = len(object_counts) - 6
    for name, count in sorted_objs:
        lines.append((f"  {name.title()}: {count}", 0.40, 1, gray))
    if remaining > 0:
        lines.append((f"  +{remaining} more", 0.38, 1, (120, 120, 120)))
    lines.append((f"Tracking", 0.42, 1, white))
    lines.append((f"  Active IDs: {active_ids}", 0.40, 1, gray))
    lines.append((f"Behavior      {behavior_str}", 0.42, 1, white))
    lines.append((f"Gemini        {gemini_str}", 0.42, 1, green if gemini_str == 'Ready' else (0, 200, 255)))
    time_str = datetime.now().strftime("%H:%M:%S")
    lines.append((f"Time          {time_str}", 0.42, 1, gray))
    return lines

def build_pipeline_status_lines(reasoning_str):
    """Build line tuples for the Pipeline Status Panel."""
    white = (255, 255, 255)
    green = (80, 220, 80)
    cyan = (255, 220, 100)
    check = chr(0x2713)  # Unicode checkmark (may render as ? in some fonts, fallback below)
    # Use simple text markers for OpenCV font compatibility
    def status_line(label, status, is_ok=True):
        prefix = ">" if is_ok else "!"
        color = green if is_ok else (0, 140, 255)
        return (f"{label:14s}{prefix} {status}", 0.40, 1, color)
    lines = [
        ("PIPELINE", 0.55, 2, cyan),
        status_line("Vision", _pipeline_status["vision"], _pipeline_status["vision"] == "Running"),
        status_line("Tracking", _pipeline_status["tracking"], _pipeline_status["tracking"] == "Running"),
        status_line("Telemetry", _pipeline_status["telemetry"], _pipeline_status["telemetry"] == "Running"),
        status_line("Behavior", _pipeline_status["behavior"], _pipeline_status["behavior"] == "Running"),
    ]
    # Reasoning line
    r_ok = reasoning_str in ("Ready", "Idle", "Summary Generated")
    r_prefix = ">" if r_ok else "~"
    r_color = green if r_ok else (0, 200, 255)
    if reasoning_str == "Processing...":
        r_color = (0, 200, 255)
    lines.append((f"{'Reasoning':14s}{r_prefix} {reasoning_str}", 0.40, 1, r_color))
    lines.append(status_line("Database", _pipeline_status["database"], _pipeline_status["database"] == "Connected"))
    return lines

video_path = sys.argv[1] if len(sys.argv) > 1 else "videos/Sample.mp4"
cap = cv2.VideoCapture(video_path)

if not cap.isOpened():
    logger.error(f"Failed to open video: {video_path}")
    sys.exit(1)

# AI Scene State (Person Memory System & Real-Time Tracking)
person_memory = {}
interaction_states = {}
scene_state = {
    "occupancy": 0,
    "last_trigger_time": 0
}

# Buffer
frame_buffer = deque(maxlen=FRAME_BUFFER_SIZE)

# Event Generation State
recording_event = False
post_event_counter = 0
current_event_data = None
current_snapshots = []
last_event_time = 0

# Thread Pool for Async File/Gemini/VideoDB Processing
executor = ThreadPoolExecutor(max_workers=3)

# -------------------------------
# Keypoint / Posture Helpers
# -------------------------------
def get_joint_angle(p1, p2, p3):
    """Calculate the angle (in degrees) at p2 between vectors p2->p1 and p2->p3."""
    v1 = p1[:2] - p2[:2]
    v2 = p3[:2] - p2[:2]
    n1 = np.linalg.norm(v1)
    n2 = np.linalg.norm(v2)
    if n1 == 0 or n2 == 0:
        return 180.0
    dot_p = np.dot(v1, v2)
    cos_t = dot_p / (n1 * n2)
    return np.arccos(np.clip(cos_t, -1.0, 1.0)) * 180.0 / np.pi

def classify_posture_heuristics(keypoints, conf, bbox_w, bbox_h, speed, y2=None):
    """
    Classify human posture based on aspect ratio, joint angles (knees, hips), torso tilt, and speed.
    Supports 9 states: standing, walking, sitting, crouching, kneeling, lying_down, crawling, bending, running, and defensive_posture.
    """
    aspect_ratio = bbox_w / float(bbox_h) if bbox_h > 0 else 1.0
    kp_xy = keypoints
    
    # Check keypoint confidence for essential body parts (> 0.35)
    has_shoulders = conf[5] > 0.35 and conf[6] > 0.35
    has_hips = conf[11] > 0.35 and conf[12] > 0.35
    has_knees = conf[13] > 0.35 and conf[14] > 0.35
    has_ankles = conf[15] > 0.35 and conf[16] > 0.35
    
    # 1. Torso tilt angle relative to vertical (upward) vector [0, -1]
    torso_angle = 0.0
    if has_shoulders and has_hips:
        sh_center = (kp_xy[5] + kp_xy[6]) / 2.0
        hip_center = (kp_xy[11] + kp_xy[12]) / 2.0
        torso_vec = sh_center - hip_center
        torso_len = np.linalg.norm(torso_vec)
        if torso_len > 0:
            # upward vertical dot product
            dot_p = np.dot(torso_vec, [0, -1])
            cos_t = dot_p / torso_len
            torso_angle = np.arccos(np.clip(cos_t, -1.0, 1.0)) * 180.0 / np.pi
            
    # 2. Knee Bending Angles
    knee_angles = []
    if has_hips and has_knees and has_ankles:
        if conf[11] > 0.35 and conf[13] > 0.35 and conf[15] > 0.35:
            knee_angles.append(get_joint_angle(kp_xy[11], kp_xy[13], kp_xy[15]))
        if conf[12] > 0.35 and conf[14] > 0.35 and conf[16] > 0.35:
            knee_angles.append(get_joint_angle(kp_xy[12], kp_xy[14], kp_xy[16]))
    avg_knee_angle = np.mean(knee_angles) if knee_angles else 180.0
    
    # 3. Hip Bending Angles
    hip_angles = []
    if has_shoulders and has_hips and has_knees:
        if conf[5] > 0.35 and conf[11] > 0.35 and conf[13] > 0.35:
            hip_angles.append(get_joint_angle(kp_xy[5], kp_xy[11], kp_xy[13]))
        if conf[6] > 0.35 and conf[12] > 0.35 and conf[14] > 0.35:
            hip_angles.append(get_joint_angle(kp_xy[6], kp_xy[12], kp_xy[14]))
    avg_hip_angle = np.mean(hip_angles) if hip_angles else 180.0

    # Compact upper body captured via telemetry (body_compactness) — no defensive_posture label

    # 4. Joint/Bbox Heuristic Rules
    # Lying Down vs Crawling (Aspect ratio or torso tilt)
    if aspect_ratio >= 1.05 or torso_angle > 70.0:
        # Desk/furniture occlusion & floor-plane baseline verification
        is_near_floor = True
        
        # Bottom edge check: bottom edge y2 < 60% height triggers desk-height lean suppression
        if y2 is not None and y2 < 0.60 * 540:
            is_near_floor = False
            
        # Require hips and ankles below floor plane (> 60% of frame height, y > 324)
        if has_hips and has_ankles:
            hip_ys = [kp_xy[11][1] if conf[11] > 0.35 else 0, kp_xy[12][1] if conf[12] > 0.35 else 0]
            ankle_ys = [kp_xy[15][1] if conf[15] > 0.35 else 0, kp_xy[16][1] if conf[16] > 0.35 else 0]
            
            hip_ys = [y for y in hip_ys if y > 0]
            ankle_ys = [y for y in ankle_ys if y > 0]
            
            avg_hip_y = np.mean(hip_ys) if hip_ys else 0
            avg_ankle_y = np.mean(ankle_ys) if ankle_ys else 0
            
            # If both joints reside above the floor-plane (y < 324), suppress floor classification
            if avg_hip_y > 0 and avg_ankle_y > 0:
                if avg_hip_y < 0.60 * 540 and avg_ankle_y < 0.60 * 540:
                    is_near_floor = False
        
        if not is_near_floor:
            # Overlaps horizontal desk/chair space. Reclassify to forward BENDING or sitting
            if aspect_ratio >= 0.55:
                return "bending"
            else:
                return "sitting"
                
        if speed > 4.0:
            return "crawling"
        else:
            return "lying_down"
        
    # Kneeling (Knees bent, torso upright, wider aspect ratio than standing)
    if avg_knee_angle < 110.0 and torso_angle < 35.0 and aspect_ratio >= 0.5 and aspect_ratio < 0.9:
        return "kneeling"
        
    # Crouching (Torso tilted slightly, knees/hips significantly bent)
    if avg_knee_angle < 125.0 and avg_hip_angle < 130.0 and aspect_ratio > 0.55:
        return "crouching"
        
    # Sitting (Knees bent but torso upright)
    if avg_knee_angle < 135.0 and torso_angle < 30.0 and aspect_ratio >= 0.48:
        return "sitting"
        
    # Bending (Torso heavily tilted forward, knees straight)
    if torso_angle > 35.0 and avg_knee_angle > 140.0:
        return "bending"
        
    # Standard Motion Speed states
    if speed > 45.0:
        return "running"
    elif speed > 5.0:
        return "walking"
    else:
        return "standing"

def classify_posture_fallback(bbox_w, bbox_h, speed, y2=None):
    """Fallback posture classification using aspect ratio and speed only."""
    aspect_ratio = bbox_w / float(bbox_h) if bbox_h > 0 else 1.0
    if y2 is not None and y2 < 0.60 * 540:
        if aspect_ratio >= 0.65:
            return "sitting"
        return "standing"

    if aspect_ratio >= 1.05:
        if speed > 4.0:
            return "crawling"
        else:
            return "lying_down"
    elif aspect_ratio >= 0.65:
        return "sitting"
    else:
        if speed > 45.0:
            return "running"
        elif speed > 5.0:
            return "walking"
        return "standing"

# -------------------------------
# Drawing / Skeleton Helpers
# -------------------------------
def draw_skeleton(frame, keypoints, conf, color):
    """Draw glowing neon-blue skeletal connections and green joints on the frame."""
    skeleton_connections = [
        (0, 1), (0, 2), (1, 3), (2, 4),      # Face
        (5, 6),                              # Shoulders
        (5, 7), (7, 9),                      # Left Arm
        (6, 8), (8, 10),                     # Right Arm
        (5, 11), (6, 12), (11, 12),          # Torso / Hips
        (11, 13), (13, 15),                  # Left Leg
        (12, 14), (14, 16)                   # Right Leg
    ]
    
    neon_cyan = (255, 255, 0)  # BGR for Neon Cyan
    neon_blue = (255, 128, 0)  # BGR for Neon Blue
    
    # Draw bone connections
    for p1, p2 in skeleton_connections:
        if conf[p1] > 0.35 and conf[p2] > 0.35:
            pt1 = (int(keypoints[p1][0]), int(keypoints[p1][1]))
            pt2 = (int(keypoints[p2][0]), int(keypoints[p2][1]))
            # 2-pass glow effect: thick neon blue background, thin neon cyan foreground
            cv2.line(frame, pt1, pt2, neon_blue, 4)
            cv2.line(frame, pt1, pt2, neon_cyan, 2)
            
    # Draw joints (keypoints)
    for i in range(17):
        if conf[i] > 0.35:
            cx, cy = int(keypoints[i][0]), int(keypoints[i][1])
            cv2.circle(frame, (cx, cy), 3, (0, 255, 0), -1)

# -------------------------------
# Scene Analytics & Logic Helpers
# -------------------------------
def compute_avg_speed(history):
    if len(history) < 2: return 0.0
    x0, y0, t0 = history[0]
    x1, y1, t1 = history[-1]
    dt = t1 - t0
    if dt <= 0: return 0.0
    dist = ((x1-x0)**2 + (y1-y0)**2)**0.5
    return dist / dt

def generate_chronological_summary(chronology_log):
    if not chronology_log:
        return "No notable movements or interaction events."
    return " ".join(chronology_log)

def async_event_processing(event_data, snapshots, buffered_frames):
    """Handles file saving, Gemini analyzer, SQLite persistence, and VideoDB uploads in background thread."""
    set_gemini_status("Processing...")
    try:
        date_str = datetime.now().strftime("%Y-%m-%d")
        event_dir = Path("events") / date_str
        event_dir.mkdir(parents=True, exist_ok=True)
        
        event_id = event_data["event_id"]
        clip_path = event_dir / f"{event_id}.mp4"
        
        # Save Snapshot Sequence
        snapshot_paths = []
        for idx, snap in enumerate(snapshots):
            if snap is not None:
                snap_path = event_dir / f"{event_id}_snap{idx}.jpg"
                cv2.imwrite(str(snap_path), snap)
                snapshot_paths.append(str(snap_path))
        
        primary_snapshot_path = snapshot_paths[0] if snapshot_paths else ""
            
        # Save Clip
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(clip_path), fourcc, FPS, (TARGET_WIDTH, TARGET_HEIGHT))
        for bf in buffered_frames:
            writer.write(bf)
        writer.release()
        
        # Fallback snapshot extraction
        if not snapshot_paths and len(buffered_frames) > 10:
            frames_to_extract = [
                buffered_frames[0], 
                buffered_frames[len(buffered_frames)//2], 
                buffered_frames[-1]
            ]
            for idx, f in enumerate(frames_to_extract):
                snap_path = event_dir / f"{event_id}_frame{idx}.jpg"
                cv2.imwrite(str(snap_path), f)
                snapshot_paths.append(str(snap_path))
                
        if not primary_snapshot_path and snapshot_paths:
            primary_snapshot_path = snapshot_paths[0]
        
        # Trigger Unified Gemini AI Analysis with rich temporal evidence
        logger.info(f"[AI] Requesting Sentinel Unified Semantic Intelligence reasoning for event {event_id}...")
        from edge.gemini_analyzer import analyze_surveillance_event
        
        floor_evidence_dict = json.loads(event_data["floor_evidence"])
        interaction_graph_dict = json.loads(event_data["interaction_graph"])
        scene_anomaly_dict = json.loads(event_data["scene_anomaly"])
        track_memory_list = json.loads(event_data["track_memory"])
        
        evidence_metadata = event_data.get("evidence_metadata")
        if isinstance(evidence_metadata, str):
            evidence_metadata = json.loads(evidence_metadata)
        if not evidence_metadata:
            evidence_metadata = event_data.get("yolo_metadata", {})

        ai_res = analyze_surveillance_event(
            evidence_metadata=evidence_metadata,
            floor_evidence=floor_evidence_dict,
            interaction_graph=interaction_graph_dict,
            scene_anomaly=scene_anomaly_dict,
            track_memory=track_memory_list,
            yolo_metadata=event_data.get("yolo_metadata"),
        )
        set_gemini_status("Summary Generated")
        
        # Populate final metrics from unified intelligence pass
        event_data["summary"] = ai_res.get("summary", "No summary available")
        event_data["risk_level"] = ai_res.get("risk_level", "LOW")
        event_data["confidence"] = ai_res.get("confidence", 0.0)
        event_data["event_type"] = ai_res.get("event_type", "normal_activity")
        event_data["reasoning"] = json.dumps(ai_res.get("reasoning", []))

        behavioral_timeline_payload = event_data.get("behavioral_timeline", "{}")
        if isinstance(behavioral_timeline_payload, str):
            behavioral_timeline_payload = json.loads(behavioral_timeline_payload)
        if not isinstance(behavioral_timeline_payload, dict):
            behavioral_timeline_payload = {}
        
        videodb_semantic = {
            "timeline": ai_res.get("timeline", []),
            "scene_summary": ai_res.get("scene_summary", ""),
            "activity_profile": ai_res.get("activity_profile", []),
            "evidence_profile": ai_res.get("evidence_profile", []),
            "observable_assessment": ai_res.get("observable_assessment", ""),
            "uncertainty_notes": ai_res.get("uncertainty_notes", ""),
            "behavior_assessment": ai_res.get("observable_assessment", ai_res.get("behavior_assessment", "")),
            "review_priority": ai_res.get("review_priority", "watch"),
            "behavioral_timeline": behavioral_timeline_payload,
            "replay_markers": behavioral_timeline_payload.get("replay_markers", []),
            "videodb_evidence": json.loads(event_data.get("videodb_evidence", "{}")) if isinstance(event_data.get("videodb_evidence"), str) else event_data.get("videodb_evidence", {}),
        }
        event_data["videodb_semantic"] = json.dumps(videodb_semantic)
        event_data["clip_path"] = str(clip_path)
        event_data["snapshot_path"] = str(primary_snapshot_path)
        
        # Save JSON metadata sidecar
        json_path = os.path.splitext(str(clip_path))[0] + ".json"
        with open(json_path, "w") as jf:
            json.dump(event_data, jf, indent=2)
        
        # Persist to Database with new advanced columns
        insert_event(
            event_id=event_id,
            timestamp=datetime.fromisoformat(event_data["timestamp"]).replace(tzinfo=timezone.utc),
            zone=event_data["zone"] if isinstance(event_data["zone"], str) else "Multiple",
            duration=event_data["duration"],
            avg_speed=event_data["average_speed"],
            clip_path=str(clip_path),
            snapshot_path=str(primary_snapshot_path),
            risk_level=event_data["risk_level"],
            summary=event_data["summary"],
            camera=event_data["camera_name"],
            event_type=event_data["event_type"],
            objects_detected=json.dumps(["person"]),
            people_count=event_data["people_count"],
            confidence=event_data["confidence"],
            reasoning=event_data["reasoning"],
            posture_history=event_data["posture_history"],
            interactions=event_data["interactions"],
            scene_graph=event_data["scene_graph"],
            videodb_semantic=event_data["videodb_semantic"],
            floor_evidence=event_data["floor_evidence"],
            interaction_graph=event_data["interaction_graph"],
            scene_anomaly=event_data["scene_anomaly"],
            track_memory=event_data["track_memory"],
            behavioral_timeline=event_data.get("behavioral_timeline", "{}"),
        )
        logger.info(f"[DB] Event {event_id} successfully persisted to SQLite with VideoDB semantic timeline and Gemini reasoning.")
        
        # VideoDB Async Upload
        try:
            upload_event_async(event_id, str(clip_path))
        except Exception as e:
            logger.error(f"[VideoDB] Async upload failed: {e}")
            
    except Exception as e:
        set_gemini_status("Fallback")
        logger.error(f"Error in async event pipeline: {e}", exc_info=True)


logger.info("Sentinel Temporal YOLO Pose Pipeline starting...")

frame_count = 0
last_boxes = []
last_objects = []  # Phase 2: cached COCO object overlays
_cached_person_count = 0  # Phase 2: cached for HUD on skip frames
_cached_active_ids = 0
_cached_object_counts = {}  # Phase 2: cached object counts for HUD
_cached_behavior_str = "Normal"
scene_chronology = []

try:
    while True:
        ret, frame = cap.read()
        if not ret:
            logger.info("Video playback completed.")
            break
            
        frame = cv2.resize(frame, (TARGET_WIDTH, TARGET_HEIGHT))
        frame_count += 1
        now = time.time()
        
        # ---------------------------------------------
        # Optimization: Interpolation on Skipped Frames
        # ---------------------------------------------
        if frame_count % FRAME_SKIP != 0:
            # Phase 2: FPS tracking
            _now_fps = time.time()
            _fps_deque.append(_now_fps - _last_frame_time)
            _last_frame_time = _now_fps

            # Phase 2: Draw cached COCO objects FIRST (under person overlays)
            draw_object_overlays(frame, last_objects)

            # Draw persistent tracking overlays and skeletons from the last detection frame
            for box_info in last_boxes:
                color = box_info['color']
                # Draw Trajectory
                if len(box_info['trajectory']) > 1:
                    cv2.polylines(frame, [np.array(box_info['trajectory'], dtype=np.int32)], False, color, 2)
                # Draw Box
                cv2.rectangle(frame, box_info['rect'][0], box_info['rect'][1], color, 2)
                # Draw Skeleton
                if box_info.get('keypoints') is not None:
                    draw_skeleton(frame, box_info['keypoints'], box_info['keypoints_conf'], color)
                # Draw Badge
                if box_info['badge']:
                    bx1, by1, bx2, by2, text = box_info['badge']
                    cv2.rectangle(frame, (bx1, by1), (bx2, by2), color, -1)
                    cv2.putText(frame, text, (bx1 + 5, by2 - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (255, 255, 255), 1)

            # Phase 2: Draw HUD panels on skip frames
            _gem_str = get_gemini_status()
            _ai_lines = build_ai_status_lines(get_fps(), _cached_person_count, _cached_active_ids,
                                               _cached_object_counts, _cached_behavior_str, _gem_str)
            draw_hud_panel(frame, _ai_lines, 8, 8, min_width=230)
            _reasoning_disp = "Analyzing Scene..." if _gem_str == "Processing..." else (
                "Summary Generated" if _gem_str == "Summary Generated" else "Ready")
            _pl_lines = build_pipeline_status_lines(_reasoning_disp)
            draw_hud_panel(frame, _pl_lines, TARGET_WIDTH - 260, 8, min_width=240)

            frame_buffer.append(frame.copy())
            
            # Manage event recording snapshots during skipped frames
            if recording_event:
                post_event_counter -= 1
                if post_event_counter == POST_EVENT_FRAMES // 2:
                    current_snapshots.append(frame.copy())
                elif post_event_counter <= 0:
                    current_snapshots.append(frame.copy())
                    executor.submit(
                        async_event_processing,
                        current_event_data,
                        current_snapshots,
                        list(frame_buffer)
                    )
                    recording_event = False
                    current_event_data = None
                    current_snapshots = []
                    
            if SHOW_WINDOW:
                cv2.imshow("Sentinel AI Pipeline", frame)
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    logger.info("User requested termination.")
                    break
            continue

        # Phase 2: FPS tracking on detection frames
        _now_fps = time.time()
        _fps_deque.append(_now_fps - _last_frame_time)
        _last_frame_time = _now_fps

        # ----------------------------------------------------
        # Detection Frame: YOLO Pose Model & ByteTrack
        # ----------------------------------------------------
        results = model.track(frame, persist=True, conf=0.35, tracker="bytetrack.yaml")

        # --- Phase 2: COCO object detection (visualization only) ---
        _frame_objects = []
        if object_model is not None and ENABLE_OBJECT_VIZ:
            try:
                obj_results = object_model.predict(frame, conf=0.40, verbose=False)
                if obj_results and obj_results[0].boxes is not None:
                    for obox in obj_results[0].boxes:
                        cls_id = int(obox.cls[0])
                        if cls_id == 0:  # Skip person — persons come from pose model only
                            continue
                        obj_name = object_model.names.get(cls_id, f"cls{cls_id}")
                        obj_conf = float(obox.conf[0])
                        ox1, oy1, ox2, oy2 = map(int, obox.xyxy[0])
                        obj_color = COCO_CATEGORY_COLORS.get(obj_name, COCO_DEFAULT_COLOR)
                        _frame_objects.append({
                            'xyxy': (ox1, oy1, ox2, oy2),
                            'class_id': cls_id,
                            'name': obj_name,
                            'conf': obj_conf,
                            'color': obj_color,
                        })
            except Exception as _obj_err:
                logger.warning(f"[HUD] Object predict error: {_obj_err}")
        last_objects = _frame_objects

        # Phase 2: Draw COCO objects FIRST (under person overlays)
        draw_object_overlays(frame, last_objects)
        
        current_boxes = []
        seen_track_ids = set()
        interactions_list = []
        
        # Parse detections and update Person Memory
        if results[0].boxes is not None and results[0].boxes.id is not None:
            boxes_data = results[0].boxes
            kpts_data = results[0].keypoints.xy.cpu().numpy() if results[0].keypoints is not None else None
            kpts_conf = results[0].keypoints.conf.cpu().numpy() if results[0].keypoints is not None else None
            
            for idx, (box, track_id_tensor) in enumerate(zip(boxes_data, boxes_data.id)):
                if int(box.cls[0]) != 0: continue  # only human keypoint tracking
                
                track_id = int(track_id_tensor.item())
                seen_track_ids.add(track_id)
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                w, h = x2 - x1, y2 - y1
                cx, cy = (x1 + x2) // 2, int(y1 + 0.85 * h)  # ground point
                
                if track_id not in person_memory:
                    person_memory[track_id] = {
                        "first_seen": now,
                        "trajectory": deque(maxlen=150),
                        "keypoints_history": deque(maxlen=100),
                        "posture_history": deque(maxlen=100),
                        "speed_history": deque(maxlen=100),
                        "zone_history": deque(maxlen=100),
                        "height_history": deque(maxlen=100),
                        "last_posture": "standing",
                        "primary_state": "upright",
                        "state_history": deque(maxlen=100),
                        "telemetry": {},
                        "interpretation": {},
                        "fallen_start_time": None,
                        "last_pose_instability": 0.0,
                        "color": (int(np.random.randint(40, 220)), int(np.random.randint(60, 240)), int(np.random.randint(180, 255))),
                        "vertical_drop_detected": False,
                        "floor_contact": False,
                        "floor_proximity_confidence": 0.0,
                        "motionless_duration": 0.0,
                        "motionless_start_time": None,
                        "last_shoulder_y": None,
                        "prev_shoulder_y": None,
                        "visit_history": [],
                        "repeat_presence": False,
                        "interactions_history": []
                    }
                
                mem = person_memory[track_id]
                mem["last_seen"] = now
                mem["trajectory"].append((cx, cy, now))
                mem["cx"], mem["cy"] = cx, cy
                
                # Update Zone Map
                assigned_zone = "Unknown"
                for z_name, poly in ZONES.items():
                    if point_in_polygon(cx, cy, poly):
                        assigned_zone = z_name
                        break
                mem["zone"] = assigned_zone
                mem["zone_history"].append(assigned_zone)
                
                # Speed Analysis
                speed = compute_avg_speed(list(mem["trajectory"]))
                mem["speed"] = speed
                mem["speed_history"].append(speed)
                
                # Fetch Keypoints for Posture & Facing Analysis
                has_valid_kps = kpts_data is not None and len(kpts_data) > idx and kpts_conf is not None and len(kpts_conf) > idx
                
                instability = 0.0
                facing_vector = np.array([0.0, 0.0])
                p_kpts = kpts_data[idx] if has_valid_kps else None
                p_conf = kpts_conf[idx] if has_valid_kps else None

                if has_valid_kps:
                    # Track shoulders for vertical drop detection
                    if p_conf[5] > 0.35 and p_conf[6] > 0.35:
                        sh_center_y = (p_kpts[5][1] + p_kpts[6][1]) / 2.0
                        if mem["last_shoulder_y"] is not None:
                            dy = sh_center_y - mem["last_shoulder_y"]
                            if dy > 0.20 * h:
                                mem["vertical_drop_detected"] = True
                        mem["prev_shoulder_y"] = mem["last_shoulder_y"]
                        mem["last_shoulder_y"] = sh_center_y

                    # Shoulder vector facing indicator
                    if p_conf[5] > 0.35 and p_conf[6] > 0.35:
                        sh_l = p_kpts[5]
                        sh_r = p_kpts[6]
                        sh_center = (sh_l + sh_r) / 2.0
                        shoulder_vec = sh_r - sh_l
                        # Perpendicular vector (rotate 90 deg)
                        facing_vector = np.array([-shoulder_vec[1], shoulder_vec[0]])
                        # Orientation relative to nose
                        if p_conf[0] > 0.35:
                            nose_vec = p_kpts[0] - sh_center
                            if np.dot(facing_vector, nose_vec) < 0:
                                facing_vector = -facing_vector
                        norm_f = np.linalg.norm(facing_vector)
                        if norm_f > 0:
                            facing_vector = facing_vector / norm_f
                            
                    # Calculate Pose Instability (Std Dev of joint positions relative to body center)
                    scale = max(1.0, h)
                    relative_kps = []
                    for kp_idx in [5, 6, 11, 12, 13, 14, 15, 16]:
                        if p_conf[kp_idx] > 0.35:
                            rx = (p_kpts[kp_idx][0] - cx) / scale
                            ry = (p_kpts[kp_idx][1] - (y1 + y2)//2) / scale
                            relative_kps.append((rx, ry))
                    
                    if relative_kps:
                        mem["keypoints_history"].append(relative_kps)
                        if len(mem["keypoints_history"]) >= 6:
                            all_joints = list(mem["keypoints_history"])
                            stds = []
                            num_joints = min(len(j) for j in all_joints)
                            for j_idx in range(num_joints):
                                coords = [fj[j_idx] for fj in all_joints]
                                stds.append((np.std([c[0] for c in coords]) + np.std([c[1] for c in coords])) / 2.0)
                            instability = float(np.mean(stds)) if stds else 0.0

                # Layer 1+2: telemetry-first perception (no threat semantics)
                perception = process_track_frame(
                    track_id=track_id,
                    keypoints=p_kpts,
                    conf=p_conf,
                    bbox_w=w,
                    bbox_h=h,
                    x1=x1,
                    y1=y1,
                    y2=y2,
                    speed=speed,
                    motionless_duration=mem.get("motionless_duration", 0.0),
                    vertical_drop=mem.get("vertical_drop_detected", False),
                    zone=mem.get("zone", assigned_zone),
                    trajectory=list(mem["trajectory"]),
                    speed_history=list(mem["speed_history"]),
                    last_shoulder_y=mem.get("last_shoulder_y"),
                    prev_shoulder_y=mem.get("prev_shoulder_y"),
                )

                mem["telemetry"] = perception
                mem["interpretation"] = perception.get("interpretation", {})
                mem["floor_proximity_confidence"] = perception.get("floor", {}).get(
                    "floor_proximity_confidence", 0
                )

                mem["last_pose_instability"] = instability
                mem["facing_vector"] = facing_vector

                mem["state_history"].append(perception["primary_state"])
                history_list = list(mem["state_history"])[-15:]
                smoothed_posture = max(set(history_list), key=history_list.count)
                mem["primary_state"] = smoothed_posture

                # Calculate Motionless Duration
                if speed < 4.0:
                    if mem["motionless_start_time"] is None:
                        mem["motionless_start_time"] = now
                    else:
                        mem["motionless_duration"] = now - mem["motionless_start_time"]
                else:
                    mem["motionless_start_time"] = None
                    mem["motionless_duration"] = 0.0
                
                # Floor proximity — evidence-based, not emergency inference
                mem["floor_contact"] = perception.get("floor_proximity_active", False)

                # Update zone visit history
                if mem["zone"] != "Unknown":
                    if not mem["visit_history"] or mem["visit_history"][-1] != mem["zone"]:
                        mem["visit_history"].append(mem["zone"])
                
                # Repeat presence
                if (now - mem["first_seen"]) > 20.0 or len(mem["visit_history"]) >= 2:
                    mem["repeat_presence"] = True

                # Log Chronology of state transitions
                if smoothed_posture != mem["last_posture"]:
                    time_stamp = datetime.now().strftime("%H:%M:%S")
                    scene_chronology.append(f"[{time_stamp}] ID {track_id} transitioned from {mem['last_posture']} to {smoothed_posture}.")
                    mem["last_posture"] = smoothed_posture
                
                color = mem["color"]
                            
                # Cache drawing objects for visual interpolation
                box_info = {
                    'rect': ((x1, y1), (x2, y2)),
                    'color': color,
                    'trajectory': [(pt[0], pt[1]) for pt in mem["trajectory"]],
                    'keypoints': p_kpts if has_valid_kps else None,
                    'keypoints_conf': p_conf if has_valid_kps else None,
                    'badge': None
                }
                
                # Phase 2: Enhanced person badge with confidence
                _det_conf = f"{float(box.conf[0]):.2f}" if hasattr(box, 'conf') and box.conf is not None else ""
                badge_text = f"ID:{track_id}  {smoothed_posture.replace('_', ' ').upper()}  {_det_conf}"
                (tw, th), baseline = cv2.getTextSize(badge_text, cv2.FONT_HERSHEY_SIMPLEX, 0.50, 1)
                badge_x1, badge_y1 = x1, max(0, y1 - th - baseline - 8)
                badge_x2, badge_y2 = badge_x1 + tw + 10, badge_y1 + th + baseline + 4
                box_info['badge'] = (badge_x1, badge_y1, badge_x2, badge_y2, badge_text)
                
                # Visual Render: Trajectory → Box → Skeleton → Badge (draw order per spec)
                if len(box_info['trajectory']) > 1:
                    cv2.polylines(frame, [np.array(box_info['trajectory'], dtype=np.int32)], False, color, 2)
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                if has_valid_kps:
                    draw_skeleton(frame, p_kpts, p_conf, color)
                    
                cv2.rectangle(frame, (badge_x1, badge_y1), (badge_x2, badge_y2), color, -1)
                cv2.putText(frame, badge_text, (badge_x1 + 5, badge_y2 - baseline - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (255, 255, 255), 1)
                
                current_boxes.append(box_info)
        
        last_boxes = current_boxes
        active_people = len(seen_track_ids)

        # Phase 2: Cache HUD state for skip frames
        _cached_person_count = active_people
        _cached_active_ids = active_people
        # Build object counts from last_objects
        _obj_counts = {}
        for _obj in last_objects:
            _obj_counts[_obj['name']] = _obj_counts.get(_obj['name'], 0) + 1
        _cached_object_counts = _obj_counts
        
        # ---------------------------------------------
        # Interaction Graph + Temporal Behavioral Layer
        # ---------------------------------------------
        frame_behavioral = behavioral_pipeline.update_frame(
            person_memory, list(seen_track_ids), now
        )
        scene_state["last_behavioral"] = frame_behavioral

        interactions_list = []
        for edge in frame_behavioral.get("interaction_edges", []):
            interactions_list.append({
                "interaction_type": edge.get("interaction_type", "close_contact"),
                "participants": edge.get("participants", []),
                "duration": edge.get("proximity_duration", 0),
                "distance_profile": edge.get("distance_profile", ""),
                "approach_velocity": edge.get("approach_velocity"),
                "trajectory_intersection": edge.get("trajectory_intersection"),
                "directional_pressure": edge.get("directional_pressure"),
                "instability_propagation": edge.get("instability_propagation"),
            })
            for pid in edge.get("participants", []):
                if pid in person_memory:
                    itype = edge.get("interaction_type")
                    if itype not in person_memory[pid]["interactions_history"]:
                        person_memory[pid]["interactions_history"].append(itype)

        # ---------------------------------------------
        # Scene Graph Generation
        # ---------------------------------------------
        scene_nodes = []
        for tid in seen_track_ids:
            mem = person_memory[tid]
            scene_nodes.append({
                "id": f"person_{tid}",
                "primary_state": mem.get("primary_state", mem["last_posture"]),
                "posture": mem.get("primary_state", mem["last_posture"]),
                "zone": mem["zone"],
                "speed": round(float(mem["speed"]), 1),
                "instability": round(float(mem["last_pose_instability"]), 3),
            })
            
        scene_edges = []
        for inter in interactions_list:
            participants = inter.get("participants", [])
            if len(participants) >= 2:
                scene_edges.append({
                    "source": f"person_{participants[0]}",
                    "target": f"person_{participants[1]}",
                    "relation": inter.get("interaction_type", inter.get("type", "close_contact")),
                })
            
        current_scene_graph = {
            "nodes": scene_nodes,
            "edges": scene_edges
        }
        
        # ---------------------------------------------
        # ---------------------------------------------
        # Smart Semantic Triggers & Instant Bypass
        # ---------------------------------------------
        state_changed = False
        if active_people != scene_state["occupancy"] and active_people > 0:
            state_changed = True
                
        scene_state["occupancy"] = active_people
        
        cooldown_elapsed = now - scene_state["last_trigger_time"]
        
        if state_changed and not recording_event and cooldown_elapsed > COOLDOWN_SECONDS:
            scene_state["last_trigger_time"] = now
            
            ts_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            event_id = f"event_{ts_str}"
            
            # Aggregate telemetry-first surveillance parameters
            persons_data = {}
            total_speed = 0
            dominant_zone = "Unknown"
            postures_summary_list = []
            track_bundles = []

            for tid in seen_track_ids:
                mem = person_memory[tid]
                dur_visible = now - mem["first_seen"]
                tel = mem.get("telemetry", {})
                pose_t = tel.get("pose", {})
                motion_t = tel.get("motion", {})
                floor_t = tel.get("floor", {})
                interp = mem.get("interpretation", {})

                persons_data[f"person_{tid}"] = {
                    "duration_visible": round(dur_visible, 1),
                    "primary_state": mem.get("primary_state", "unknown"),
                    "possible_states": interp.get("possible_states", []),
                    "zone": mem["zone"],
                    "average_speed": round(float(mem["speed"]), 1),
                    "motion_speed": motion_t.get("motion_speed", 0),
                    "pose_instability": round(float(mem["last_pose_instability"]), 3),
                    "floor_proximity_confidence": floor_t.get("floor_proximity_confidence", 0),
                    "floor_contact": mem["floor_contact"],
                    "motionless_duration": round(mem["motionless_duration"], 1),
                    "vertical_drop_detected": mem["vertical_drop_detected"],
                    "interpretation_confidence": interp.get("interpretation_confidence", 0.5),
                    "requires_review": interp.get("requires_review", False),
                    "telemetry": {
                        "torso_angle": pose_t.get("torso_angle"),
                        "hip_height_ratio": pose_t.get("hip_height_ratio"),
                        "ground_proximity": pose_t.get("ground_proximity"),
                        "body_compactness": pose_t.get("body_compactness"),
                    },
                }
                track_bundles.append({
                    "track_id": int(tid),
                    "pose": pose_t,
                    "motion": motion_t,
                    "floor": floor_t,
                    "interpretation": interp,
                    "environmental_context": tel.get("environmental_context", {"zone": mem["zone"]}),
                })
                total_speed += float(mem["speed"])
                dominant_zone = mem["zone"] if mem["zone"] != "Unknown" else dominant_zone
                postures_summary_list.append({
                    "track_id": int(tid),
                    "posture": mem.get("primary_state", "unknown"),
                    "possible_states": [s["state"] for s in interp.get("possible_states", [])[:3]],
                })

            evidence_metadata, floor_evidence, scene_anomaly, videodb_evidence = (
                build_event_evidence_package(
                    track_bundles,
                    interactions_list,
                    evidence_accumulator,
                    person_memory=person_memory,
                    active_ids=list(seen_track_ids),
                    now=now,
                )
            )

            deterministic_summary = (
                f"{active_people} person(s) tracked. Zone: {dominant_zone}. "
                f"Evidence score: {scene_anomaly.get('scene_evidence_score', 0):.2f}."
            )

            # Interaction Graph calculation
            nodes = []
            for tid in seen_track_ids:
                mem = person_memory[tid]
                nodes.append({
                    "id": int(tid),
                    "primary_state": mem.get("primary_state", mem["last_posture"]),
                    "posture": mem.get("primary_state", mem["last_posture"]),
                    "zone": mem["zone"],
                })
            edges = []
            for inter in interactions_list:
                if len(inter.get("participants", [])) >= 2:
                    edges.append({
                        "source": inter["participants"][0],
                        "target": inter["participants"][1],
                        "type": inter["interaction_type"],
                        "duration": inter.get("duration"),
                        "distance_profile": inter.get("distance_profile"),
                        "approach_velocity": inter.get("approach_velocity"),
                        "trajectory_intersection": inter.get("trajectory_intersection"),
                        "directional_pressure": inter.get("directional_pressure"),
                    })
            behavioral_ctx = evidence_metadata.get("behavioral_context", {})
            behavioral_timeline = evidence_metadata.get("behavioral_timeline", {})
            interaction_graph = {
                "nodes": nodes,
                "edges": edges,
                "behavioral_summary": behavioral_ctx.get("interaction_telemetry", {}),
                "motion_energy": behavioral_ctx.get("motion_energy", {}),
                "temporal_sequences": behavioral_ctx.get("temporal_sequences", {}),
                "behavioral_timeline": behavioral_timeline,
                "replay_markers": behavioral_timeline.get("replay_markers", []) if isinstance(behavioral_timeline, dict) else [],
            }

            # Track Memory compilation
            track_memory_list = []
            for tid in seen_track_ids:
                mem = person_memory[tid]
                track_memory_list.append({
                    "track_id": int(tid),
                    "visit_history": mem["visit_history"],
                    "repeat_presence": mem["repeat_presence"],
                    "interactions_history": mem["interactions_history"]
                })

            # Compile legacy yolo_metadata (evidence fields only — no threat labels)
            unique_states = list(set(p["posture"] for p in postures_summary_list))
            unique_activities = list(unique_states)

            unique_interactions = []
            for inter in interactions_list:
                unique_interactions.append(inter["interaction_type"])
            if not unique_interactions:
                unique_interactions = ["none"]
            else:
                unique_interactions = list(set(unique_interactions))
            
            trajectory_zones = []
            for tid in seen_track_ids:
                mem = person_memory[tid]
                zones_visited = []
                for z in mem["zone_history"]:
                    if z != "Unknown" and (not zones_visited or zones_visited[-1] != z):
                        zones_visited.append(z)
                if zones_visited:
                    trajectory_zones.append(" -> ".join(zones_visited))
            if trajectory_zones:
                trajectory_summary = " | ".join(trajectory_zones)
            else:
                trajectory_summary = f"stationary in {dominant_zone}"

            avg_speed = round(total_speed / max(1, active_people), 1)
            movement_pattern = "normal"
            if avg_speed > 45.0:
                movement_pattern = "rapid"
            elif avg_speed < 5.0:
                movement_pattern = "stationary"

            yolo_metadata = {
                "people_count": active_people,
                "objects_detected": ["person", "chair", "desk"],
                "activities": unique_activities,
                "possible_states": evidence_metadata.get("possible_states_aggregate", []),
                "evidence_indicators": evidence_metadata.get("evidence_indicators", []),
                "movement_pattern": movement_pattern,
                "postures": unique_states,
                "interactions": unique_interactions,
                "zone": dominant_zone,
                "duration": round((FRAME_BUFFER_SECONDS / 2) + POST_EVENT_SECONDS, 1),
                "trajectory_summary": trajectory_summary,
            }
            
            current_event_data = {
                "event_id": event_id,
                "timestamp": datetime.now().isoformat(),
                "camera_name": Path(video_path).name,
                "people_count": active_people,
                "tracked_ids": list(seen_track_ids),
                "persons_data": persons_data,
                "deterministic_summary": deterministic_summary,
                "zone": dominant_zone,
                "duration": round((FRAME_BUFFER_SECONDS/2) + POST_EVENT_SECONDS, 1),
                "average_speed": round(total_speed / max(1, active_people), 1),
                "frame_timestamp": datetime.now().isoformat(),
                "activity_context": generate_chronological_summary(scene_chronology),
                "posture_history": json.dumps(postures_summary_list),
                "interactions": json.dumps(interactions_list),
                "scene_graph": json.dumps(current_scene_graph),
                "yolo_metadata": yolo_metadata,
                "evidence_metadata": json.dumps(evidence_metadata),
                "behavioral_context": json.dumps(evidence_metadata.get("behavioral_context", {})),
                "temporal_sequences": json.dumps(evidence_metadata.get("temporal_sequences", {})),
                "behavioral_timeline": json.dumps(evidence_metadata.get("behavioral_timeline", {})),
                "videodb_evidence": json.dumps(videodb_evidence),
                "floor_evidence": json.dumps(floor_evidence),
                "interaction_graph": json.dumps(interaction_graph),
                "scene_anomaly": json.dumps(scene_anomaly),
                "track_memory": json.dumps(track_memory_list),
            }
            
            recording_event = True
            post_event_counter = POST_EVENT_FRAMES
            current_snapshots = [frame.copy()]  # Start snapshot
            scene_chronology = []  # reset chronology list after trigger
            logger.info(f"[Pipeline] Semantic event triggered: {deterministic_summary}")
        
        # Memory Cleanup for stale tracks
        for stale_id in list(person_memory.keys()):
            if stale_id not in seen_track_ids:
                if (now - person_memory[stale_id]["last_seen"]) > 3.0:
                    del person_memory[stale_id]
                    
        frame_buffer.append(frame.copy())
        
        # Handle event snapshots capturing & dispatch
        if recording_event:
            post_event_counter -= 1
            if post_event_counter == POST_EVENT_FRAMES // 2:
                current_snapshots.append(frame.copy())
            elif post_event_counter <= 0:
                current_snapshots.append(frame.copy())
                executor.submit(
                    async_event_processing,
                    current_event_data,
                    current_snapshots,
                    list(frame_buffer)
                )
                recording_event = False
                current_event_data = None
                current_snapshots = []
                
        # Phase 2: Compute behavior string for HUD
        _beh_states = []
        for _tid in seen_track_ids:
            _m = person_memory.get(_tid)
            if _m:
                _beh_states.append(_m.get("primary_state", "standing"))
        if _beh_states:
            _cached_behavior_str = max(set(_beh_states), key=_beh_states.count).replace('_', ' ').title()
        else:
            _cached_behavior_str = "Normal"

        # Phase 2: Update pipeline status
        _pipeline_status["vision"] = "Running"
        _pipeline_status["tracking"] = "Running"

        # Phase 2: Draw HUD panels on detection frames
        _gem_str = get_gemini_status()
        _ai_lines = build_ai_status_lines(get_fps(), _cached_person_count, _cached_active_ids,
                                           _cached_object_counts, _cached_behavior_str, _gem_str)
        draw_hud_panel(frame, _ai_lines, 8, 8, min_width=230)
        _reasoning_disp = "Analyzing Scene..." if _gem_str == "Processing..." else (
            "Summary Generated" if _gem_str == "Summary Generated" else "Ready")
        _pl_lines = build_pipeline_status_lines(_reasoning_disp)
        draw_hud_panel(frame, _pl_lines, TARGET_WIDTH - 260, 8, min_width=240)

        if SHOW_WINDOW:
            cv2.imshow("Sentinel AI Pipeline", frame)
            if cv2.waitKey(1) & 0xFF == ord('q'):
                logger.info("User requested termination.")
                break

except Exception as ex:
    logger.error(f"Uncaught pipeline error: {ex}", exc_info=True)

finally:
    logger.info("Cleaning up resources...")
    if recording_event and current_event_data:
        executor.submit(
            async_event_processing,
            current_event_data,
            current_snapshots,
            list(frame_buffer)
        )
    executor.shutdown(wait=True)
    cap.release()
    cv2.destroyAllWindows()
    logger.info("Terminated cleanly.")
    sys.exit(0)
