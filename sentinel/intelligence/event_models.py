"""Standardized behavioral event models.

These models deliberately describe observable temporal evidence, not intent.
They are lightweight dataclasses so the event engine can run inside the
existing real-time pipeline without adding a web framework dependency.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha1
import json
from typing import Any, Dict, Iterable, List, Optional


EVENT_LABELS = {
    "rapid_convergence": "Rapid convergence detected",
    "destabilization": "Destabilization event observed",
    "sustained_interaction": "Sustained close-range interaction",
    "motion_suppression": "Motion suppression observed",
    "pursuit_behavior": "Pursuit-like trajectory pattern",
    "motion_chaos_spike": "Motion chaos spike observed",
}

EVENT_QUERY_ALIASES = {
    "rapid_convergence": {
        "approach",
        "closing",
        "convergence",
        "rapid approach",
        "motion escalation",
        "escalation",
    },
    "destabilization": {
        "destabilization",
        "destabilized",
        "fall",
        "fell",
        "stability",
        "ground proximity",
        "vertical drop",
    },
    "sustained_interaction": {
        "sustained",
        "prolonged",
        "close interaction",
        "closest interaction",
        "proximity",
    },
    "motion_suppression": {
        "suppression",
        "motion suppression",
        "less mobile",
        "mobility asymmetry",
        "grounded",
    },
    "pursuit_behavior": {
        "pursuit",
        "following",
        "tailing",
        "chasing",
    },
    "motion_chaos_spike": {
        "chaos",
        "motion spike",
        "abrupt movement",
        "rapid motion",
    },
}


def format_mmss(seconds: float) -> str:
    """Format seconds as a compact replay timestamp."""
    seconds = max(0.0, float(seconds or 0.0))
    minutes = int(seconds // 60)
    secs = int(round(seconds - minutes * 60))
    if secs >= 60:
        minutes += 1
        secs -= 60
    return f"{minutes:02d}:{secs:02d}"


def _round_float(value: Any, digits: int = 3) -> Any:
    if isinstance(value, float):
        return round(value, digits)
    return value


@dataclass
class EventEvidence:
    """Measurable signal supporting a behavioral event."""

    signal: str
    description: str
    value: Any = None
    confidence: float = 0.0
    weight: float = 1.0
    source: str = "telemetry"
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "signal": self.signal,
            "description": self.description,
            "value": _round_float(self.value),
            "confidence": round(float(self.confidence), 3),
            "weight": round(float(self.weight), 3),
            "source": self.source,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "EventEvidence":
        return cls(
            signal=str(payload.get("signal", "")),
            description=str(payload.get("description", "")),
            value=payload.get("value"),
            confidence=float(payload.get("confidence", 0.0) or 0.0),
            weight=float(payload.get("weight", 1.0) or 1.0),
            source=str(payload.get("source", "telemetry")),
            metadata=dict(payload.get("metadata") or {}),
        )


@dataclass
class BehavioralEvent:
    """A reusable temporal interaction pattern detected from telemetry."""

    event_type: str
    start_time: float
    end_time: float
    confidence: float
    evidence: List[EventEvidence] = field(default_factory=list)
    entities: List[int] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    event_id: Optional[str] = None

    def __post_init__(self) -> None:
        self.entities = sorted({int(e) for e in self.entities if e is not None})
        self.start_time = float(self.start_time or 0.0)
        self.end_time = max(float(self.end_time or self.start_time), self.start_time)
        self.confidence = max(0.0, min(1.0, float(self.confidence or 0.0)))
        if self.event_id is None:
            raw = f"{self.event_type}:{self.start_time:.2f}:{self.end_time:.2f}:{self.entities}"
            self.event_id = sha1(raw.encode("utf-8")).hexdigest()[:12]

    @property
    def label(self) -> str:
        return EVENT_LABELS.get(self.event_type, self.event_type.replace("_", " ").title())

    @property
    def duration(self) -> float:
        return max(0.0, self.end_time - self.start_time)

    @property
    def peak_time(self) -> float:
        peak = self.metadata.get("peak_time")
        if peak is not None:
            return float(peak)
        return self.start_time + self.duration / 2.0

    def semantic_terms(self) -> List[str]:
        terms = {
            self.event_type,
            self.label.lower(),
            *EVENT_QUERY_ALIASES.get(self.event_type, set()),
        }
        terms.update(e.signal.replace("_", " ") for e in self.evidence)
        for tag in self.metadata.get("semantic_tags", []) or []:
            terms.add(str(tag).lower())
        return sorted(t for t in terms if t)

    def to_dict(self, reference_time: Optional[float] = None) -> Dict[str, Any]:
        rel_start = self.start_time - reference_time if reference_time is not None else None
        rel_end = self.end_time - reference_time if reference_time is not None else None
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "label": self.label,
            "start_time": round(self.start_time, 3),
            "end_time": round(self.end_time, 3),
            "relative_start": round(max(0.0, rel_start), 3) if rel_start is not None else None,
            "relative_end": round(max(0.0, rel_end), 3) if rel_end is not None else None,
            "duration": round(self.duration, 3),
            "confidence": round(self.confidence, 3),
            "entities": self.entities,
            "evidence": [e.to_dict() for e in self.evidence],
            "metadata": self.metadata,
            "semantic_terms": self.semantic_terms(),
        }

    def to_replay_marker(self, reference_time: float) -> Dict[str, Any]:
        marker_time = max(0.0, self.peak_time - reference_time)
        start_offset = max(0.0, self.start_time - reference_time)
        end_offset = max(start_offset, self.end_time - reference_time)
        return {
            "marker_id": self.event_id,
            "event_type": self.event_type,
            "label": self.label,
            "time": round(marker_time, 3),
            "timestamp": format_mmss(marker_time),
            "start": round(start_offset, 3),
            "end": round(end_offset, 3),
            "confidence": round(self.confidence, 3),
            "entities": self.entities,
            "evidence_signals": [e.signal for e in self.evidence],
            "query_terms": self.semantic_terms(),
        }

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "BehavioralEvent":
        return cls(
            event_type=str(payload.get("event_type", "")),
            start_time=float(payload.get("start_time", 0.0) or 0.0),
            end_time=float(payload.get("end_time", payload.get("start_time", 0.0)) or 0.0),
            confidence=float(payload.get("confidence", 0.0) or 0.0),
            evidence=[
                EventEvidence.from_dict(e)
                for e in payload.get("evidence", [])
                if isinstance(e, dict)
            ],
            entities=[int(e) for e in payload.get("entities", []) if e is not None],
            metadata=dict(payload.get("metadata") or {}),
            event_id=payload.get("event_id"),
        )


@dataclass
class BehavioralTimeline:
    """Serializable event timeline with replay and semantic lookup support."""

    events: List[BehavioralEvent] = field(default_factory=list)
    generated_at: float = 0.0
    reference_time: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def sorted_events(self) -> List[BehavioralEvent]:
        return sorted(self.events, key=lambda e: (e.start_time, e.event_type, e.entities))

    def add_event(self, event: BehavioralEvent) -> None:
        self.events.append(event)

    def timeline_lines(self) -> List[str]:
        lines = []
        for event in self.sorted_events():
            offset = max(0.0, event.start_time - self.reference_time)
            lines.append(f"{format_mmss(offset)} - {event.label}")
        return lines

    def evidence_chains(self) -> List[Dict[str, Any]]:
        chains = []
        for event in self.sorted_events():
            chains.append({
                "chain_id": event.event_id,
                "event_type": event.event_type,
                "participants": event.entities,
                "confidence": round(event.confidence, 3),
                "evidence_steps": [e.signal for e in event.evidence],
                "start_time": round(max(0.0, event.start_time - self.reference_time), 3),
                "end_time": round(max(0.0, event.end_time - self.reference_time), 3),
            })
        return chains

    def replay_markers(self) -> List[Dict[str, Any]]:
        return [event.to_replay_marker(self.reference_time) for event in self.sorted_events()]

    def semantic_index(self) -> Dict[str, List[str]]:
        index: Dict[str, List[str]] = {}
        for event in self.sorted_events():
            for term in event.semantic_terms():
                index.setdefault(term, []).append(event.event_id or "")
        return {k: [v for v in values if v] for k, values in sorted(index.items())}

    def find_events(self, query: str, limit: int = 5) -> List[BehavioralEvent]:
        q = (query or "").lower().strip()
        if not q:
            return []

        scored = []
        for event in self.sorted_events():
            terms = event.semantic_terms()
            score = 0.0
            if event.event_type.replace("_", " ") in q:
                score += 3.0
            for term in terms:
                if term and term in q:
                    score += 2.0
                elif term and any(part in q for part in term.split()):
                    score += 0.5
            for evidence in event.evidence:
                signal_text = evidence.signal.replace("_", " ")
                if signal_text in q:
                    score += 1.5
            if "closest" in q and event.event_type == "sustained_interaction":
                score += 1.0
            if "escalation" in q and event.event_type in {"rapid_convergence", "motion_chaos_spike"}:
                score += 1.0
            if score > 0:
                scored.append((score + event.confidence, event))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [event for _, event in scored[:limit]]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": "1.0",
            "generated_at": round(float(self.generated_at or 0.0), 3),
            "reference_time": round(float(self.reference_time or 0.0), 3),
            "event_count": len(self.events),
            "events": [e.to_dict(self.reference_time) for e in self.sorted_events()],
            "timeline": self.timeline_lines(),
            "evidence_chains": self.evidence_chains(),
            "replay_markers": self.replay_markers(),
            "semantic_index": self.semantic_index(),
            "metadata": self.metadata,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "BehavioralTimeline":
        events_payload: Iterable[Dict[str, Any]] = payload.get("events", []) or []
        return cls(
            events=[
                BehavioralEvent.from_dict(e)
                for e in events_payload
                if isinstance(e, dict)
            ],
            generated_at=float(payload.get("generated_at", 0.0) or 0.0),
            reference_time=float(payload.get("reference_time", 0.0) or 0.0),
            metadata=dict(payload.get("metadata") or {}),
        )

