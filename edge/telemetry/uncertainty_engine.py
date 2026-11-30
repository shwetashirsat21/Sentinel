"""
Confidence, ambiguity, and review-required scoring for interpretations.
"""

from typing import List

from edge.schemas.interpretation_schema import PossibleState, SoftInterpretation


def compute_ambiguity(possible_states: List[PossibleState]) -> str:
    if not possible_states:
        return "high"
    confidences = [s["confidence"] for s in possible_states[:3]]
    if len(confidences) < 2:
        return "medium"
    top, second = confidences[0], confidences[1]
    gap = top - second
    if top < 0.5:
        return "high"
    if gap < 0.15:
        return "high"
    if gap < 0.25:
        return "medium"
    return "low"


def build_uncertainty_metadata(
    possible_states: List[PossibleState],
    telemetry_quality: float = 1.0,
    context_downgrade_applied: bool = False,
) -> SoftInterpretation:
    """
    Layer 2 uncertainty wrapper around probabilistic states.
    """
    if not possible_states:
        return {
            "possible_states": [{"state": "unknown", "confidence": 0.3}],
            "primary_state": "unknown",
            "interpretation_confidence": 0.3,
            "ambiguity_level": "high",
            "requires_review": True,
            "context_adjustments": [],
        }

    sorted_states = sorted(possible_states, key=lambda x: x["confidence"], reverse=True)
    primary = sorted_states[0]["state"]
    top_conf = sorted_states[0]["confidence"]
    ambiguity = compute_ambiguity(sorted_states)

    interp_conf = top_conf * telemetry_quality
    if context_downgrade_applied:
        interp_conf *= 0.85

    requires_review = (
        ambiguity == "high"
        or interp_conf < 0.55
        or (primary in ("lying", "collapse") and interp_conf < 0.75)
    )

    adjustments = []
    if context_downgrade_applied:
        adjustments.append("environmental_context_downgrade")

    return {
        "possible_states": sorted_states[:5],
        "primary_state": primary,
        "interpretation_confidence": round(interp_conf, 2),
        "ambiguity_level": ambiguity,
        "requires_review": requires_review,
        "context_adjustments": adjustments,
    }
