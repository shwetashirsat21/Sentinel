"""
Persistent short-term scene memory (5–30s rolling windows).
Future-ready for cross-camera entity persistence.
"""

from collections import deque
from typing import Any, Deque, Dict, List, Optional


DEFAULT_WINDOW_SECONDS = 30.0
MAX_SAMPLES_PER_TRACK = 150


class TemporalMemory:
    """Rolling temporal store for tracks, interactions, and scene events."""

    def __init__(self, window_seconds: float = DEFAULT_WINDOW_SECONDS):
        self.window_seconds = window_seconds
        self._track_snapshots: Dict[int, Deque[Dict[str, Any]]] = {}
        self._interaction_snapshots: Dict[frozenset, Deque[Dict[str, Any]]] = {}
        self._scene_events: Deque[Dict[str, Any]] = deque(maxlen=200)
        self._destabilization_log: Deque[Dict[str, Any]] = deque(maxlen=50)

    def record_track(self, track_id: int, snapshot: Dict[str, Any], timestamp: float) -> None:
        if track_id not in self._track_snapshots:
            self._track_snapshots[track_id] = deque(maxlen=MAX_SAMPLES_PER_TRACK)
        entry = {**snapshot, "timestamp": timestamp}
        self._track_snapshots[track_id].append(entry)
        self._prune_track(track_id, timestamp)

    def record_interaction(
        self, track_a: int, track_b: int, metrics: Dict[str, Any], timestamp: float
    ) -> None:
        key = frozenset({track_a, track_b})
        if key not in self._interaction_snapshots:
            self._interaction_snapshots[key] = deque(maxlen=MAX_SAMPLES_PER_TRACK)
        self._interaction_snapshots[key].append({**metrics, "timestamp": timestamp})
        self._prune_interaction(key, timestamp)

    def record_scene_event(self, event_type: str, payload: Dict[str, Any], timestamp: float) -> None:
        self._scene_events.append({
            "type": event_type,
            "payload": payload,
            "timestamp": timestamp,
        })

    def record_destabilization(self, track_id: int, metrics: Dict[str, Any], timestamp: float) -> None:
        self._destabilization_log.append({
            "track_id": track_id,
            "metrics": metrics,
            "timestamp": timestamp,
        })

    def get_track_history(self, track_id: int, since: Optional[float] = None) -> List[Dict]:
        hist = list(self._track_snapshots.get(track_id, []))
        if since is not None:
            hist = [h for h in hist if h.get("timestamp", 0) >= since]
        return hist

    def get_track_histories(self, since: Optional[float] = None) -> Dict[int, List[Dict]]:
        """Return rolling histories for all known tracks."""
        histories: Dict[int, List[Dict]] = {}
        for track_id in self._track_snapshots:
            histories[track_id] = self.get_track_history(track_id, since=since)
        return histories

    def get_interaction_history(
        self, track_a: int, track_b: int, since: Optional[float] = None
    ) -> List[Dict]:
        key = frozenset({track_a, track_b})
        hist = list(self._interaction_snapshots.get(key, []))
        if since is not None:
            hist = [h for h in hist if h.get("timestamp", 0) >= since]
        return hist

    def get_interaction_histories(self, since: Optional[float] = None) -> Dict[tuple, List[Dict]]:
        """Return rolling histories for all interaction pairs."""
        histories: Dict[tuple, List[Dict]] = {}
        for key, snapshots in self._interaction_snapshots.items():
            pair = tuple(sorted(int(v) for v in key))
            hist = list(snapshots)
            if since is not None:
                hist = [h for h in hist if h.get("timestamp", 0) >= since]
            histories[pair] = hist
        return histories

    def get_recent_destabilizations(self, window: float, now: float) -> List[Dict]:
        cutoff = now - window
        return [d for d in self._destabilization_log if d.get("timestamp", 0) >= cutoff]

    def get_scene_events(self, window: float, now: float) -> List[Dict]:
        cutoff = now - window
        return [e for e in self._scene_events if e.get("timestamp", 0) >= cutoff]

    def active_track_ids(self, now: float) -> List[int]:
        cutoff = now - self.window_seconds
        return [
            tid
            for tid, snaps in self._track_snapshots.items()
            if snaps and snaps[-1].get("timestamp", 0) >= cutoff
        ]

    def _prune_track(self, track_id: int, now: float) -> None:
        cutoff = now - self.window_seconds
        dq = self._track_snapshots.get(track_id)
        if not dq:
            return
        while dq and dq[0].get("timestamp", 0) < cutoff:
            dq.popleft()

    def _prune_interaction(self, key: frozenset, now: float) -> None:
        cutoff = now - self.window_seconds
        dq = self._interaction_snapshots.get(key)
        if not dq:
            return
        while dq and dq[0].get("timestamp", 0) < cutoff:
            dq.popleft()

    def cleanup_stale_tracks(self, active_ids: List[int], now: float) -> None:
        for tid in list(self._track_snapshots.keys()):
            if tid not in active_ids:
                self._prune_track(tid, now)
                if not self._track_snapshots.get(tid):
                    del self._track_snapshots[tid]
