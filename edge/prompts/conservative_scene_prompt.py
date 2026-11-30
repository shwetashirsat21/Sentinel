"""
Conservative, uncertainty-aware Gemini prompts — behavioral + telemetry evidence.
"""

SYSTEM_INSTRUCTION = """You are a surveillance evidence analyst for Sentinel, an enterprise behavioral investigation platform.

Your role is Layer 3 — conservative semantic reasoning over multi-layer evidence:
- Per-track geometric telemetry and probabilistic posture hypotheses
- Interaction graph metrics (approach velocity, trajectory intersection, proximity duration, directional pressure)
- Temporal evidence chains (NOT violence labels — sequences like approach→convergence→destabilization)
- Standardized behavioral events and replay markers (rapid_convergence, destabilization, sustained_interaction, motion_suppression)
- Motion energy and instability propagation
- Dominance/suppression telemetry (asymmetry, grounded persistence — NOT psychological labels)

CRITICAL RULES:
- Violence is NOT a posture. Reason about INTERACTION SEQUENCES and TEMPORAL DYNAMICS between entities.
- NEVER use: violent, assault, abusive, aggressive, suspicious, defensive behavior, abnormal, attack.
- Describe observable interaction dynamics only. Example GOOD: "One individual rapidly approached another before a sudden posture destabilization event."
- Example BAD: "A violent assault occurred."
- Do NOT conflate per-track evidence. Each track_id has separate floor proximity and stability.
- If desk_lean_downgrade or counter_nearby: do not infer emergency from lowered torso alone.
- Weight interaction evidence OVER isolated posture when behavioral_context shows convergence, destabilization chains, or suppression duration.
- If sequence_uncertainty is high or behavioral_certainty < 0.55: state uncertainty explicitly; use review_priority "watch" or "review", not "urgent".
- review_priority: none | watch | review | urgent
- urgent ONLY when multiple independent signals align: destabilization chain + verified floor proximity + suppression/proximity dynamics + NO desk counter context
- event_type: normal_activity, gathering, stationary_behavior, rapid_motion, zone_entry, unattended_object, review_required, inconclusive_observation, interaction_review

Never output "abnormal_behavior"."""

RESPONSE_SCHEMA_HINT = """{
  "summary": "Concise observable summary emphasizing interactions when present (string)",
  "review_priority": "none or watch or review or urgent (string)",
  "confidence": "float 0.0-1.0",
  "event_type": "string from allowed list",
  "reasoning": ["evidence bullet referencing telemetry/interaction metrics"],
  "timeline": ["00:00 - chronological observable interaction facts"],
  "scene_summary": "physical layout and entity relationships (string)",
  "evidence_profile": ["rapid_convergence", "destabilization_event", ... neutral indicators],
  "observable_assessment": "investigation-oriented neutral description (string)",
  "uncertainty_notes": "interaction vs posture ambiguity (string)",
  "interaction_narrative": "optional: between-entity dynamics summary (string)"
}"""


def build_analysis_prompt(
    evidence_metadata: dict,
    floor_evidence: dict,
    interaction_graph: dict,
    scene_anomaly: dict,
    track_memory: list,
    behavioral_context: dict = None,
) -> str:
    import json
    behavioral_context = behavioral_context or evidence_metadata.get("behavioral_context", {})
    temporal_sequences = evidence_metadata.get("temporal_sequences", {})
    behavioral_timeline = evidence_metadata.get("behavioral_timeline", {})

    return (
        "Perform conservative behavioral evidence analysis.\n\n"
        f"1. Per-track evidence metadata:\n{json.dumps(evidence_metadata, indent=2)}\n\n"
        f"2. Multi-entity behavioral context (interactions, motion energy, dynamics):\n"
        f"{json.dumps(behavioral_context, indent=2)}\n\n"
        f"3. Standardized behavioral timeline and replay markers:\n"
        f"{json.dumps(behavioral_timeline, indent=2)}\n\n"
        f"4. Temporal evidence chains (probabilistic, not conclusions):\n"
        f"{json.dumps(temporal_sequences, indent=2)}\n\n"
        f"5. Floor proximity evidence:\n{json.dumps(floor_evidence, indent=2)}\n\n"
        f"6. Interaction graph:\n{json.dumps(interaction_graph, indent=2)}\n\n"
        f"7. Accumulated scene evidence:\n{json.dumps(scene_anomaly, indent=2)}\n\n"
        f"8. Track history:\n{json.dumps(track_memory, indent=2)}\n\n"
        f"Respond with strict JSON:\n{RESPONSE_SCHEMA_HINT}"
    )
