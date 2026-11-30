import os
import json
import logging
from pathlib import Path
from dotenv import load_dotenv
import google.generativeai as genai

from edge.prompts.conservative_scene_prompt import (
    SYSTEM_INSTRUCTION,
    build_analysis_prompt,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("GeminiAnalyzer")

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)

api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    logger.error("GEMINI_API_KEY is not set in the environment or .env file.")
else:
    genai.configure(api_key=api_key)

# Map conservative review_priority to legacy risk_level for DB/dashboard compat
REVIEW_TO_RISK = {
    "none": "LOW",
    "watch": "LOW",
    "review": "MEDIUM",
    "urgent": "HIGH",
}


def _normalize_gemini_result(result: dict) -> dict:
    """Ensure backward-compatible fields and conservative defaults."""
    review = (result.get("review_priority") or "watch").lower()
    if review not in REVIEW_TO_RISK:
        review = "watch"

    risk_level = REVIEW_TO_RISK[review]
    event_type = result.get("event_type", "inconclusive_observation")
    if event_type == "abnormal_behavior":
        event_type = "review_required"

    evidence_profile = result.get("evidence_profile", [])
    activity_profile = evidence_profile if evidence_profile else []

    return {
        "summary": result.get("summary", "Observation recorded."),
        "risk_level": risk_level,
        "review_priority": review,
        "confidence": float(result.get("confidence", 0.5)),
        "event_type": event_type,
        "reasoning": result.get("reasoning", []),
        "timeline": result.get("timeline", []),
        "scene_summary": result.get("scene_summary", ""),
        "activity_profile": activity_profile,
        "behavior_assessment": result.get(
            "observable_assessment",
            result.get("behavior_assessment", ""),
        ),
        "observable_assessment": result.get(
            "observable_assessment",
            result.get("interaction_narrative", ""),
        ),
        "uncertainty_notes": result.get("uncertainty_notes", ""),
        "evidence_profile": evidence_profile,
        "interaction_narrative": result.get("interaction_narrative", ""),
    }


def analyze_event(yolo_metadata: dict, videodb_semantic: dict) -> dict:
    """Legacy two-input analyzer — uses conservative rules."""
    system_instruction = SYSTEM_INSTRUCTION
    try:
        model = genai.GenerativeModel(
            model_name="gemini-2.5-flash",
            system_instruction=system_instruction,
        )
        prompt = (
            f"Analyze this surveillance evidence (telemetry-first, no threat assumptions):\n\n"
            f"Evidence metadata:\n{json.dumps(yolo_metadata, indent=2)}\n\n"
            f"Semantic timeline:\n{json.dumps(videodb_semantic, indent=2)}\n\n"
            f"Return JSON with: summary, review_priority, confidence, event_type, reasoning."
        )
        response = model.generate_content(
            prompt,
            generation_config={"response_mime_type": "application/json", "temperature": 0.1},
        )
        return _normalize_gemini_result(json.loads(response.text.strip()))
    except Exception as e:
        logger.error(f"Error during Gemini analysis: {e}")
        return {
            "summary": "Observation recorded with limited analysis.",
            "risk_level": "LOW",
            "review_priority": "watch",
            "confidence": 0.5,
            "event_type": "inconclusive_observation",
            "reasoning": [f"Analysis fallback: {str(e)}"],
            "timeline": [],
            "scene_summary": "",
            "activity_profile": [],
            "behavior_assessment": "Insufficient evidence for assessment.",
            "observable_assessment": "Insufficient evidence for assessment.",
            "uncertainty_notes": "Analysis unavailable.",
            "evidence_profile": [],
        }


def analyze_surveillance_event(
    evidence_metadata: dict,
    floor_evidence: dict,
    interaction_graph: dict,
    scene_anomaly: dict,
    track_memory: list,
    yolo_metadata: dict = None,
) -> dict:
    """
    Unified Gemini pass — receives telemetry and probabilistic evidence, not threat labels.
    """
    if yolo_metadata is None:
        yolo_metadata = evidence_metadata

    try:
        model = genai.GenerativeModel(
            model_name="gemini-2.5-flash",
            system_instruction=SYSTEM_INSTRUCTION,
        )
        prompt = build_analysis_prompt(
            evidence_metadata=evidence_metadata,
            floor_evidence=floor_evidence,
            interaction_graph=interaction_graph,
            scene_anomaly=scene_anomaly,
            track_memory=track_memory,
            behavioral_context=evidence_metadata.get("behavioral_context"),
        )
        response = model.generate_content(
            prompt,
            generation_config={"response_mime_type": "application/json", "temperature": 0.1},
        )
        result = _normalize_gemini_result(json.loads(response.text.strip()))
        logger.info(
            f"Conservative Gemini reasoning complete. review_priority={result.get('review_priority')}"
        )
        return result
    except Exception as e:
        logger.error(f"Error during Gemini surveillance analysis: {e}")
        people = evidence_metadata.get("people_count", 1)
        zone = "monitored area"
        if evidence_metadata.get("per_track_evidence"):
            zone = evidence_metadata["per_track_evidence"][0].get("zone", zone)
        behavioral_timeline = evidence_metadata.get("behavioral_timeline", {})
        timeline_lines = behavioral_timeline.get("timeline", []) if isinstance(behavioral_timeline, dict) else []
        event_types = [
            event.get("event_type")
            for event in behavioral_timeline.get("events", [])
            if isinstance(event, dict) and event.get("event_type")
        ] if isinstance(behavioral_timeline, dict) else []
        return {
            "summary": f"{people} individual(s) observed in {zone}.",
            "risk_level": "LOW",
            "review_priority": "watch",
            "confidence": 0.5,
            "event_type": "inconclusive_observation",
            "reasoning": [
                f"Fallback due to analysis error: {str(e)}",
                "Telemetry recorded; manual review recommended if needed.",
            ],
            "timeline": timeline_lines or [f"00:00 - {people} target(s) in {zone}."],
            "scene_summary": f"Activity in {zone}.",
            "activity_profile": event_types or evidence_metadata.get("evidence_indicators", []),
            "behavior_assessment": "Conservative fallback — insufficient semantic analysis.",
            "observable_assessment": "Conservative fallback — insufficient semantic analysis.",
            "uncertainty_notes": "Automated reasoning unavailable.",
            "evidence_profile": event_types or evidence_metadata.get("evidence_indicators", []),
        }
