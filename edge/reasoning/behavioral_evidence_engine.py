"""
Fuses interaction, temporal, kinetic, and stability evidence into accumulator signals.
"""

from typing import Any, Dict, List


def build_behavioral_evidence_signals(
    interaction_telemetry: Dict[str, Any],
    motion_energy: Dict[str, Any],
    instability_telemetry: Dict[str, Any],
    sequence_result: Dict[str, Any],
    dynamics_summary: Dict[str, Any],
    tracking_quality: float = 1.0,
) -> Dict[str, float]:
    """Evidence signals for accumulator — weighted by tracking quality."""
    q = max(0.3, min(1.0, tracking_quality))
    signals: Dict[str, float] = {}

    max_approach = interaction_telemetry.get("max_approach_velocity", 0)
    max_intersection = interaction_telemetry.get("max_trajectory_intersection", 0)
    if max_approach > 15:
        signals["rapid_approach"] = min(1.0, max_approach / 40.0) * q
    if max_intersection > 0.55:
        signals["trajectory_convergence"] = max_intersection * q

    if instability_telemetry.get("max_vertical_stability_drop", 0) > 0.35:
        signals["destabilization_event"] = (
            instability_telemetry["max_vertical_stability_drop"] * q
        )

    if dynamics_summary.get("max_suppression_duration", 0) > 2.5:
        signals["suppression_duration"] = min(
            1.0, dynamics_summary["max_suppression_duration"] / 8.0
        ) * q

    if dynamics_summary.get("max_dominance_asymmetry", 0) > 0.5:
        signals["dominance_asymmetry"] = dynamics_summary["max_dominance_asymmetry"] * q

    chaos = motion_energy.get("chaos_index", 0)
    if chaos > 0.5:
        signals["chaos_index"] = chaos * q

    if motion_energy.get("acceleration_spike_detected"):
        signals["acceleration_spike"] = 0.7 * q

    for chain in sequence_result.get("evidence_chains", []):
        conf = chain.get("confidence", 0)
        if chain.get("chain_id") == "A_approach_destabilization" and conf > 0.5:
            signals["approach_destabilization_chain"] = conf * q
        if chain.get("chain_id") == "suppression_proximity" and conf > 0.5:
            signals["suppression_proximity_chain"] = conf * q
        if chain.get("chain_id") == "C_chaos_instability" and conf > 0.5:
            signals["crowd_chaos_chain"] = conf * q

    if interaction_telemetry.get("rapid_convergence_count", 0) >= 1:
        signals["rapid_convergence"] = min(
            1.0, 0.5 + interaction_telemetry["rapid_convergence_count"] * 0.2
        ) * q

    escape_inv = 1.0 - dynamics_summary.get("max_dominance_asymmetry", 0) * 0.3
    if dynamics_summary.get("any_grounded_persistence"):
        signals["grounded_interaction_persistence"] = 0.6 * q * escape_inv

    return signals
