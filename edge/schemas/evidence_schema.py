"""
Accumulated evidence schema for temporal risk scoring.
"""

from typing import Any, Dict, List, Optional, TypedDict


class EvidenceContribution(TypedDict):
    signal: str
    weight: float
    value: float
    track_id: Optional[int]


class AccumulatedEvidence(TypedDict, total=False):
    risk_score: float
    contributions: List[EvidenceContribution]
    evidence_decay_applied: bool
    hysteresis_state: str
    requires_review: bool


# Deprecated semantic labels — map to neutral display for backward compatibility
DEPRECATED_POSTURE_LABELS = {
    "defensive_posture": "compact_upper_body",
    "fallen_person": "low_height_stationary",
    "dragging_posture": "low_height_moving",
    "abnormal_behavior": "review_required",
}
