"""
Scene-level multi-entity behavioral reasoning.
"""

from typing import Any, Dict, List

from edge.telemetry.instability_telemetry import build_instability_telemetry
from edge.telemetry.interaction_telemetry import (
    aggregate_interaction_telemetry,
    format_interaction_edge,
)


def build_scene_behavioral_context(
    interaction_edges: List[Dict[str, Any]],
    dynamics_pairs: List[Dict[str, Any]],
    dynamics_summary: Dict[str, Any],
    motion_energy: Dict[str, Any],
    sequence_result: Dict[str, Any],
    stability_by_track: Dict[int, Dict[str, Any]],
    uncertainty_propagation: Dict[str, float],
) -> Dict[str, Any]:
    """Full scene-level behavioral package for Gemini and VideoDB."""
    interaction_tel = aggregate_interaction_telemetry(interaction_edges)
    instability_tel = build_instability_telemetry(stability_by_track, interaction_edges)

    interaction_chains = []
    for chain in sequence_result.get("evidence_chains", []):
        interaction_chains.append({
            "chain_id": chain.get("chain_id"),
            "steps": chain.get("evidence_steps", []),
            "confidence": chain.get("confidence"),
            "participants": chain.get("participants", []),
        })

    return {
        "interaction_graph": {
            "edges": [format_interaction_edge(e) for e in interaction_edges],
            "edge_count": len(interaction_edges),
        },
        "interaction_telemetry": interaction_tel,
        "interaction_dynamics": {
            "pairs": dynamics_pairs,
            "summary": dynamics_summary,
        },
        "motion_energy": motion_energy,
        "instability_telemetry": instability_tel,
        "temporal_sequences": {
            "chains": interaction_chains,
            "chain_count": sequence_result.get("chain_count", 0),
            "sequence_uncertainty": sequence_result.get("sequence_uncertainty", 1.0),
            "requires_sequence_review": sequence_result.get("requires_sequence_review", False),
        },
        "uncertainty_propagation": uncertainty_propagation,
        "entity_count": len(stability_by_track),
    }


def compute_uncertainty_propagation(
    track_bundles: List[Dict[str, Any]],
    sequence_uncertainty: float,
) -> Dict[str, float]:
    """Layered uncertainty — do not collapse early."""
    confs = []
    for b in track_bundles:
        interp = b.get("interpretation", {})
        confs.append(interp.get("interpretation_confidence", 0.5))
    tracking_quality = sum(confs) / len(confs) if confs else 0.5
    behavioral_certainty = tracking_quality * sequence_uncertainty
    semantic_certainty = behavioral_certainty * 0.9

    return {
        "tracking_quality": round(tracking_quality, 2),
        "interaction_certainty": round(behavioral_certainty, 2),
        "behavioral_certainty": round(behavioral_certainty, 2),
        "semantic_certainty": round(semantic_certainty, 2),
        "escalation_suppression_factor": round(max(0.3, 1.0 - (1 - behavioral_certainty)), 2),
    }
