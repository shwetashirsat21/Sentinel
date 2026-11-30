"""
Environmental context from zones and geometry.
Supports contextual downgrades near counters, desks, seating.
"""

from typing import Any, Dict, List, Optional

# Zone names from zones.json map to environmental semantics
ZONE_CONTEXT_MAP = {
    "reception": {
        "environment_type": "counter_area",
        "near_counter": True,
        "near_desk": True,
        "furniture_likely": True,
        "typical_activities": ["waiting", "leaning", "interaction_at_counter"],
    },
    "sitting_area": {
        "environment_type": "seating_area",
        "near_seating": True,
        "furniture_likely": True,
        "typical_activities": ["sitting", "resting"],
    },
}

DEFAULT_CONTEXT = {
    "environment_type": "general",
    "near_counter": False,
    "near_desk": False,
    "near_seating": False,
    "furniture_likely": False,
    "typical_activities": [],
}


def get_zone_context(zone_name: str) -> Dict[str, Any]:
    ctx = dict(DEFAULT_CONTEXT)
    mapped = ZONE_CONTEXT_MAP.get(zone_name.lower() if zone_name else "", {})
    ctx.update(mapped)
    ctx["zone"] = zone_name or "Unknown"
    return ctx


def infer_spatial_context(
    zone: str,
    hip_height_ratio: float,
    ground_proximity: float,
    trajectory_y: Optional[float] = None,
    frame_height: float = 540,
) -> Dict[str, Any]:
    """
    Infer whether lowered posture is likely furniture-related (desk lean, counter wait).
    """
    ctx = get_zone_context(zone)
    desk_lean_likely = False
    counter_nearby = ctx.get("near_counter", False)

    if trajectory_y is not None and trajectory_y < 0.60 * frame_height:
        desk_lean_likely = True
    if hip_height_ratio < 0.55 and not ctx.get("near_seating"):
        desk_lean_likely = desk_lean_likely or counter_nearby
    if ground_proximity < 0.4 and hip_height_ratio < 0.5:
        desk_lean_likely = True

    ctx["desk_lean_likely"] = desk_lean_likely
    ctx["counter_nearby"] = counter_nearby
    ctx["torso_lowered_near_structure"] = desk_lean_likely or counter_nearby
    return ctx


def build_scene_environmental_summary(track_contexts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate environmental flags for an event."""
    any_counter = any(c.get("counter_nearby") for c in track_contexts)
    any_desk_lean = any(c.get("desk_lean_likely") for c in track_contexts)
    zones = list({c.get("zone", "Unknown") for c in track_contexts})
    return {
        "zones": zones,
        "counter_nearby": any_counter,
        "desk_lean_likely": any_desk_lean,
        "environment_summary": (
            "counter_or_desk_proximity" if any_counter or any_desk_lean else "open_area"
        ),
    }
