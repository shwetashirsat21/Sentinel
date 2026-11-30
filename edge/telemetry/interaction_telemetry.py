"""Neutral interaction telemetry schema helpers."""

from typing import Any, Dict, List


def format_interaction_edge(edge: Dict[str, Any]) -> Dict[str, Any]:
    """Public-facing interaction telemetry (no threat labels)."""
    return {
        "track_a": edge.get("track_a"),
        "track_b": edge.get("track_b"),
        "proximity_duration": edge.get("proximity_duration"),
        "approach_velocity": edge.get("approach_velocity"),
        "trajectory_intersection": edge.get("trajectory_intersection"),
        "movement_synchronization": edge.get("movement_synchronization"),
        "directional_pressure": edge.get("directional_pressure"),
        "instability_propagation": edge.get("instability_propagation"),
        "interaction_type": edge.get("interaction_type"),
        "distance": edge.get("distance"),
    }


def aggregate_interaction_telemetry(edges: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not edges:
        return {
            "active_interactions": 0,
            "max_approach_velocity": 0.0,
            "max_trajectory_intersection": 0.0,
            "max_proximity_duration": 0.0,
        }
    return {
        "active_interactions": len(edges),
        "max_approach_velocity": round(max(e.get("approach_velocity", 0) for e in edges), 2),
        "max_trajectory_intersection": round(
            max(e.get("trajectory_intersection", 0) for e in edges), 2
        ),
        "max_proximity_duration": round(max(e.get("proximity_duration", 0) for e in edges), 1),
        "rapid_convergence_count": sum(
            1 for e in edges if e.get("interaction_type") == "rapid_convergence"
        ),
    }
