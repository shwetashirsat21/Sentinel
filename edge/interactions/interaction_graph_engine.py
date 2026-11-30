"""
Persistent interaction graph with temporal edge metrics.
Prioritizes movement relationships over static posture.
"""

from typing import Any, Dict, List, Optional, Tuple

import numpy as np


PROXIMITY_THRESHOLD = 120.0
CLOSE_CONTACT_THRESHOLD = 65.0


class InteractionGraphEngine:
    """Maintains pairwise interaction edges with rolling temporal metrics."""

    def __init__(self):
        self._edges: Dict[frozenset, Dict[str, Any]] = {}
        self._pair_start: Dict[frozenset, float] = {}

    def update_pair(
        self,
        track_a: int,
        track_b: int,
        mem_a: Dict[str, Any],
        mem_b: Dict[str, Any],
        now: float,
    ) -> Optional[Dict[str, Any]]:
        """
        Update or create interaction edge. Returns edge dict if within proximity.
        """
        c1 = np.array([mem_a["cx"], mem_a["cy"]])
        c2 = np.array([mem_b["cx"], mem_b["cy"]])
        dist = float(np.linalg.norm(c1 - c2))
        if dist > PROXIMITY_THRESHOLD:
            return None

        key = frozenset({track_a, track_b})
        if key not in self._pair_start:
            self._pair_start[key] = now

        duration = now - self._pair_start[key]
        prev = self._edges.get(key, {})

        # Relative velocity (approach rate)
        speed_a = float(mem_a.get("speed", 0))
        speed_b = float(mem_b.get("speed", 0))
        rel_vel = abs(speed_a - speed_b)

        # Approach velocity: closing speed along line between entities
        approach_vel = self._compute_approach_velocity(mem_a, mem_b, c1, c2)

        # Trajectory intersection estimate
        traj_intersection = self._trajectory_intersection_score(mem_a, mem_b, c1, c2)

        # Movement synchronization (0 = independent, 1 = locked)
        sync = self._movement_synchronization(mem_a, mem_b)

        # Directional pressure: one entity moving toward the other faster
        pressure = self._directional_pressure(mem_a, mem_b, c1, c2)

        # Instability propagation
        inst_a = float(mem_a.get("last_pose_instability", 0))
        inst_b = float(mem_b.get("last_pose_instability", 0))
        instability_propagation = min(1.0, (inst_a + inst_b) * 2.0)

        min_dist = min(prev.get("min_distance", dist), dist)
        sustained_contact = duration > 2.0 and dist < CLOSE_CONTACT_THRESHOLD

        inter_type = self._classify_interaction_type(
            dist, duration, approach_vel, sync, inst_a, inst_b, mem_a, mem_b
        )

        edge = {
            "track_a": int(min(track_a, track_b)),
            "track_b": int(max(track_a, track_b)),
            "participants": [int(track_a), int(track_b)],
            "distance": round(dist, 1),
            "min_distance": round(min_dist, 1),
            "proximity_duration": round(duration, 1),
            "approach_velocity": round(approach_vel, 2),
            "relative_velocity": round(rel_vel, 2),
            "trajectory_intersection": round(traj_intersection, 2),
            "movement_synchronization": round(sync, 2),
            "directional_pressure": round(pressure, 2),
            "instability_propagation": round(instability_propagation, 2),
            "sustained_contact": sustained_contact,
            "interaction_type": inter_type,
            "distance_profile": self._distance_profile(duration, approach_vel),
        }

        self._edges[key] = edge
        return edge

    def get_active_edges(self, active_track_ids: List[int]) -> List[Dict[str, Any]]:
        active_set = set(active_track_ids)
        result = []
        for key, edge in self._edges.items():
            ids = list(key)
            if ids[0] in active_set and ids[1] in active_set:
                result.append(dict(edge))
        return result

    def cleanup(self, active_track_ids: List[int]) -> None:
        active_set = set(active_track_ids)
        for key in list(self._edges.keys()):
            ids = list(key)
            if ids[0] not in active_set or ids[1] not in active_set:
                del self._edges[key]
                self._pair_start.pop(key, None)

    def _compute_approach_velocity(
        self, mem_a: Dict, mem_b: Dict, c1: np.ndarray, c2: np.ndarray
    ) -> float:
        traj_a = list(mem_a.get("trajectory", []))[-5:]
        traj_b = list(mem_b.get("trajectory", []))[-5:]
        if len(traj_a) < 2 or len(traj_b) < 2:
            return 0.0
        # Distance change rate
        d_prev = np.linalg.norm(
            np.array(traj_a[-2][:2]) - np.array(traj_b[-2][:2])
        )
        d_curr = np.linalg.norm(c1 - c2)
        dt = traj_a[-1][2] - traj_a[-2][2] if len(traj_a[-1]) > 2 else 0.1
        if dt <= 0:
            return 0.0
        closing = (d_prev - d_curr) / dt
        return max(0.0, float(closing))

    def _trajectory_intersection_score(
        self, mem_a: Dict, mem_b: Dict, c1: np.ndarray, c2: np.ndarray
    ) -> float:
        traj_a = list(mem_a.get("trajectory", []))[-8:]
        traj_b = list(mem_b.get("trajectory", []))[-8:]
        if len(traj_a) < 3 or len(traj_b) < 3:
            return 0.0
        v1 = np.array(traj_a[-1][:2]) - np.array(traj_a[0][:2])
        v2 = np.array(traj_b[-1][:2]) - np.array(traj_b[0][:2])
        n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
        if n1 < 1 or n2 < 1:
            return 0.0
        v1n, v2n = v1 / n1, v2 / n2
        convergence = max(0.0, np.dot(v1n, -v2n))
        dist_factor = max(0.0, 1.0 - np.linalg.norm(c1 - c2) / PROXIMITY_THRESHOLD)
        return min(1.0, convergence * 0.6 + dist_factor * 0.4)

    def _movement_synchronization(self, mem_a: Dict, mem_b: Dict) -> float:
        traj_a = list(mem_a.get("trajectory", []))[-5:]
        traj_b = list(mem_b.get("trajectory", []))[-5:]
        if len(traj_a) < 3 or len(traj_b) < 3:
            return 0.0
        v1 = np.array(traj_a[-1][:2]) - np.array(traj_a[-3][:2])
        v2 = np.array(traj_b[-1][:2]) - np.array(traj_b[-3][:2])
        n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
        if n1 == 0 or n2 == 0:
            return 0.0
        return float(max(0.0, np.dot(v1 / n1, v2 / n2)))

    def _directional_pressure(
        self, mem_a: Dict, mem_b: Dict, c1: np.ndarray, c2: np.ndarray
    ) -> float:
        speed_a = float(mem_a.get("speed", 0))
        speed_b = float(mem_b.get("speed", 0))
        if speed_a < 5 and speed_b < 5:
            return 0.0
        f1 = mem_a.get("facing_vector", np.zeros(2))
        f2 = mem_b.get("facing_vector", np.zeros(2))
        v12 = (c2 - c1) / (np.linalg.norm(c2 - c1) + 1e-9)
        pressure = 0.0
        if np.linalg.norm(f1) > 0 and np.dot(f1, v12) > 0.3:
            pressure += min(1.0, speed_a / 40.0) * 0.5
        if np.linalg.norm(f2) > 0 and np.dot(f2, -v12) > 0.3:
            pressure += min(1.0, speed_b / 40.0) * 0.5
        return min(1.0, pressure)

    def _classify_interaction_type(
        self,
        dist: float,
        duration: float,
        approach_vel: float,
        sync: float,
        inst_a: float,
        inst_b: float,
        mem_a: Dict,
        mem_b: Dict,
    ) -> str:
        if dist < CLOSE_CONTACT_THRESHOLD and (inst_a > 0.06 or inst_b > 0.06):
            return "close_contact_elevated_instability"
        if approach_vel > 25 and duration < 4.0:
            return "rapid_convergence"
        if duration > 3 and approach_vel > 8:
            return "sustained_approach"
        if sync > 0.75 and mem_a.get("speed", 0) > 10 and mem_b.get("speed", 0) > 10:
            return "coordinated_movement"
        if sync > 0.8:
            traj_a = list(mem_a.get("trajectory", []))[-5:]
            traj_b = list(mem_b.get("trajectory", []))[-5:]
            if len(traj_a) >= 3 and len(traj_b) >= 3:
                v1 = np.array(traj_a[-1][:2]) - np.array(traj_a[-3][:2])
                c1 = np.array([mem_a["cx"], mem_a["cy"]])
                c2 = np.array([mem_b["cx"], mem_b["cy"]])
                pos = c2 - c1
                if np.linalg.norm(v1) > 0 and np.dot(v1 / np.linalg.norm(v1), pos / (np.linalg.norm(pos) + 1e-9)) > 0.5:
                    return "pursuit_pattern"
        if dist < 85 and mem_a.get("speed", 0) < 15 and mem_b.get("speed", 0) < 15:
            return "stationary_proximity"
        if dist >= 85:
            return "passing"
        return "close_contact"

    def _distance_profile(self, duration: float, approach_vel: float) -> str:
        if duration < 3.0 and approach_vel > 15:
            return "rapid_convergence"
        if duration > 8.0:
            return "prolonged_proximity"
        if approach_vel > 10:
            return "active_approach"
        return "stable_proximity"
