"""
Layer 3 — Pre-Gemini conservative semantic packaging.
Ensures only evidence-based, uncertainty-aware payloads reach Gemini.
"""

import json
from typing import Any, Dict, List


def build_evidence_metadata_for_event(
    track_bundles: List[Dict[str, Any]],
    scene_environment: Dict[str, Any],
    accumulated_evidence: Dict[str, Any],
    interactions: List[Dict],
) -> Dict[str, Any]:
    """
    Evidence-first metadata for Gemini and VideoDB — no deprecated threat labels.
    """
    evidence_indicators: List[str] = []
    per_track = []

    for bundle in track_bundles:
        tid = bundle.get("track_id")
        pose = bundle.get("pose", {})
        motion = bundle.get("motion", {})
        floor = bundle.get("floor", {})
        interp = bundle.get("interpretation", {})
        env = bundle.get("environmental_context", {})

        states = [s["state"] for s in interp.get("possible_states", [])[:3]]
        per_track.append({
            "track_id": tid,
            "zone": env.get("zone", "Unknown"),
            "telemetry": {
                "torso_angle": pose.get("torso_angle"),
                "hip_height_ratio": pose.get("hip_height_ratio"),
                "ground_proximity": pose.get("ground_proximity"),
                "motion_speed": motion.get("motion_speed"),
                "body_compactness": pose.get("body_compactness"),
            },
            "possible_states": interp.get("possible_states", []),
            "interpretation_confidence": interp.get("interpretation_confidence"),
            "ambiguity_level": interp.get("ambiguity_level"),
            "requires_review": interp.get("requires_review"),
            "floor_proximity_confidence": floor.get("floor_proximity_confidence"),
            "impact_probability": floor.get("impact_probability"),
            "counter_nearby": env.get("counter_nearby", False),
            "desk_lean_likely": env.get("desk_lean_likely", False),
        })

        if motion.get("motion_speed", 99) < 4:
            evidence_indicators.append("low_velocity")
        if pose.get("torso_angle", 0) > 30:
            evidence_indicators.append("torso_lowered")
        if env.get("counter_nearby"):
            evidence_indicators.append("counter_nearby")
        if floor.get("floor_proximity_confidence", 0) > 0.5:
            evidence_indicators.append("floor_proximity_elevated")

    interaction_records = []
    for i in interactions:
        if isinstance(i, dict) and i.get("participants"):
            interaction_records.append({
                "type": i.get("interaction_type", i.get("type")),
                "participants": i.get("participants", []),
                "duration": i.get("duration") or i.get("proximity_duration"),
                "approach_velocity": i.get("approach_velocity"),
                "trajectory_intersection": i.get("trajectory_intersection"),
            })

    if interaction_records:
        evidence_indicators.append("active_interaction")
        if any(i.get("approach_velocity", 0) and i["approach_velocity"] > 15 for i in interaction_records):
            evidence_indicators.append("rapid_approach")
        if any((i.get("trajectory_intersection") or 0) > 0.55 for i in interaction_records):
            evidence_indicators.append("trajectory_convergence")

    return {
        "people_count": len(track_bundles),
        "evidence_indicators": list(set(evidence_indicators)),
        "possible_states_aggregate": _aggregate_states(track_bundles),
        "per_track_evidence": per_track,
        "environmental_context": scene_environment,
        "accumulated_evidence": accumulated_evidence,
        "interactions": interaction_records,
        "movement_pattern": _infer_movement_pattern(track_bundles),
    }


def _aggregate_states(track_bundles: List[Dict]) -> List[str]:
    states = set()
    for b in track_bundles:
        for s in b.get("interpretation", {}).get("possible_states", [])[:2]:
            states.add(s["state"])
    return sorted(states)


def _infer_movement_pattern(track_bundles: List[Dict]) -> str:
    speeds = [b.get("motion", {}).get("motion_speed", 0) for b in track_bundles]
    if not speeds:
        return "unknown"
    avg = sum(speeds) / len(speeds)
    if avg > 45:
        return "rapid"
    if avg < 5:
        return "stationary"
    return "locomotion"


def build_videodb_evidence_metadata(evidence_metadata: Dict[str, Any]) -> Dict[str, Any]:
    """VideoDB indexing fields — evidence + behavioral search facets."""
    indicators = evidence_metadata.get("evidence_indicators", [])
    behavioral = evidence_metadata.get("behavioral_context", {})
    sequences = evidence_metadata.get("temporal_sequences", {})
    inter_tel = behavioral.get("interaction_telemetry", {})
    motion = behavioral.get("motion_energy", {})
    timeline = evidence_metadata.get("behavioral_timeline", {})
    timeline_events = timeline.get("events", []) if isinstance(timeline, dict) else []

    return {
        "torso_lowered": "torso_lowered" in indicators,
        "low_velocity": "low_velocity" in indicators,
        "counter_nearby": "counter_nearby" in indicators,
        "rapid_approach": "rapid_approach" in indicators,
        "trajectory_convergence": "trajectory_convergence" in indicators,
        "possible_states": evidence_metadata.get("possible_states_aggregate", []),
        "motion_pattern": evidence_metadata.get("movement_pattern"),
        "requires_review": any(
            t.get("requires_review") for t in evidence_metadata.get("per_track_evidence", [])
        )
        or sequences.get("requires_sequence_review", False),
        "interpretation_confidence": _avg_confidence(evidence_metadata),
        "max_approach_velocity": inter_tel.get("max_approach_velocity"),
        "motion_chaos_index": motion.get("chaos_index"),
        "evidence_chain_ids": [c.get("chain_id") for c in sequences.get("evidence_chains", [])],
        "destabilization_events": behavioral.get("instability_telemetry", {}).get(
            "destabilized_entity_count", 0
        )
        > 0,
        "behavioral_event_types": [
            e.get("event_type") for e in timeline_events if e.get("event_type")
        ],
        "behavioral_timeline": {
            "timeline": timeline.get("timeline", []) if isinstance(timeline, dict) else [],
            "replay_markers": timeline.get("replay_markers", []) if isinstance(timeline, dict) else [],
        },
    }


def _avg_confidence(evidence_metadata: Dict) -> float:
    tracks = evidence_metadata.get("per_track_evidence", [])
    if not tracks:
        return 0.5
    vals = [t.get("interpretation_confidence", 0.5) for t in tracks]
    return round(sum(vals) / len(vals), 2)
