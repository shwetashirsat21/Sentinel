"""
Temporal evidence accumulation: per-track, interaction, kinetic, sequence chains.
Confidence propagation, decay, hysteresis, uncertainty retention.
"""

from typing import Any, Dict, List, Optional

from edge.schemas.evidence_schema import AccumulatedEvidence, EvidenceContribution

DEFAULT_WEIGHTS = {
    # Per-track (legacy)
    "prolonged_floor_contact": 0.25,
    "unusual_trajectory": 0.15,
    "rapid_descent": 0.30,
    "motionlessness_duration": 0.12,
    "high_impact_probability": 0.28,
    "compact_upper_body": 0.05,
    "rapid_motion": 0.08,
    "close_proximity_interaction": 0.10,
    # Behavioral / interaction
    "trajectory_convergence": 0.20,
    "rapid_approach": 0.18,
    "destabilization_event": 0.40,
    "suppression_duration": 0.50,
    "dominance_asymmetry": 0.22,
    "chaos_index": 0.30,
    "acceleration_spike": 0.25,
    "approach_destabilization_chain": 0.45,
    "suppression_proximity_chain": 0.48,
    "crowd_chaos_chain": 0.28,
    "rapid_convergence": 0.22,
    "grounded_interaction_persistence": 0.35,
}

HYSTERESIS_LOW = 0.25
HYSTERESIS_MEDIUM = 0.45
HYSTERESIS_HIGH = 0.65
HYSTERESIS_INTERACTION = 0.55

DECAY_FACTOR = 0.92


class EvidenceAccumulator:
    """Per-track, per-scene, and interaction temporal evidence with decay."""

    def __init__(self, weights: Optional[Dict[str, float]] = None):
        self.weights = dict(DEFAULT_WEIGHTS)
        if weights:
            self.weights.update(weights)
        self._track_scores: Dict[int, float] = {}
        self._contributions: Dict[int, List[EvidenceContribution]] = {}
        self._scene_score: float = 0.0
        self._scene_contributions: List[EvidenceContribution] = []
        self._chain_contributions: List[EvidenceContribution] = []
        self._uncertainty_factor: float = 1.0

    def register_signal(self, name: str, weight: float) -> None:
        self.weights[name] = weight

    def set_uncertainty_factor(self, factor: float) -> None:
        """From uncertainty propagation — suppresses escalation when low."""
        self._uncertainty_factor = max(0.25, min(1.0, factor))

    def accumulate_track(
        self,
        track_id: int,
        signals: Dict[str, float],
        decay: bool = True,
    ) -> float:
        prev = self._track_scores.get(track_id, 0.0)
        if decay:
            prev *= DECAY_FACTOR

        score = prev
        contribs: List[EvidenceContribution] = []

        for signal, value in signals.items():
            if value <= 0:
                continue
            w = self.weights.get(signal, 0.1)
            contribution = w * min(1.0, float(value)) * self._uncertainty_factor
            score += contribution
            contribs.append({
                "signal": signal,
                "weight": w,
                "value": round(float(value), 3),
                "track_id": track_id,
            })

        score = min(1.0, score)
        self._track_scores[track_id] = score
        self._contributions[track_id] = contribs
        return score

    def accumulate_scene(
        self,
        behavioral_signals: Dict[str, float],
        decay: bool = True,
    ) -> float:
        """Scene-level interaction/kinetic/sequence evidence."""
        prev = self._scene_score
        if decay:
            prev *= DECAY_FACTOR

        score = prev
        self._scene_contributions = []

        for signal, value in behavioral_signals.items():
            if value <= 0:
                continue
            w = self.weights.get(signal, 0.1)
            contribution = w * min(1.0, float(value)) * self._uncertainty_factor
            score += contribution
            self._scene_contributions.append({
                "signal": signal,
                "weight": w,
                "value": round(float(value), 3),
                "track_id": None,
            })

        score = min(1.0, score)
        self._scene_score = score
        return score

    def record_chain_contribution(self, chain_id: str, confidence: float, weight: float) -> None:
        self._chain_contributions.append({
            "signal": f"chain:{chain_id}",
            "weight": weight,
            "value": round(confidence, 3),
            "track_id": None,
        })

    def scene_aggregate(self, track_ids: List[int]) -> AccumulatedEvidence:
        track_max = max((self._track_scores.get(tid, 0.0) for tid in track_ids), default=0.0)
        combined = min(1.0, max(track_max, self._scene_score))

        all_contribs: List[EvidenceContribution] = []
        for tid in track_ids:
            all_contribs.extend(self._contributions.get(tid, []))
        all_contribs.extend(self._scene_contributions)
        all_contribs.extend(self._chain_contributions)

        has_interaction = any(
            c.get("signal", "").startswith("chain:")
            or c.get("signal") in ("trajectory_convergence", "suppression_duration", "approach_destabilization_chain")
            for c in all_contribs
        )

        if combined >= HYSTERESIS_HIGH:
            hysteresis = "elevated"
            requires_review = True
        elif combined >= HYSTERESIS_MEDIUM or (
            has_interaction and combined >= HYSTERESIS_INTERACTION
        ):
            hysteresis = "moderate"
            requires_review = True
        elif combined >= HYSTERESIS_LOW:
            hysteresis = "watch"
            requires_review = has_interaction and combined >= 0.35
        else:
            hysteresis = "low"
            requires_review = False

        return {
            "risk_score": round(combined, 3),
            "track_evidence_score": round(track_max, 3),
            "scene_evidence_score": round(self._scene_score, 3),
            "contributions": all_contribs,
            "evidence_decay_applied": True,
            "hysteresis_state": hysteresis,
            "requires_review": requires_review,
            "has_interaction_evidence": has_interaction,
            "uncertainty_factor_applied": round(self._uncertainty_factor, 2),
        }


def build_track_evidence_signals(
    floor: Dict[str, Any],
    motion: Dict[str, Any],
    interpretation: Dict[str, Any],
) -> Dict[str, float]:
    """Map per-track telemetry to accumulator signals."""
    signals: Dict[str, float] = {}

    floor_conf = floor.get("floor_proximity_confidence", 0)
    sustained = floor.get("sustained_ground_duration", 0)
    impact = floor.get("impact_probability", 0)
    speed = motion.get("motion_speed", 0)
    motionless = motion.get("motionless_duration", 0)
    descent = motion.get("descent_velocity", 0)
    variance = motion.get("trajectory_variance", 0)

    if floor_conf > 0.4 and sustained > 2.0 and floor.get("floor_plane_verified"):
        signals["prolonged_floor_contact"] = min(1.0, floor_conf * (sustained / 6.0))

    if impact > 0.5:
        signals["high_impact_probability"] = impact
    if descent > 0.2:
        signals["rapid_descent"] = min(1.0, descent * 2)

    if motionless > 3.0 and speed < 4:
        signals["motionlessness_duration"] = min(1.0, motionless / 8.0)

    if variance > 15:
        signals["unusual_trajectory"] = min(1.0, variance / 30.0)

    if speed > 45:
        signals["rapid_motion"] = 0.6

    primary = interpretation.get("primary_state", "")
    if primary == "compact_upper_body":
        signals["compact_upper_body"] = interpretation.get("interpretation_confidence", 0.5)

    return signals
