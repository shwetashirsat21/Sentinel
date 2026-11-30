"""
Environmental context adjustments — downgrade misinterpretations near counters/desks.
"""

from typing import Dict, List

from edge.schemas.interpretation_schema import PossibleState


def apply_context_adjustments(
    possible_states: List[PossibleState],
    environmental_context: Dict,
) -> List[PossibleState]:
    """
    Downgrade collapse/lying hypotheses when counter/desk context is likely.
    Favor leaning over collapse near reception/counter geometry.
    """
    if not possible_states:
        return possible_states

    counter = environmental_context.get("counter_nearby", False)
    desk_lean = environmental_context.get("desk_lean_likely", False)
    near_structure = environmental_context.get("torso_lowered_near_structure", False)

    if not (counter or desk_lean or near_structure):
        return possible_states

    adjusted = []
    for s in possible_states:
        state = s["state"]
        conf = s["confidence"]
        if state in ("lying", "possible_collapse", "crawling", "low_height_stationary"):
            conf *= 0.45
            adjusted.append({"state": "leaning", "confidence": min(0.72, conf + 0.25)})
            adjusted.append({"state": "bending", "confidence": min(0.65, conf + 0.2)})
        elif state == "torso_lowered":
            adjusted.append({"state": state, "confidence": min(0.8, conf + 0.1)})
        else:
            adjusted.append({"state": state, "confidence": conf})

    if counter or desk_lean:
        has_leaning = any(a["state"] == "leaning" for a in adjusted)
        if not has_leaning:
            adjusted.append({"state": "leaning", "confidence": 0.58})

    merged: Dict[str, float] = {}
    for a in adjusted:
        merged[a["state"]] = max(merged.get(a["state"], 0), a["confidence"])
    result = [{"state": k, "confidence": round(v, 2)} for k, v in merged.items()]
    result.sort(key=lambda x: x["confidence"], reverse=True)
    return result[:6]
