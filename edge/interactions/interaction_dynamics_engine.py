"""
Dominance / suppression telemetry — evidence between entities, not psychological labels.
"""

from typing import Any, Dict, List, Optional


GROUNDED_STATES = {
    "lying",
    "lying_down",
    "low_height_stationary",
    "crawling",
    "possible_collapse",
}
UPRIGHT_STATES = {"standing", "walking", "running", "upright", "locomotion"}


class InteractionDynamicsEngine:
    """Computes multi-entity asymmetry and suppression-duration evidence."""

    def analyze_pair(
        self,
        edge: Dict[str, Any],
        mem_a: Dict[str, Any],
        mem_b: Dict[str, Any],
        stability_a: Dict[str, Any],
        stability_b: Dict[str, Any],
        now: float,
    ) -> Dict[str, Any]:
        state_a = mem_a.get("primary_state", mem_a.get("last_posture", "unknown"))
        state_b = mem_b.get("primary_state", mem_b.get("last_posture", "unknown"))

        grounded_a = self._is_grounded(state_a, mem_a, stability_a)
        grounded_b = self._is_grounded(state_b, mem_b, stability_b)
        upright_a = state_a in UPRIGHT_STATES or mem_a.get("speed", 0) > 8
        upright_b = state_b in UPRIGHT_STATES or mem_b.get("speed", 0) > 8

        dominance_asymmetry = self._dominance_asymmetry(
            grounded_a, grounded_b, upright_a, upright_b, edge, stability_a, stability_b
        )

        escape_prob = self._escape_probability(
            grounded_a, grounded_b, mem_a, mem_b, edge
        )

        suppression_duration = 0.0
        if grounded_a or grounded_b:
            suppression_duration = edge.get("proximity_duration", 0) if edge.get(
                "sustained_contact"
            ) else 0.0

        grounded_persistence = (grounded_a or grounded_b) and edge.get(
            "proximity_duration", 0
        ) > 3.0

        blocking = edge.get("directional_pressure", 0) > 0.5 and edge.get(
            "approach_velocity", 0
        ) > 5

        pursuit_asymmetry = 0.0
        if edge.get("interaction_type") == "pursuit_pattern":
            speed_a = float(mem_a.get("speed", 0))
            speed_b = float(mem_b.get("speed", 0))
            pursuit_asymmetry = abs(speed_a - speed_b) / max(speed_a, speed_b, 1.0)

        return {
            "track_a": edge.get("track_a"),
            "track_b": edge.get("track_b"),
            "dominance_asymmetry": round(dominance_asymmetry, 2),
            "escape_probability": round(escape_prob, 2),
            "suppression_duration": round(suppression_duration, 1),
            "grounded_entity_persistence": grounded_persistence,
            "directional_blocking": blocking,
            "pursuit_asymmetry": round(pursuit_asymmetry, 2),
            "upright_near_grounded": (upright_a and grounded_b) or (upright_b and grounded_a),
            "entity_proximity_duration": edge.get("proximity_duration", 0),
        }

    def scene_dynamics_summary(
        self, pair_metrics: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        if not pair_metrics:
            return {
                "max_dominance_asymmetry": 0.0,
                "max_suppression_duration": 0.0,
                "any_grounded_persistence": False,
                "pair_count": 0,
            }
        return {
            "max_dominance_asymmetry": round(
                max(p.get("dominance_asymmetry", 0) for p in pair_metrics), 2
            ),
            "max_suppression_duration": round(
                max(p.get("suppression_duration", 0) for p in pair_metrics), 1
            ),
            "any_grounded_persistence": any(
                p.get("grounded_entity_persistence") for p in pair_metrics
            ),
            "any_upright_near_grounded": any(p.get("upright_near_grounded") for p in pair_metrics),
            "pair_count": len(pair_metrics),
        }

    def _is_grounded(
        self, state: str, mem: Dict, stability: Dict
    ) -> bool:
        if state in GROUNDED_STATES:
            return True
        if mem.get("floor_proximity_confidence", 0) > 0.55:
            return True
        if stability.get("vertical_stability_drop", 0) > 0.5:
            return True
        return False

    def _dominance_asymmetry(
        self,
        grounded_a: bool,
        grounded_b: bool,
        upright_a: bool,
        upright_b: bool,
        edge: Dict,
        stab_a: Dict,
        stab_b: Dict,
    ) -> float:
        score = 0.0
        if grounded_a and upright_b:
            score = 0.65 + edge.get("proximity_duration", 0) / 20.0
        elif grounded_b and upright_a:
            score = 0.65 + edge.get("proximity_duration", 0) / 20.0
        elif stab_a.get("instability_duration", 0) > stab_b.get("instability_duration", 0) + 1:
            score = 0.4 + stab_a.get("vertical_stability_drop", 0) * 0.3
        elif stab_b.get("instability_duration", 0) > stab_a.get("instability_duration", 0) + 1:
            score = 0.4 + stab_b.get("vertical_stability_drop", 0) * 0.3
        score += edge.get("directional_pressure", 0) * 0.2
        return min(1.0, score)

    def _escape_probability(
        self, grounded_a: bool, grounded_b: bool, mem_a: Dict, mem_b: Dict, edge: Dict
    ) -> float:
        """Low escape probability = grounded entity not separating."""
        if not (grounded_a or grounded_b):
            return 0.5
        grounded_mem = mem_a if grounded_a else mem_b
        other_mem = mem_b if grounded_a else mem_a
        if grounded_mem.get("motionless_duration", 0) > 2.0 and other_mem.get(
            "speed", 0
        ) < 8:
            return max(0.1, 0.5 - edge.get("proximity_duration", 0) / 15.0)
        if other_mem.get("speed", 0) > 20:
            return 0.7
        return 0.35
