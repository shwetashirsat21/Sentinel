"""Instability propagation telemetry across entities."""

from typing import Any, Dict, List


def build_instability_telemetry(
    stability_by_track: Dict[int, Dict[str, Any]],
    interaction_edges: List[Dict[str, Any]],
) -> Dict[str, Any]:
    destabilized_ids = [
        tid for tid, s in stability_by_track.items() if s.get("destabilized")
    ]
    max_drop = 0.0
    propagation = 0.0
    for tid, s in stability_by_track.items():
        max_drop = max(max_drop, s.get("vertical_stability_drop", 0))
    if interaction_edges:
        propagation = max(e.get("instability_propagation", 0) for e in interaction_edges)

    return {
        "destabilized_entity_count": len(destabilized_ids),
        "destabilized_track_ids": destabilized_ids,
        "max_vertical_stability_drop": round(max_drop, 2),
        "instability_propagation_index": round(propagation, 2),
        "recovery_in_progress": any(
            s.get("recovery_attempt") for s in stability_by_track.values()
        ),
    }
