"""
Entity vertical stability, descent, balance disruption, recovery attempts.
"""

from typing import Any, Dict, List, Optional


class EntityStabilityEngine:
    """Per-track stability telemetry across time."""

    def __init__(self):
        self._state: Dict[int, Dict[str, Any]] = {}

    def update(
        self,
        track_id: int,
        mem: Dict[str, Any],
        pose: Dict[str, Any],
        motion: Dict[str, Any],
        now: float,
    ) -> Dict[str, Any]:
        prev = self._state.get(track_id, {})
        prev_stability = prev.get("vertical_stability", 1.0)
        descent_vel = float(motion.get("descent_velocity", 0))
        instability = float(mem.get("last_pose_instability", 0))
        ground_prox = float(pose.get("ground_proximity", 0))

        # Vertical stability drop on sudden descent
        stability_drop = 0.0
        if motion.get("vertical_drop_detected") or descent_vel > 0.15:
            stability_drop = min(1.0, 0.4 + descent_vel * 2.0)
        vertical_stability = max(0.0, prev_stability - stability_drop * 0.5)
        if ground_prox < 0.3 and descent_vel < 0.05:
            vertical_stability = min(1.0, vertical_stability + 0.05)

        # Instability duration tracking
        inst_start = prev.get("instability_start_time")
        if instability > 0.05:
            if inst_start is None:
                inst_start = now
            inst_duration = now - inst_start
        else:
            inst_start = None
            inst_duration = 0.0

        # Recovery attempt: stability rising after drop
        recovery_attempt = (
            prev.get("vertical_stability_drop", 0) > 0.4
            and vertical_stability > prev_stability + 0.08
        )

        destabilized = stability_drop > 0.35 or (
            ground_prox > 0.5 and motion.get("motion_speed", 99) < 5
        )

        primary = mem.get("primary_state", "unknown")
        state_transition = None
        if prev.get("was_stable") and destabilized:
            state_transition = f"{prev.get('last_primary', 'upright')}_to_destabilized"
        elif prev.get("was_destabilized") and vertical_stability > 0.7:
            state_transition = "recovery_attempt"

        tel = {
            "vertical_stability": round(vertical_stability, 2),
            "vertical_stability_drop": round(stability_drop, 2),
            "descent_velocity": round(descent_vel, 3),
            "balance_disruption": round(min(1.0, instability * 4 + stability_drop * 0.5), 2),
            "instability_duration": round(inst_duration, 1),
            "recovery_attempt": recovery_attempt,
            "destabilized": destabilized,
            "state_transition": state_transition,
        }

        self._state[track_id] = {
            **tel,
            "was_stable": not destabilized,
            "was_destabilized": destabilized,
            "last_primary": primary,
            "instability_start_time": inst_start,
            "vertical_stability": vertical_stability,
        }
        return tel

    def get(self, track_id: int) -> Dict[str, Any]:
        return dict(self._state.get(track_id, {}))

    def cleanup(self, active_ids: List[int]) -> None:
        for tid in list(self._state.keys()):
            if tid not in active_ids:
                del self._state[tid]
