"""
Scene-level kinetic telemetry: acceleration spikes, chaos, trajectory instability.
"""

from typing import Any, Dict, List

import numpy as np


class MotionEnergyEngine:
    """Aggregates per-frame scene motion energy from all active tracks."""

    def __init__(self):
        self._history: List[Dict[str, float]] = []

    def update_scene(
        self,
        person_memory: Dict[int, Dict],
        active_ids: List[int],
        now: float,
    ) -> Dict[str, Any]:
        speeds = []
        accelerations = []
        instabilities = []
        direction_changes = []

        for tid in active_ids:
            mem = person_memory.get(tid, {})
            speeds.append(float(mem.get("speed", 0)))
            sh = list(mem.get("speed_history", []))[-8:]
            if len(sh) >= 3:
                acc = np.diff(sh)
                accelerations.extend(np.abs(acc).tolist())
                if len(acc) >= 2:
                    direction_changes.append(float(np.std(acc)))

            instabilities.append(float(mem.get("last_pose_instability", 0)))

        scene_motion_energy = 0.0
        if speeds:
            scene_motion_energy = min(1.0, (np.mean(speeds) / 50.0) * 0.5)
        if accelerations:
            spike = float(np.max(accelerations))
            scene_motion_energy = min(1.0, scene_motion_energy + spike / 60.0)

        chaos_index = 0.0
        if speeds and len(speeds) > 1:
            chaos_index = min(1.0, float(np.std(speeds)) / 25.0)
        if instabilities:
            chaos_index = min(1.0, chaos_index + float(np.mean(instabilities)) * 3)

        trajectory_instability = 0.0
        if direction_changes:
            trajectory_instability = min(1.0, float(np.mean(direction_changes)) / 20.0)
        if instabilities:
            trajectory_instability = min(
                1.0, max(trajectory_instability, float(np.mean(instabilities)) * 2)
            )

        acceleration_spike = False
        if accelerations and max(accelerations) > 25:
            acceleration_spike = True

        abrupt_direction_change = trajectory_instability > 0.45

        tel = {
            "scene_motion_energy": round(scene_motion_energy, 2),
            "chaos_index": round(chaos_index, 2),
            "acceleration_spike_detected": acceleration_spike,
            "trajectory_instability": round(trajectory_instability, 2),
            "abrupt_directional_change": abrupt_direction_change,
            "active_entity_count": len(active_ids),
            "mean_speed": round(float(np.mean(speeds)) if speeds else 0, 1),
        }

        self._history.append({"timestamp": now, "energy": scene_motion_energy})
        if len(self._history) > 90:
            self._history = self._history[-90:]

        return tel
