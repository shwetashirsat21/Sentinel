"""
Detects behavioral evidence chains over rolling windows — NOT violence classification.
"""

from typing import Any, Dict, List, Optional

from edge.temporal.temporal_memory import TemporalMemory


class TemporalSequenceEngine:
    """
    Sequence templates as evidence chains:
    A: rapid approach → convergence → destabilization → floor proximity → suppression
    B: repeated pursuit / convergence cycles
    C: crowd chaos + instability propagation
    """

    def __init__(self, memory: TemporalMemory, window_seconds: float = 15.0):
        self.memory = memory
        self.window_seconds = window_seconds
        self._active_chains: List[Dict[str, Any]] = []

    def evaluate(
        self,
        now: float,
        interaction_edges: List[Dict[str, Any]],
        stability_by_track: Dict[int, Dict[str, Any]],
        motion_energy: Dict[str, Any],
        dynamics_pairs: List[Dict[str, Any]],
        track_bundles: Dict[int, Dict[str, Any]],
    ) -> Dict[str, Any]:
        chains: List[Dict[str, Any]] = []
        uncertainty = 1.0

        # Sequence A: approach → destabilization → ground proximity
        for edge in interaction_edges:
            chain = self._detect_approach_destabilization_chain(
                edge, stability_by_track, track_bundles, now
            )
            if chain:
                chains.append(chain)
                uncertainty *= 1.0 - chain.get("confidence", 0) * 0.15

        # Sequence B: pursuit / repeated convergence
        for edge in interaction_edges:
            if edge.get("interaction_type") in ("pursuit_pattern", "rapid_convergence", "sustained_approach"):
                hist = self.memory.get_interaction_history(
                    edge["track_a"], edge["track_b"], since=now - self.window_seconds
                )
                if len(hist) >= 5:
                    approaches = sum(1 for h in hist if h.get("approach_velocity", 0) > 10)
                    if approaches >= 3:
                        chains.append({
                            "chain_id": "B_repeated_convergence",
                            "description": "repeated approach or convergence pattern",
                            "confidence": min(0.85, 0.4 + approaches * 0.08),
                            "participants": edge.get("participants", []),
                            "evidence_steps": ["repeated_approach", "sustained_proximity"],
                        })

        # Sequence C: scene chaos + instability
        if motion_energy.get("chaos_index", 0) > 0.55:
            destabs = self.memory.get_recent_destabilizations(self.window_seconds, now)
            if len(destabs) >= 1 or motion_energy.get("acceleration_spike_detected"):
                chains.append({
                    "chain_id": "C_chaos_instability",
                    "description": "elevated scene motion chaos with instability events",
                    "confidence": min(0.8, motion_energy.get("chaos_index", 0)),
                    "evidence_steps": [
                        "chaos_index_elevated",
                        "instability_or_acceleration",
                    ],
                })

        # Suppression sequence from dynamics
        for dyn in dynamics_pairs:
            if dyn.get("suppression_duration", 0) > 3.0 and dyn.get("upright_near_grounded"):
                chains.append({
                    "chain_id": "suppression_proximity",
                    "description": "prolonged proximity after grounded/asymmetric posture",
                    "confidence": min(0.82, 0.5 + dyn.get("dominance_asymmetry", 0) * 0.4),
                    "participants": [dyn.get("track_a"), dyn.get("track_b")],
                    "evidence_steps": [
                        "grounded_entity_persistence",
                        "upright_near_grounded",
                        f"suppression_duration_{dyn.get('suppression_duration')}",
                    ],
                })

        self._active_chains = chains
        return {
            "evidence_chains": chains,
            "chain_count": len(chains),
            "sequence_uncertainty": round(max(0.15, uncertainty), 2),
            "requires_sequence_review": len(chains) > 0 and any(
                c.get("confidence", 0) > 0.55 for c in chains
            ),
        }

    def _detect_approach_destabilization_chain(
        self,
        edge: Dict,
        stability_by_track: Dict[int, Dict],
        track_bundles: Dict[int, Dict],
        now: float,
    ) -> Optional[Dict]:
        steps = []
        conf = 0.0

        if edge.get("approach_velocity", 0) > 12 or edge.get("distance_profile") == "rapid_convergence":
            steps.append("rapid_approach")
            conf += 0.2
        if edge.get("trajectory_intersection", 0) > 0.5:
            steps.append("trajectory_convergence")
            conf += 0.2

        participants = edge.get("participants", [])
        destab_tid = None
        for tid in participants:
            stab = stability_by_track.get(tid, {})
            if stab.get("destabilized") or stab.get("vertical_stability_drop", 0) > 0.4:
                steps.append(f"destabilization_track_{tid}")
                destab_tid = tid
                conf += 0.25

        if destab_tid is not None:
            bundle = track_bundles.get(destab_tid, {})
            floor = bundle.get("floor", {})
            if floor.get("floor_proximity_confidence", 0) > 0.45:
                steps.append("floor_proximity_increase")
                conf += 0.2
            motion = bundle.get("motion", {})
            if motion.get("prolonged_stationary") or motion.get("motionless_duration", 0) > 2:
                steps.append("motion_suppression")
                conf += 0.15

        if len(steps) < 3:
            return None

        return {
            "chain_id": "A_approach_destabilization",
            "description": "approach and convergence followed by destabilization evidence",
            "confidence": round(min(0.9, conf), 2),
            "participants": participants,
            "evidence_steps": steps,
        }
