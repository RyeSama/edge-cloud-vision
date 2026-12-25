from __future__ import annotations

import pytest

from ecvision.acceptance.budget import (
    AblationConfig,
    AblationTrial,
    BudgetGate,
    Decision,
    MeasurementCandidate,
    ToleranceBand,
    UncertaintyBudget,
    run_ablation,
)


def _gate(**kwargs):
    return BudgetGate(
        UncertaintyBudget(limit_mm=0.10, coverage_k=2.0),
        ToleranceBand(target_mm=50.0, lower_mm=49.9, upper_mm=50.1),
        **kwargs,
    )


def test_within_budget_accepts():
    decision = _gate().evaluate(MeasurementCandidate(value_mm=50.0, u_mm=0.04))
    assert decision.decision is Decision.ACCEPT
    assert decision.expanded_u_mm == pytest.approx(0.08)
    assert decision.budget_ok is True


def test_over_budget_goes_to_cloud_review():
    decision = _gate().evaluate(MeasurementCandidate(value_mm=50.0, u_mm=0.06))
    assert decision.decision is Decision.CLOUD_REVIEW
    assert decision.reason == "uncertainty_over_budget"
    assert decision.expanded_u_mm == pytest.approx(0.12)


def test_outside_tolerance_is_rejected_before_budget():
    decision = _gate().evaluate(MeasurementCandidate(value_mm=50.3, u_mm=0.08))
    assert decision.decision is Decision.REJECT
    assert decision.reason == "outside_tolerance"


def test_guard_band_overlap_goes_to_review_even_if_budget_ok():
    decision = _gate().evaluate(MeasurementCandidate(value_mm=50.09, u_mm=0.04))
    assert decision.decision is Decision.CLOUD_REVIEW
    assert decision.reason == "guard_band_overlap"


def test_optional_confidence_floor_is_an_extra_gate():
    decision = _gate(confidence_floor=0.9).evaluate(
        MeasurementCandidate(value_mm=50.0, u_mm=0.04, confidence=0.8)
    )
    assert decision.decision is Decision.CLOUD_REVIEW
    assert decision.reason == "low_confidence"


def _trial(i: int, edge_u: float, confidence: float, edge_value: float, cloud_value: float):
    return AblationTrial(
        trial_id=f"t{i}",
        condition="clean",
        true_mm=50.0,
        edge_value_mm=edge_value,
        edge_u_mm=edge_u,
        confidence=confidence,
        cloud_value_mm=cloud_value,
        cloud_u_mm=0.02,
        edge_latency_ms=10.0,
        cloud_latency_ms=100.0,
    )


def test_ablation_three_arms_and_call_rates():
    trials = [
        _trial(0, 0.04, 0.95, 50.00, 50.00),
        _trial(1, 0.08, 0.95, 50.00, 50.00),
        _trial(2, 0.04, 0.70, 50.00, 50.01),
    ]
    config = AblationConfig(
        tolerance=ToleranceBand(target_mm=50.0, lower_mm=49.9, upper_mm=50.1),
        budget=UncertaintyBudget(limit_mm=0.10, coverage_k=2.0),
    )
    result = run_ablation(trials, config)
    assert result.arms["fixed_confidence"].cloud_calls == 1
    assert result.arms["uncertainty_budget"].cloud_calls == 1
    assert result.arms["cloud_only"].cloud_calls == 3
    assert result.arms["uncertainty_budget"].mae_mm == pytest.approx(0.0)


def test_ablation_requires_trials():
    config = AblationConfig(
        tolerance=ToleranceBand(target_mm=50.0, lower_mm=49.9, upper_mm=50.1),
        budget=UncertaintyBudget(limit_mm=0.10),
    )
    with pytest.raises(ValueError):
        run_ablation([], config)
