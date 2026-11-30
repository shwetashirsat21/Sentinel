"""
Layer 2–3 interpretation schemas: probabilistic hypotheses and conservative semantics.
"""

from typing import List, TypedDict


class PossibleState(TypedDict):
    state: str
    confidence: float


class SoftInterpretation(TypedDict, total=False):
    possible_states: List[PossibleState]
    primary_state: str
    interpretation_confidence: float
    ambiguity_level: str
    requires_review: bool
    context_adjustments: List[str]


class ConservativeSemanticOutput(TypedDict, total=False):
    summary: str
    review_priority: str
    event_type: str
    confidence: float
    reasoning: List[str]
    timeline: List[str]
    scene_summary: str
    evidence_profile: List[str]
    observable_assessment: str
    uncertainty_notes: str
