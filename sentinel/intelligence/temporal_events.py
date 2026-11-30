"""Reusable temporal behavioral event detectors.

The detectors below operate on rolling trajectory, interaction, posture, and
motion telemetry. They emit neutral event types such as rapid convergence and
destabilization, never labels about intent or culpability.
"""

from __future__ import annotations

from statistics import mean, pstdev
from typing import Any, Dict, Iterable, List, Tuple

from sentinel.intelligence.event_models import BehavioralEvent, EventEvidence


GROUND_STATES = {
    "lying",
    "lying_down",
    "low_height_stationary",
    "crawling",
    "possible_collapse",
    "kneeling",
}


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value or 0.0)))


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def participants_from_key(key: Any) -> List[int]:
    if isinstance(key, (tuple, list, set, frozenset)):
        return sorted(int(v) for v in key if v is not None)
    return []


def sorted_history(history: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(
        [h for h in history if isinstance(h, dict)],
        key=lambda item: safe_float(item.get("timestamp")),
    )


def first_time(history: List[Dict[str, Any]], fallback: float = 0.0) -> float:
    return safe_float(history[0].get("timestamp"), fallback) if history else fallback


def last_time(history: List[Dict[str, Any]], fallback: float = 0.0) -> float:
    return safe_float(history[-1].get("timestamp"), fallback) if history else fallback


def extract_stability(sample: Dict[str, Any]) -> Dict[str, Any]:
    stability = sample.get("stability")
    return stability if isinstance(stability, dict) else {}


class TemporalEventDetectors:
    """Stateless detectors for Sentinel temporal behavioral patterns."""

    def detect_rapid_convergence(
        self,
        interaction_histories: Dict[Tuple[int, int], List[Dict[str, Any]]],
        now: float,
    ) -> List[BehavioralEvent]:
        events: List[BehavioralEvent] = []
        for pair_key, raw_history in interaction_histories.items():
            history = sorted_history(raw_history)
            if len(history) < 2:
                continue

            distances = [safe_float(h.get("distance")) for h in history if h.get("distance") is not None]
            approach_values = [safe_float(h.get("approach_velocity")) for h in history]
            intersections = [safe_float(h.get("trajectory_intersection")) for h in history]
            if len(distances) < 2:
                continue

            start_distance = distances[0]
            end_distance = distances[-1]
            distance_delta = start_distance - end_distance
            max_approach = max(approach_values or [0.0])
            max_intersection = max(intersections or [0.0])
            closing_samples = sum(1 for value in approach_values if value >= 8.0)
            min_distance = min(distances)

            convergence_shape = (
                max_approach >= 18.0
                or (max_approach >= 10.0 and distance_delta >= 25.0)
                or (distance_delta >= 45.0 and max_intersection >= 0.35)
            )
            close_enough = min_distance <= 95.0 or max_intersection >= 0.55 or max_approach >= 25.0
            if not (convergence_shape and close_enough and closing_samples >= 1):
                continue

            start = self._first_signal_time(
                history,
                lambda h: safe_float(h.get("approach_velocity")) >= 8.0,
                default=first_time(history, now),
            )
            peak_time = self._peak_time(history, "approach_velocity", default=last_time(history, now))
            confidence = clamp(
                0.24
                + min(max_approach / 55.0, 0.32)
                + min(max(distance_delta, 0.0) / 140.0, 0.24)
                + max_intersection * 0.18
                + min(closing_samples / 6.0, 0.12)
            )
            if confidence < 0.45:
                continue

            events.append(
                BehavioralEvent(
                    event_type="rapid_convergence",
                    start_time=start,
                    end_time=last_time(history, now),
                    confidence=confidence,
                    entities=participants_from_key(pair_key),
                    evidence=[
                        EventEvidence(
                            signal="closing_velocity_spike",
                            description="Distance between entities decreased rapidly.",
                            value=round(max_approach, 2),
                            confidence=clamp(max_approach / 40.0),
                            source="interaction_graph",
                        ),
                        EventEvidence(
                            signal="distance_compression",
                            description="Pairwise distance compressed across the rolling window.",
                            value=round(distance_delta, 2),
                            confidence=clamp(max(distance_delta, 0.0) / 100.0),
                            source="interaction_graph",
                        ),
                        EventEvidence(
                            signal="trajectory_intersection",
                            description="Trajectory geometry indicated possible convergence.",
                            value=round(max_intersection, 2),
                            confidence=clamp(max_intersection),
                            source="trajectory_geometry",
                        ),
                    ],
                    metadata={
                        "peak_time": peak_time,
                        "min_distance": round(min_distance, 2),
                        "sample_count": len(history),
                        "semantic_tags": ["motion escalation", "closest approach"],
                    },
                )
            )
        return events

    def detect_destabilization(
        self,
        track_histories: Dict[int, List[Dict[str, Any]]],
        now: float,
    ) -> List[BehavioralEvent]:
        events: List[BehavioralEvent] = []
        for track_id, raw_history in track_histories.items():
            history = sorted_history(raw_history)
            if len(history) < 2:
                continue

            floor_values = [safe_float(h.get("floor_proximity")) for h in history]
            speed_values = [safe_float(h.get("speed")) for h in history]
            stability_values = [extract_stability(h) for h in history]
            max_drop = max((safe_float(s.get("vertical_stability_drop")) for s in stability_values), default=0.0)
            max_descent = max((safe_float(s.get("descent_velocity")) for s in stability_values), default=0.0)
            max_balance = max((safe_float(s.get("balance_disruption")) for s in stability_values), default=0.0)
            any_destabilized = any(bool(s.get("destabilized")) for s in stability_values)
            max_floor = max(floor_values or [0.0])
            floor_increase = max_floor - (floor_values[0] if floor_values else 0.0)
            state_transition = next(
                (
                    str(s.get("state_transition"))
                    for s in stability_values
                    if s.get("state_transition")
                ),
                "",
            )
            grounded_state = any(str(h.get("primary_state", "")).lower() in GROUND_STATES for h in history)
            low_speed_after_shift = bool(speed_values and mean(speed_values[-3:]) < 6.0)

            signal_count = sum(
                [
                    max_drop >= 0.35,
                    max_descent >= 0.12,
                    max_balance >= 0.22,
                    floor_increase >= 0.18 and max_floor >= 0.45,
                    grounded_state and low_speed_after_shift,
                    any_destabilized and max_floor >= 0.45,
                ]
            )
            if signal_count < 2 and not (max_drop >= 0.45 or max_descent >= 0.18):
                continue

            start = self._first_signal_time(
                history,
                lambda h: (
                    safe_float(extract_stability(h).get("vertical_stability_drop")) >= 0.25
                    or safe_float(extract_stability(h).get("descent_velocity")) >= 0.10
                    or bool(extract_stability(h).get("destabilized"))
                    or safe_float(h.get("floor_proximity")) >= 0.45
                ),
                default=first_time(history, now),
            )
            peak_time = self._peak_time_from_values(
                history,
                [
                    safe_float(extract_stability(h).get("vertical_stability_drop"))
                    + safe_float(extract_stability(h).get("descent_velocity"))
                    + safe_float(h.get("floor_proximity")) * 0.4
                    for h in history
                ],
                default=last_time(history, now),
            )
            confidence = clamp(
                0.18
                + min(max_drop * 0.46, 0.28)
                + min(max_descent * 1.6, 0.22)
                + min(max_balance * 0.34, 0.16)
                + min(max(floor_increase, 0.0) * 0.75, 0.16)
                + (0.10 if grounded_state and low_speed_after_shift else 0.0)
                + (0.08 if any_destabilized and max_floor >= 0.45 else 0.0)
            )
            if confidence < 0.42:
                continue

            evidence = [
                EventEvidence(
                    signal="vertical_stability_loss",
                    description="Vertical stability decreased relative to prior samples.",
                    value=round(max_drop, 2),
                    confidence=clamp(max_drop / 0.65),
                    source="stability_engine",
                ),
                EventEvidence(
                    signal="ground_proximity_increase",
                    description="Ground proximity rose during the same temporal window.",
                    value=round(floor_increase, 2),
                    confidence=clamp(max(floor_increase, 0.0) / 0.35),
                    source="pose_telemetry",
                ),
                EventEvidence(
                    signal="abrupt_vertical_motion",
                    description="Downward motion or posture shift was observed.",
                    value=round(max_descent, 3),
                    confidence=clamp(max_descent / 0.22),
                    source="motion_telemetry",
                ),
            ]
            if state_transition:
                evidence.append(
                    EventEvidence(
                        signal="state_transition",
                        description="Track state transitioned into a less stable posture class.",
                        value=state_transition,
                        confidence=0.65,
                        source="stability_engine",
                    )
                )

            events.append(
                BehavioralEvent(
                    event_type="destabilization",
                    start_time=start,
                    end_time=last_time(history, now),
                    confidence=confidence,
                    entities=[int(track_id)],
                    evidence=evidence,
                    metadata={
                        "peak_time": peak_time,
                        "max_floor_proximity": round(max_floor, 2),
                        "grounded_state_observed": grounded_state,
                        "semantic_tags": ["stability loss", "ground proximity"],
                    },
                )
            )
        return events

    def detect_sustained_interaction(
        self,
        interaction_histories: Dict[Tuple[int, int], List[Dict[str, Any]]],
        now: float,
    ) -> List[BehavioralEvent]:
        events: List[BehavioralEvent] = []
        for pair_key, raw_history in interaction_histories.items():
            history = sorted_history(raw_history)
            if len(history) < 3:
                continue

            distances = [safe_float(h.get("distance")) for h in history if h.get("distance") is not None]
            if len(distances) < 3:
                continue
            duration = max(
                last_time(history, now) - first_time(history, now),
                max((safe_float(h.get("proximity_duration")) for h in history), default=0.0),
            )
            if duration < 3.0:
                continue

            mean_distance = mean(distances)
            min_distance = min(distances)
            distance_std = pstdev(distances) if len(distances) > 1 else 0.0
            stable_radius = distance_std <= 28.0
            close_radius = mean_distance <= 100.0 or min_distance <= 72.0
            if not (stable_radius and close_radius):
                continue

            confidence = clamp(
                0.26
                + min(duration / 12.0, 0.30)
                + (1.0 - clamp(mean_distance / 125.0)) * 0.24
                + (1.0 - clamp(distance_std / 45.0)) * 0.14
            )
            if confidence < 0.44:
                continue

            events.append(
                BehavioralEvent(
                    event_type="sustained_interaction",
                    start_time=first_time(history, now),
                    end_time=last_time(history, now),
                    confidence=confidence,
                    entities=participants_from_key(pair_key),
                    evidence=[
                        EventEvidence(
                            signal="sustained_proximity",
                            description="Entities remained within a close interaction radius.",
                            value=round(duration, 2),
                            confidence=clamp(duration / 8.0),
                            source="interaction_graph",
                        ),
                        EventEvidence(
                            signal="stable_interaction_radius",
                            description="Pairwise distance stayed relatively stable.",
                            value=round(distance_std, 2),
                            confidence=1.0 - clamp(distance_std / 45.0),
                            source="interaction_graph",
                        ),
                        EventEvidence(
                            signal="minimum_distance",
                            description="Entities reached a close pairwise distance.",
                            value=round(min_distance, 2),
                            confidence=1.0 - clamp(min_distance / 120.0),
                            source="interaction_graph",
                        ),
                    ],
                    metadata={
                        "peak_time": self._closest_time(history, default=first_time(history, now)),
                        "mean_distance": round(mean_distance, 2),
                        "distance_std": round(distance_std, 2),
                        "semantic_tags": ["closest interaction", "prolonged interaction"],
                    },
                )
            )
        return events

    def detect_motion_suppression(
        self,
        interaction_histories: Dict[Tuple[int, int], List[Dict[str, Any]]],
        track_histories: Dict[int, List[Dict[str, Any]]],
        dynamics_pairs: List[Dict[str, Any]],
        now: float,
    ) -> List[BehavioralEvent]:
        events: List[BehavioralEvent] = []
        dynamic_by_pair = {
            tuple(sorted([int(d.get("track_a")), int(d.get("track_b"))])): d
            for d in dynamics_pairs
            if d.get("track_a") is not None and d.get("track_b") is not None
        }

        for pair_key, raw_history in interaction_histories.items():
            pair = tuple(participants_from_key(pair_key))
            if len(pair) != 2:
                continue
            history = sorted_history(raw_history)
            if len(history) < 2:
                continue

            duration = max(
                last_time(history, now) - first_time(history, now),
                max((safe_float(h.get("proximity_duration")) for h in history), default=0.0),
            )
            if duration < 2.5:
                continue

            stats_a = self._track_motion_stats(track_histories.get(pair[0], []))
            stats_b = self._track_motion_stats(track_histories.get(pair[1], []))
            suppressed_id, suppressed_stats, other_id, other_stats = self._suppression_candidate(
                pair[0], stats_a, pair[1], stats_b
            )
            if suppressed_id is None:
                continue

            dyn = dynamic_by_pair.get(pair, {})
            nearby_active = (
                other_stats["avg_speed"] >= 7.0
                or dyn.get("upright_near_grounded")
                or safe_float(dyn.get("dominance_asymmetry")) >= 0.55
            )
            grounded_persistence = (
                suppressed_stats["max_floor"] >= 0.50
                or suppressed_stats["grounded_state"]
                or dyn.get("grounded_entity_persistence")
            )
            if not (nearby_active and grounded_persistence):
                continue

            mobility_gap = abs(other_stats["avg_speed"] - suppressed_stats["avg_speed"])
            suppression_duration = max(duration, safe_float(dyn.get("suppression_duration")))
            confidence = clamp(
                0.22
                + min(mobility_gap / 35.0, 0.24)
                + min(suppression_duration / 10.0, 0.22)
                + min(suppressed_stats["max_floor"] * 0.20, 0.16)
                + (0.10 if dyn.get("upright_near_grounded") else 0.0)
                + min(safe_float(dyn.get("dominance_asymmetry")) * 0.18, 0.14)
            )
            if confidence < 0.45:
                continue

            events.append(
                BehavioralEvent(
                    event_type="motion_suppression",
                    start_time=first_time(history, now),
                    end_time=last_time(history, now),
                    confidence=confidence,
                    entities=[suppressed_id, other_id],
                    evidence=[
                        EventEvidence(
                            signal="mobility_asymmetry",
                            description="One entity became substantially less mobile while the pair remained nearby.",
                            value=round(mobility_gap, 2),
                            confidence=clamp(mobility_gap / 30.0),
                            source="motion_telemetry",
                        ),
                        EventEvidence(
                            signal="grounded_persistence",
                            description="Low mobility coincided with elevated ground proximity or grounded posture evidence.",
                            value=round(suppressed_stats["max_floor"], 2),
                            confidence=clamp(suppressed_stats["max_floor"]),
                            source="pose_telemetry",
                        ),
                        EventEvidence(
                            signal="nearby_entity_activity",
                            description="Another nearby entity retained motion or upright proximity during the window.",
                            value=round(other_stats["avg_speed"], 2),
                            confidence=clamp(other_stats["avg_speed"] / 25.0),
                            source="interaction_dynamics",
                        ),
                    ],
                    metadata={
                        "peak_time": last_time(history, now),
                        "suppressed_track_id": suppressed_id,
                        "other_track_id": other_id,
                        "suppression_duration": round(suppression_duration, 2),
                        "semantic_tags": ["mobility asymmetry", "grounded persistence"],
                    },
                )
            )
        return events

    def detect_pursuit_behavior(
        self,
        interaction_histories: Dict[Tuple[int, int], List[Dict[str, Any]]],
        now: float,
    ) -> List[BehavioralEvent]:
        events: List[BehavioralEvent] = []
        for pair_key, raw_history in interaction_histories.items():
            history = sorted_history(raw_history)
            if len(history) < 4:
                continue
            pursuit_samples = [
                h
                for h in history
                if h.get("interaction_type") == "pursuit_pattern"
                or (
                    safe_float(h.get("movement_synchronization")) >= 0.78
                    and safe_float(h.get("directional_pressure")) >= 0.35
                )
            ]
            if len(pursuit_samples) < 3:
                continue
            duration = last_time(pursuit_samples, now) - first_time(pursuit_samples, now)
            if duration < 2.0:
                continue
            max_pressure = max((safe_float(h.get("directional_pressure")) for h in pursuit_samples), default=0.0)
            max_sync = max((safe_float(h.get("movement_synchronization")) for h in pursuit_samples), default=0.0)
            confidence = clamp(0.28 + min(duration / 10.0, 0.25) + max_pressure * 0.25 + max_sync * 0.16)
            if confidence < 0.46:
                continue
            events.append(
                BehavioralEvent(
                    event_type="pursuit_behavior",
                    start_time=first_time(pursuit_samples, now),
                    end_time=last_time(pursuit_samples, now),
                    confidence=confidence,
                    entities=participants_from_key(pair_key),
                    evidence=[
                        EventEvidence(
                            signal="trajectory_persistence",
                            description="Trajectory relation persisted across multiple samples.",
                            value=len(pursuit_samples),
                            confidence=clamp(len(pursuit_samples) / 8.0),
                            source="trajectory_geometry",
                        ),
                        EventEvidence(
                            signal="directional_pressure",
                            description="Directional pressure remained elevated during the pair interaction.",
                            value=round(max_pressure, 2),
                            confidence=clamp(max_pressure),
                            source="interaction_graph",
                        ),
                    ],
                    metadata={
                        "peak_time": last_time(pursuit_samples, now),
                        "movement_synchronization": round(max_sync, 2),
                        "semantic_tags": ["following", "trajectory persistence"],
                    },
                )
            )
        return events

    def detect_motion_chaos_spike(
        self,
        motion_energy: Dict[str, Any],
        now: float,
    ) -> List[BehavioralEvent]:
        chaos = safe_float(motion_energy.get("chaos_index"))
        energy = safe_float(motion_energy.get("scene_motion_energy"))
        trajectory_instability = safe_float(motion_energy.get("trajectory_instability"))
        acceleration_spike = bool(motion_energy.get("acceleration_spike_detected"))
        abrupt_change = bool(motion_energy.get("abrupt_directional_change"))

        if not (chaos >= 0.58 or acceleration_spike or (energy >= 0.62 and trajectory_instability >= 0.42)):
            return []

        confidence = clamp(
            0.22
            + chaos * 0.34
            + energy * 0.20
            + trajectory_instability * 0.16
            + (0.12 if acceleration_spike else 0.0)
            + (0.08 if abrupt_change else 0.0)
        )
        if confidence < 0.45:
            return []

        return [
            BehavioralEvent(
                event_type="motion_chaos_spike",
                start_time=max(0.0, now - 1.5),
                end_time=now,
                confidence=confidence,
                entities=[],
                evidence=[
                    EventEvidence(
                        signal="motion_chaos_index",
                        description="Scene-level motion variance spiked.",
                        value=round(chaos, 2),
                        confidence=clamp(chaos),
                        source="motion_energy",
                    ),
                    EventEvidence(
                        signal="trajectory_instability",
                        description="Directional instability increased across active tracks.",
                        value=round(trajectory_instability, 2),
                        confidence=clamp(trajectory_instability),
                        source="motion_energy",
                    ),
                ],
                metadata={
                    "peak_time": now,
                    "scene_motion_energy": round(energy, 2),
                    "acceleration_spike_detected": acceleration_spike,
                    "semantic_tags": ["motion escalation", "abrupt movement"],
                },
            )
        ]

    def _first_signal_time(self, history: List[Dict[str, Any]], predicate, default: float) -> float:
        for sample in history:
            if predicate(sample):
                return safe_float(sample.get("timestamp"), default)
        return default

    def _peak_time(self, history: List[Dict[str, Any]], field: str, default: float) -> float:
        if not history:
            return default
        sample = max(history, key=lambda h: safe_float(h.get(field)))
        return safe_float(sample.get("timestamp"), default)

    def _peak_time_from_values(
        self,
        history: List[Dict[str, Any]],
        values: List[float],
        default: float,
    ) -> float:
        if not history or not values:
            return default
        idx = max(range(min(len(history), len(values))), key=lambda i: values[i])
        return safe_float(history[idx].get("timestamp"), default)

    def _closest_time(self, history: List[Dict[str, Any]], default: float) -> float:
        if not history:
            return default
        sample = min(history, key=lambda h: safe_float(h.get("distance"), 999999.0))
        return safe_float(sample.get("timestamp"), default)

    def _track_motion_stats(self, raw_history: List[Dict[str, Any]]) -> Dict[str, Any]:
        history = sorted_history(raw_history)
        speeds = [safe_float(h.get("speed")) for h in history]
        floors = [safe_float(h.get("floor_proximity")) for h in history]
        states = [str(h.get("primary_state", "")).lower() for h in history]
        stabilities = [extract_stability(h) for h in history]
        motionless = [
            safe_float(h.get("motionless_duration"))
            for h in history
            if h.get("motionless_duration") is not None
        ]
        return {
            "avg_speed": mean(speeds[-5:]) if speeds else 0.0,
            "min_speed": min(speeds[-5:]) if speeds else 0.0,
            "max_floor": max(floors or [0.0]),
            "max_motionless": max(motionless or [0.0]),
            "grounded_state": any(state in GROUND_STATES for state in states),
            "destabilized": any(bool(s.get("destabilized")) for s in stabilities),
        }

    def _suppression_candidate(
        self,
        track_a: int,
        stats_a: Dict[str, Any],
        track_b: int,
        stats_b: Dict[str, Any],
    ) -> Tuple[Any, Dict[str, Any], Any, Dict[str, Any]]:
        candidates = []
        for tid, stats, other_id, other_stats in [
            (track_a, stats_a, track_b, stats_b),
            (track_b, stats_b, track_a, stats_a),
        ]:
            low_mobile = (
                stats["avg_speed"] <= 5.0
                or stats["max_motionless"] >= 2.0
                or stats["grounded_state"]
                or stats["destabilized"]
            )
            asymmetry = other_stats["avg_speed"] - stats["avg_speed"]
            if low_mobile and asymmetry >= 4.0:
                candidates.append((asymmetry, tid, stats, other_id, other_stats))

        if not candidates:
            return None, {}, None, {}
        candidates.sort(key=lambda item: item[0], reverse=True)
        _, tid, stats, other_id, other_stats = candidates[0]
        return tid, stats, other_id, other_stats

