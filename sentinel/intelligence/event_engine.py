"""Temporal behavioral event engine for Sentinel.

This layer turns rolling telemetry into investigation-ready events, evidence
chains, replay markers, and semantic query hooks. It consumes existing
TemporalMemory, interaction, stability, and motion-energy outputs.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sentinel.intelligence.event_models import (
    BehavioralEvent,
    BehavioralTimeline,
    EventEvidence,
)
from sentinel.intelligence.temporal_events import TemporalEventDetectors, safe_float


class EventEngine:
    """Build a standardized behavioral timeline from rolling telemetry."""

    def __init__(
        self,
        window_seconds: float = 12.0,
        replay_pre_roll_seconds: float = 5.0,
    ):
        self.window_seconds = float(window_seconds)
        self.replay_pre_roll_seconds = float(replay_pre_roll_seconds)
        self.detectors = TemporalEventDetectors()

    def analyze(
        self,
        memory: Any,
        now: float,
        interaction_edges: Optional[List[Dict[str, Any]]] = None,
        stability_by_track: Optional[Dict[int, Dict[str, Any]]] = None,
        motion_energy: Optional[Dict[str, Any]] = None,
        dynamics_pairs: Optional[List[Dict[str, Any]]] = None,
        track_bundles: Optional[Dict[int, Dict[str, Any]]] = None,
        reference_time: Optional[float] = None,
    ) -> BehavioralTimeline:
        interaction_edges = interaction_edges or []
        stability_by_track = stability_by_track or {}
        motion_energy = motion_energy or {}
        dynamics_pairs = dynamics_pairs or []
        track_bundles = track_bundles or {}

        track_histories = self._collect_track_histories(
            memory=memory,
            now=now,
            active_track_ids=set(stability_by_track) | set(track_bundles),
        )
        interaction_histories = self._collect_interaction_histories(memory=memory, now=now)
        self._append_current_edges(interaction_histories, interaction_edges, now)
        self._append_current_stability(track_histories, stability_by_track, track_bundles, now)

        events: List[BehavioralEvent] = []
        events.extend(self.detectors.detect_rapid_convergence(interaction_histories, now))
        events.extend(self.detectors.detect_destabilization(track_histories, now))
        events.extend(self.detectors.detect_sustained_interaction(interaction_histories, now))
        events.extend(
            self.detectors.detect_motion_suppression(
                interaction_histories, track_histories, dynamics_pairs, now
            )
        )
        events.extend(self.detectors.detect_pursuit_behavior(interaction_histories, now))
        events.extend(self.detectors.detect_motion_chaos_spike(motion_energy, now))

        merged = self.merge_overlapping_events(events)
        ref = reference_time if reference_time is not None else now - self.replay_pre_roll_seconds
        return BehavioralTimeline(
            events=merged,
            generated_at=now,
            reference_time=ref,
            metadata={
                "window_seconds": self.window_seconds,
                "detector_count": 6,
                "source": "sentinel_temporal_event_engine",
                "policy": "evidence_driven_no_intent_inference",
            },
        )

    def merge_overlapping_events(self, events: List[BehavioralEvent]) -> List[BehavioralEvent]:
        """Merge duplicate detections of the same type/entities in the same window."""
        if not events:
            return []
        ordered = sorted(events, key=lambda e: (e.event_type, e.entities, e.start_time))
        merged: List[BehavioralEvent] = []

        for event in ordered:
            if not merged:
                merged.append(event)
                continue
            prev = merged[-1]
            if self._can_merge(prev, event):
                merged[-1] = self._merge_pair(prev, event)
            else:
                merged.append(event)

        return sorted(merged, key=lambda e: (e.start_time, e.event_type, e.entities))

    def _collect_track_histories(
        self,
        memory: Any,
        now: float,
        active_track_ids: Iterable[int],
    ) -> Dict[int, List[Dict[str, Any]]]:
        since = now - self.window_seconds
        histories: Dict[int, List[Dict[str, Any]]] = {}

        if hasattr(memory, "get_track_histories"):
            raw = memory.get_track_histories(since=since)
            if isinstance(raw, dict):
                for tid, hist in raw.items():
                    histories[int(tid)] = list(hist)
        else:
            for tid in active_track_ids:
                if hasattr(memory, "get_track_history"):
                    histories[int(tid)] = list(memory.get_track_history(int(tid), since=since))

        for tid in active_track_ids:
            tid = int(tid)
            if tid not in histories and hasattr(memory, "get_track_history"):
                histories[tid] = list(memory.get_track_history(tid, since=since))

        return histories

    def _collect_interaction_histories(
        self,
        memory: Any,
        now: float,
    ) -> Dict[Tuple[int, int], List[Dict[str, Any]]]:
        since = now - self.window_seconds
        histories: Dict[Tuple[int, int], List[Dict[str, Any]]] = {}
        if hasattr(memory, "get_interaction_histories"):
            raw = memory.get_interaction_histories(since=since)
            if isinstance(raw, dict):
                for key, hist in raw.items():
                    pair = self._pair_tuple(key)
                    if len(pair) == 2:
                        histories[pair] = list(hist)
        elif hasattr(memory, "_interaction_snapshots"):
            for key, hist in getattr(memory, "_interaction_snapshots").items():
                pair = self._pair_tuple(key)
                if len(pair) != 2:
                    continue
                histories[pair] = [
                    h for h in list(hist) if safe_float(h.get("timestamp")) >= since
                ]
        return histories

    def _append_current_edges(
        self,
        histories: Dict[Tuple[int, int], List[Dict[str, Any]]],
        interaction_edges: List[Dict[str, Any]],
        now: float,
    ) -> None:
        for edge in interaction_edges:
            pair = self._pair_tuple(edge.get("participants") or [edge.get("track_a"), edge.get("track_b")])
            if len(pair) != 2:
                continue
            stamped = dict(edge)
            stamped.setdefault("timestamp", now)
            bucket = histories.setdefault(pair, [])
            if not bucket or safe_float(bucket[-1].get("timestamp")) != safe_float(stamped.get("timestamp")):
                bucket.append(stamped)

    def _append_current_stability(
        self,
        histories: Dict[int, List[Dict[str, Any]]],
        stability_by_track: Dict[int, Dict[str, Any]],
        track_bundles: Dict[int, Dict[str, Any]],
        now: float,
    ) -> None:
        for tid, stability in stability_by_track.items():
            tid = int(tid)
            bundle = track_bundles.get(tid, {})
            floor = bundle.get("floor", {}) if isinstance(bundle, dict) else {}
            motion = bundle.get("motion", {}) if isinstance(bundle, dict) else {}
            sample = {
                "timestamp": now,
                "primary_state": bundle.get("interpretation", {}).get("primary_state")
                if isinstance(bundle, dict)
                else None,
                "speed": motion.get("motion_speed", 0.0),
                "floor_proximity": floor.get("floor_proximity_confidence", 0.0),
                "motionless_duration": motion.get("motionless_duration", 0.0),
                "stability": stability,
            }
            bucket = histories.setdefault(tid, [])
            if not bucket or safe_float(bucket[-1].get("timestamp")) != safe_float(now):
                bucket.append(sample)

    def _can_merge(self, left: BehavioralEvent, right: BehavioralEvent) -> bool:
        return (
            left.event_type == right.event_type
            and left.entities == right.entities
            and right.start_time <= left.end_time + 0.85
        )

    def _merge_pair(self, left: BehavioralEvent, right: BehavioralEvent) -> BehavioralEvent:
        evidence = self._merge_evidence(left.evidence + right.evidence)
        stronger = left if left.confidence >= right.confidence else right
        metadata = {**left.metadata, **right.metadata}
        metadata["merged_event_ids"] = [
            *(left.metadata.get("merged_event_ids", []) or []),
            left.event_id,
            right.event_id,
        ]
        return BehavioralEvent(
            event_type=left.event_type,
            start_time=min(left.start_time, right.start_time),
            end_time=max(left.end_time, right.end_time),
            confidence=max(left.confidence, right.confidence),
            evidence=evidence,
            entities=left.entities,
            metadata={
                **metadata,
                "peak_time": stronger.peak_time,
            },
            event_id=stronger.event_id,
        )

    def _merge_evidence(self, evidence: List[EventEvidence]) -> List[EventEvidence]:
        by_key: Dict[Tuple[str, str], EventEvidence] = {}
        for item in evidence:
            key = (item.signal, item.source)
            existing = by_key.get(key)
            if existing is None or item.confidence > existing.confidence:
                by_key[key] = item
        return list(by_key.values())

    def _pair_tuple(self, value: Any) -> Tuple[int, ...]:
        if isinstance(value, dict):
            value = value.values()
        if isinstance(value, (set, frozenset, list, tuple)):
            values = [v for v in value if v is not None]
            if len(values) < 2:
                return tuple()
            return tuple(sorted(int(v) for v in values[:2]))
        return tuple()


def timeline_from_payload(payload: Any) -> BehavioralTimeline:
    """Normalize a stored timeline JSON/dict into a BehavioralTimeline."""
    if payload is None:
        return BehavioralTimeline()
    if isinstance(payload, str):
        if not payload.strip():
            return BehavioralTimeline()
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return BehavioralTimeline()
    if isinstance(payload, dict) and "behavioral_timeline" in payload:
        return timeline_from_payload(payload.get("behavioral_timeline"))
    if isinstance(payload, dict):
        if not payload.get("events") and payload.get("replay_markers"):
            reference_time = safe_float(payload.get("reference_time"))
            events = []
            for marker in payload.get("replay_markers", []):
                if not isinstance(marker, dict) or not marker.get("event_type"):
                    continue
                start_offset = safe_float(marker.get("start", marker.get("time", 0.0)))
                end_offset = safe_float(marker.get("end", start_offset))
                events.append(
                    BehavioralEvent(
                        event_type=str(marker.get("event_type")),
                        start_time=reference_time + start_offset,
                        end_time=reference_time + max(end_offset, start_offset),
                        confidence=safe_float(marker.get("confidence"), 0.0),
                        entities=[int(e) for e in marker.get("entities", []) if e is not None],
                        evidence=[
                            EventEvidence(
                                signal=str(signal),
                                description="Replay marker evidence signal.",
                                confidence=0.5,
                                source="replay_marker",
                            )
                            for signal in marker.get("evidence_signals", [])
                        ],
                        event_id=marker.get("marker_id"),
                    )
                )
            payload = {**payload, "events": [event.to_dict(reference_time) for event in events]}
        return BehavioralTimeline.from_dict(payload)
    return BehavioralTimeline()


def lookup_replay_markers(
    timeline_payload: Any,
    query: str,
    limit: int = 5,
) -> Dict[str, Any]:
    """Semantic replay lookup for queries such as 'show destabilization moment'."""
    timeline = timeline_from_payload(timeline_payload)
    matches = timeline.find_events(query, limit=limit)
    return {
        "query": query,
        "match_count": len(matches),
        "matches": [
            {
                "event": event.to_dict(timeline.reference_time),
                "replay_marker": event.to_replay_marker(timeline.reference_time),
            }
            for event in matches
        ],
        "available_event_types": sorted({event.event_type for event in timeline.events}),
    }
