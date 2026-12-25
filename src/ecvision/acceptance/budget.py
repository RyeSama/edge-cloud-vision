"""Uncertainty-budget gate and a three-arm edge/cloud ablation.

The gate shown here is deliberately narrower than a general acceptance policy:
it asks whether the *expanded measurement uncertainty* fits a declared budget,
not whether a classifier's softmax is above a threshold.  A cloud review may
return a second, higher-resolution measurement; an LLM is not asked to invent a
millimetre value.
"""

from __future__ import annotations

import math
from enum import Enum
from statistics import mean
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Decision(str, Enum):
    ACCEPT = "accept"
    CLOUD_REVIEW = "cloud_review"
    REJECT = "reject"


class ToleranceBand(StrictModel):
    target_mm: float
    lower_mm: float
    upper_mm: float

    @model_validator(mode="after")
    def check_band(self) -> ToleranceBand:
        if not self.lower_mm < self.target_mm < self.upper_mm:
            raise ValueError("lower_mm < target_mm < upper_mm is required")
        return self

    def contains(self, value_mm: float) -> bool:
        return self.lower_mm <= value_mm <= self.upper_mm


class UncertaintyBudget(StrictModel):
    """Maximum allowed expanded uncertainty for one measurement."""

    limit_mm: float = Field(gt=0.0)
    coverage_k: float = Field(default=2.0, gt=0.0)
    name: str = Field(default="default", min_length=1, max_length=80)

    def expanded_u(self, standard_u_mm: float) -> float:
        if standard_u_mm < 0:
            raise ValueError("standard uncertainty must be >= 0")
        return self.coverage_k * standard_u_mm

    def within_budget(self, standard_u_mm: float) -> bool:
        return self.expanded_u(standard_u_mm) <= self.limit_mm


class MeasurementCandidate(StrictModel):
    value_mm: float = Field(ge=0.0)
    u_mm: float = Field(ge=0.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    label: str = Field(default="part", min_length=1, max_length=120)


class BudgetDecision(StrictModel):
    decision: Decision
    reason: Literal[
        "within_budget",
        "outside_tolerance",
        "uncertainty_over_budget",
        "guard_band_overlap",
        "low_confidence",
    ]
    interval_low_mm: float
    interval_high_mm: float
    expanded_u_mm: float
    budget_ok: bool
    within_tolerance: bool
    semantics_ok: bool


class BudgetGate:
    """Apply the budget rule to a single measurement candidate."""

    def __init__(
        self,
        budget: UncertaintyBudget,
        tolerance: ToleranceBand,
        *,
        confidence_floor: float | None = None,
    ) -> None:
        if confidence_floor is not None and not 0.0 <= confidence_floor <= 1.0:
            raise ValueError("confidence_floor must be in [0, 1]")
        self.budget = budget
        self.tolerance = tolerance
        self.confidence_floor = confidence_floor

    def evaluate(self, candidate: MeasurementCandidate) -> BudgetDecision:
        expanded_u = self.budget.expanded_u(candidate.u_mm)
        low = candidate.value_mm - expanded_u
        high = candidate.value_mm + expanded_u
        within_tolerance = self.tolerance.contains(candidate.value_mm)
        budget_ok = expanded_u <= self.budget.limit_mm
        semantics_ok = True

        if not within_tolerance:
            return BudgetDecision(
                decision=Decision.REJECT,
                reason="outside_tolerance",
                interval_low_mm=low,
                interval_high_mm=high,
                expanded_u_mm=expanded_u,
                budget_ok=budget_ok,
                within_tolerance=False,
                semantics_ok=semantics_ok,
            )

        if not budget_ok:
            return BudgetDecision(
                decision=Decision.CLOUD_REVIEW,
                reason="uncertainty_over_budget",
                interval_low_mm=low,
                interval_high_mm=high,
                expanded_u_mm=expanded_u,
                budget_ok=False,
                within_tolerance=True,
                semantics_ok=semantics_ok,
            )

        if self.confidence_floor is not None:
            confidence = candidate.confidence if candidate.confidence is not None else 1.0
            if confidence < self.confidence_floor:
                return BudgetDecision(
                    decision=Decision.CLOUD_REVIEW,
                    reason="low_confidence",
                    interval_low_mm=low,
                    interval_high_mm=high,
                    expanded_u_mm=expanded_u,
                    budget_ok=True,
                    within_tolerance=True,
                    semantics_ok=False,
                )

        if low < self.tolerance.lower_mm or high > self.tolerance.upper_mm:
            return BudgetDecision(
                decision=Decision.CLOUD_REVIEW,
                reason="guard_band_overlap",
                interval_low_mm=low,
                interval_high_mm=high,
                expanded_u_mm=expanded_u,
                budget_ok=True,
                within_tolerance=True,
                semantics_ok=semantics_ok,
            )

        return BudgetDecision(
            decision=Decision.ACCEPT,
            reason="within_budget",
            interval_low_mm=low,
            interval_high_mm=high,
            expanded_u_mm=expanded_u,
            budget_ok=True,
            within_tolerance=True,
            semantics_ok=semantics_ok,
        )


class AblationTrial(StrictModel):
    trial_id: str = Field(min_length=1, max_length=200)
    condition: str = Field(default="clean", min_length=1, max_length=64)
    true_mm: float = Field(ge=0.0)
    edge_value_mm: float = Field(ge=0.0)
    edge_u_mm: float = Field(ge=0.0)
    confidence: float = Field(ge=0.0, le=1.0)
    cloud_value_mm: float = Field(ge=0.0)
    cloud_u_mm: float = Field(ge=0.0)
    edge_latency_ms: float = Field(ge=0.0)
    cloud_latency_ms: float = Field(ge=0.0)


class AblationConfig(StrictModel):
    tolerance: ToleranceBand
    budget: UncertaintyBudget
    confidence_threshold: float = Field(default=0.90, ge=0.0, le=1.0)


class ArmMetrics(StrictModel):
    method: Literal["fixed_confidence", "uncertainty_budget", "cloud_only"]
    total: int = Field(ge=1)
    cloud_calls: int = Field(ge=0)
    cloud_call_rate: float = Field(ge=0.0, le=1.0)
    mae_mm: float = Field(ge=0.0)
    rmse_mm: float = Field(ge=0.0)
    mean_latency_ms: float = Field(ge=0.0)
    p95_latency_ms: float = Field(ge=0.0)
    within_tolerance_rate: float = Field(ge=0.0, le=1.0)


class AblationResult(StrictModel):
    total: int = Field(ge=1)
    budget_limit_mm: float
    coverage_k: float
    arms: dict[str, ArmMetrics]
    notes: list[str] = Field(default_factory=list)


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil(percentile * len(ordered)) - 1))
    return float(ordered[rank])


def _metrics(
    method: Literal["fixed_confidence", "uncertainty_budget", "cloud_only"],
    trials: list[AblationTrial],
    config: AblationConfig,
    should_cloud,
) -> ArmMetrics:
    calls = 0
    errors: list[float] = []
    latencies: list[float] = []
    inside = 0
    for trial in trials:
        use_cloud = bool(should_cloud(trial))
        if use_cloud:
            calls += 1
            value = trial.cloud_value_mm
            latency = trial.edge_latency_ms + trial.cloud_latency_ms
        else:
            value = trial.edge_value_mm
            latency = trial.edge_latency_ms
        errors.append(value - trial.true_mm)
        latencies.append(latency)
        inside += int(config.tolerance.contains(value))
    total = len(trials)
    return ArmMetrics(
        method=method,
        total=total,
        cloud_calls=calls,
        cloud_call_rate=calls / total,
        mae_mm=mean(abs(error) for error in errors),
        rmse_mm=math.sqrt(mean(error * error for error in errors)),
        mean_latency_ms=mean(latencies),
        p95_latency_ms=_percentile(latencies, 0.95),
        within_tolerance_rate=inside / total,
    )


def run_ablation(trials: list[AblationTrial], config: AblationConfig) -> AblationResult:
    if not trials:
        raise ValueError("at least one trial is required")

    def fixed_confidence(trial: AblationTrial) -> bool:
        return trial.confidence < config.confidence_threshold

    def uncertainty_budget(trial: AblationTrial) -> bool:
        expanded = config.budget.expanded_u(trial.edge_u_mm)
        interval_low = trial.edge_value_mm - expanded
        interval_high = trial.edge_value_mm + expanded
        return (
            expanded > config.budget.limit_mm
            or interval_low < config.tolerance.lower_mm
            or interval_high > config.tolerance.upper_mm
        )

    def cloud_only(trial: AblationTrial) -> bool:
        return True

    arms = {
        "fixed_confidence": _metrics("fixed_confidence", trials, config, fixed_confidence),
        "uncertainty_budget": _metrics("uncertainty_budget", trials, config, uncertainty_budget),
        "cloud_only": _metrics("cloud_only", trials, config, cloud_only),
    }
    return AblationResult(
        total=len(trials),
        budget_limit_mm=config.budget.limit_mm,
        coverage_k=config.budget.coverage_k,
        arms=arms,
        notes=[
            "cloud_value_mm is a second/high-resolution measurement, not an LLM-generated value",
            "MAE/RMSE are computed on the final value (edge or cloud) over all trials",
            "latency is edge_latency_ms plus cloud_latency_ms when cloud is called",
        ],
    )
