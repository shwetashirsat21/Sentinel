"""
Temporal behavioral intelligence orchestration.
Sits between telemetry extraction and conservative semantic reasoning.
"""

from typing import Any, Dict, List, Optional, Tuple

from edge.interactions.interaction_dynamics_engine import InteractionDynamicsEngine
from edge.interactions.interaction_graph_engine import InteractionGraphEngine
from edge.motion.entity_stability_engine import EntityStabilityEngine
from edge.motion.motion_energy_engine import MotionEnergyEngine
from edge.reasoning.behavioral_evidence_engine import build_behavioral_evidence_signals
from edge.reasoning.evidence_accumulator import EvidenceAccumulator, build_track_evidence_signals
from edge.reasoning.multi_entity_reasoner import (
    build_scene_behavioral_context,
    compute_uncertainty_propagation,
)
from edge.reasoning.semantic_reasoner import (
    build_evidence_metadata_for_event,
    build_videodb_evidence_metadata,
)
from edge.telemetry.environmental_context import build_scene_environmental_summary
from edge.telemetry.instability_telemetry import build_instability_telemetry
from edge.temporal.temporal_memory import TemporalMemory
from edge.temporal.temporal_sequence_engine import TemporalSequenceEngine
from sentinel.intelligence.event_engine import EventEngine


class BehavioralPipeline:
    """
    YOLO tracking → telemetry → **this layer** → Gemini.
    """

    def __init__(self, memory_window: float = 30.0):
        self.memory = TemporalMemory(window_seconds=memory_window)
        self.interaction_graph = InteractionGraphEngine()
        self.dynamics_engine = InteractionDynamicsEngine()
        self.stability_engine = EntityStabilityEngine()
        self.motion_energy_engine = MotionEnergyEngine()
        self.sequence_engine = TemporalSequenceEngine(self.memory, window_seconds=15.0)
        self.event_engine = EventEngine(window_seconds=15.0, replay_pre_roll_seconds=5.0)

    def update_frame(
        self,
        person_memory: Dict[int, Dict],
        active_ids: List[int],
        now: float,
    ) -> Dict[str, Any]:
        """Per-frame behavioral update; stores temporal memory."""
        stability_by_track: Dict[int, Dict] = {}
        track_bundles_map: Dict[int, Dict] = {}

        for tid in active_ids:
            mem = person_memory[tid]
            tel = mem.get("telemetry", {})
            pose = tel.get("pose", {})
            motion = tel.get("motion", {})

            stability = self.stability_engine.update(tid, mem, pose, motion, now)
            stability_by_track[tid] = stability
            mem["stability"] = stability

            if stability.get("destabilized") or stability.get("vertical_stability_drop", 0) > 0.4:
                self.memory.record_destabilization(tid, stability, now)

            self.memory.record_track(
                tid,
                {
                    "primary_state": mem.get("primary_state"),
                    "speed": mem.get("speed"),
                    "cx": mem.get("cx"),
                    "cy": mem.get("cy"),
                    "floor_proximity": mem.get("floor_proximity_confidence", 0),
                    "motionless_duration": mem.get("motionless_duration", 0.0),
                    "telemetry": {
                        "pose": pose,
                        "motion": motion,
                        "floor": tel.get("floor", {}),
                    },
                    "stability": stability,
                },
                now,
            )
            track_bundles_map[tid] = {
                "pose": pose,
                "motion": motion,
                "floor": tel.get("floor", {}),
                "interpretation": mem.get("interpretation", {}),
            }

        edges: List[Dict] = []
        tids = list(active_ids)
        for i in range(len(tids)):
            for j in range(i + 1, len(tids)):
                tid1, tid2 = tids[i], tids[j]
                edge = self.interaction_graph.update_pair(
                    tid1, tid2,
                    person_memory[tid1],
                    person_memory[tid2],
                    now,
                )
                if edge:
                    edges.append(edge)
                    self.memory.record_interaction(tid1, tid2, edge, now)

        self.interaction_graph.cleanup(active_ids)
        self.stability_engine.cleanup(active_ids)
        self.memory.cleanup_stale_tracks(active_ids, now)

        motion_energy = self.motion_energy_engine.update_scene(
            person_memory, active_ids, now
        )

        return {
            "interaction_edges": edges,
            "stability_by_track": stability_by_track,
            "motion_energy": motion_energy,
            "track_bundles_map": track_bundles_map,
        }

    def build_event_package(
        self,
        track_bundles: List[Dict[str, Any]],
        person_memory: Dict[int, Dict],
        active_ids: List[int],
        accumulator: EvidenceAccumulator,
        now: float,
        legacy_interactions: Optional[List[Dict]] = None,
    ) -> Tuple[Dict, Dict, Dict, Dict, Dict]:
        """
        Full behavioral evidence package at event trigger.
        Returns: evidence_metadata, floor_evidence, scene_anomaly, videodb_meta, scene_behavioral
        """
        frame_state = self.update_frame(person_memory, active_ids, now)
        edges = frame_state["interaction_edges"]
        stability_by_track = frame_state["stability_by_track"]
        motion_energy = frame_state["motion_energy"]
        track_bundles_map = frame_state["track_bundles_map"]

        dynamics_pairs = []
        for edge in edges:
            ta, tb = edge["participants"][0], edge["participants"][1]
            dyn = self.dynamics_engine.analyze_pair(
                edge,
                person_memory[ta],
                person_memory[tb],
                stability_by_track.get(ta, {}),
                stability_by_track.get(tb, {}),
                now,
            )
            dynamics_pairs.append(dyn)

        dynamics_summary = self.dynamics_engine.scene_dynamics_summary(dynamics_pairs)

        sequence_result = self.sequence_engine.evaluate(
            now, edges, stability_by_track, motion_energy, dynamics_pairs, track_bundles_map
        )

        behavioral_timeline = self.event_engine.analyze(
            memory=self.memory,
            now=now,
            interaction_edges=edges,
            stability_by_track=stability_by_track,
            motion_energy=motion_energy,
            dynamics_pairs=dynamics_pairs,
            track_bundles=track_bundles_map,
        )
        behavioral_timeline_dict = behavioral_timeline.to_dict()
        sequence_result["behavioral_timeline"] = behavioral_timeline_dict
        sequence_result["behavioral_event_count"] = behavioral_timeline_dict.get("event_count", 0)
        sequence_result["behavioral_event_types"] = [
            event.get("event_type")
            for event in behavioral_timeline_dict.get("events", [])
            if event.get("event_type")
        ]

        uncertainty = compute_uncertainty_propagation(track_bundles, sequence_result.get("sequence_uncertainty", 1.0))
        accumulator.set_uncertainty_factor(uncertainty.get("behavioral_certainty", 1.0))

        from edge.telemetry.interaction_telemetry import aggregate_interaction_telemetry
        interaction_tel = aggregate_interaction_telemetry(edges)

        instability_tel = build_instability_telemetry(stability_by_track, edges)
        behavioral_signals = build_behavioral_evidence_signals(
            interaction_tel,
            motion_energy,
            instability_tel,
            sequence_result,
            dynamics_summary,
            tracking_quality=uncertainty.get("tracking_quality", 1.0),
        )
        accumulator.accumulate_scene(behavioral_signals, decay=False)

        track_ids = [b["track_id"] for b in track_bundles]
        for bundle in track_bundles:
            signals = build_track_evidence_signals(
                bundle.get("floor", {}),
                bundle.get("motion", {}),
                bundle.get("interpretation", {}),
            )
            accumulator.accumulate_track(bundle["track_id"], signals, decay=False)

        accumulated = accumulator.scene_aggregate(track_ids)
        env_contexts = [b.get("environmental_context", {}) for b in track_bundles]
        scene_env = build_scene_environmental_summary(env_contexts)

        scene_behavioral = build_scene_behavioral_context(
            edges,
            dynamics_pairs,
            dynamics_summary,
            motion_energy,
            sequence_result,
            stability_by_track,
            uncertainty,
        )
        scene_behavioral["behavioral_timeline"] = behavioral_timeline_dict
        scene_behavioral["replay_markers"] = behavioral_timeline_dict.get("replay_markers", [])

        evidence_metadata = build_evidence_metadata_for_event(
            track_bundles, scene_env, accumulated, edges or legacy_interactions or []
        )
        evidence_metadata["behavioral_context"] = scene_behavioral
        evidence_metadata["temporal_sequences"] = sequence_result
        evidence_metadata["behavioral_timeline"] = behavioral_timeline_dict
        evidence_metadata["replay_markers"] = behavioral_timeline_dict.get("replay_markers", [])

        videodb_meta = build_videodb_evidence_metadata(evidence_metadata)
        videodb_meta.update(build_videodb_behavioral_index(scene_behavioral, sequence_result))

        max_floor_conf = max(
            (b.get("floor", {}).get("floor_proximity_confidence", 0) for b in track_bundles),
            default=0.0,
        )
        max_motionless = max(
            (b.get("motion", {}).get("motionless_duration", 0) for b in track_bundles),
            default=0.0,
        )
        any_drop = any(b.get("motion", {}).get("vertical_drop_detected") for b in track_bundles)
        desk_lean = scene_env.get("desk_lean_likely", False)

        floor_evidence = {
            "floor_proximity_confidence": round(max_floor_conf, 2),
            "floor_contact": max_floor_conf >= 0.55 and not desk_lean,
            "motionless_duration": round(max_motionless, 1),
            "vertical_drop_detected": any_drop,
            "desk_lean_downgrade": desk_lean,
            "counter_nearby": scene_env.get("counter_nearby", False),
            "impact_probability": round(
                max((b.get("floor", {}).get("impact_probability", 0) for b in track_bundles), default=0),
                2,
            ),
        }

        reasons = []
        score = accumulated.get("risk_score", 0.0)
        if accumulated.get("has_interaction_evidence"):
            reasons.append("multi-entity interaction evidence accumulated")
        for chain in sequence_result.get("evidence_chains", []):
            reasons.append(f"sequence: {chain.get('chain_id')} ({chain.get('confidence', 0):.2f})")
        if motion_energy.get("chaos_index", 0) > 0.55:
            reasons.append(f"motion chaos index {motion_energy['chaos_index']:.2f}")
        if dynamics_summary.get("any_upright_near_grounded"):
            reasons.append("upright entity near grounded entity")
        if floor_evidence["floor_contact"]:
            reasons.append("elevated floor proximity (verified plane)")
        if accumulated.get("requires_review"):
            reasons.append("behavioral evidence warrants review")
        for event in behavioral_timeline_dict.get("events", [])[:4]:
            reasons.append(
                f"behavioral event: {event.get('event_type')} ({event.get('confidence', 0):.2f})"
            )

        scene_anomaly = {
            "scene_evidence_score": round(score, 2),
            "scene_anomaly_score": round(score, 2),
            "anomaly_reasons": reasons,
            "hysteresis_state": accumulated.get("hysteresis_state", "low"),
            "requires_review": accumulated.get("requires_review", False),
            "has_interaction_evidence": accumulated.get("has_interaction_evidence", False),
        }

        return evidence_metadata, floor_evidence, scene_anomaly, videodb_meta, scene_behavioral


def build_videodb_behavioral_index(
    scene_behavioral: Dict[str, Any],
    sequence_result: Dict[str, Any],
) -> Dict[str, Any]:
    """VideoDB searchable behavioral fields."""
    motion = scene_behavioral.get("motion_energy", {})
    inter = scene_behavioral.get("interaction_telemetry", {})
    seqs = sequence_result.get("evidence_chains", [])
    timeline = scene_behavioral.get("behavioral_timeline", {})
    timeline_events = timeline.get("events", []) if isinstance(timeline, dict) else []
    event_types = [e.get("event_type") for e in timeline_events if e.get("event_type")]
    return {
        "approach_events": inter.get("rapid_convergence_count", 0) > 0
        or "rapid_convergence" in event_types,
        "max_approach_velocity": inter.get("max_approach_velocity"),
        "destabilization_events": scene_behavioral.get("instability_telemetry", {}).get(
            "destabilized_entity_count", 0
        )
        > 0
        or "destabilization" in event_types,
        "pursuit_telemetry": any(
            e.get("interaction_type") == "pursuit_pattern"
            for e in scene_behavioral.get("interaction_graph", {}).get("edges", [])
        ),
        "suppression_duration_max": scene_behavioral.get("interaction_dynamics", {})
        .get("summary", {})
        .get("max_suppression_duration"),
        "motion_chaos_index": motion.get("chaos_index"),
        "evidence_chain_ids": [c.get("chain_id") for c in seqs],
        "sequence_review": sequence_result.get("requires_sequence_review", False),
        "behavioral_event_types": event_types,
        "replay_markers": timeline.get("replay_markers", []) if isinstance(timeline, dict) else [],
    }
