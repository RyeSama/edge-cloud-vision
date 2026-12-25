#!/usr/bin/env python3
"""Run the fixed-confidence / uncertainty-budget / cloud-only ablation.

Input CSV columns::

    trial_id,condition,true_mm,edge_value_mm,edge_u_mm,confidence,
    cloud_value_mm,cloud_u_mm,edge_latency_ms,cloud_latency_ms

Rows must come from a real calibrated camera experiment.  This script does not
manufacture a dataset; it refuses to run when no CSV is supplied.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from ecvision.acceptance.budget import (  # noqa: E402
    AblationConfig,
    AblationTrial,
    ToleranceBand,
    UncertaintyBudget,
    run_ablation,
)

REQUIRED = {
    "trial_id",
    "true_mm",
    "edge_value_mm",
    "edge_u_mm",
    "confidence",
    "cloud_value_mm",
    "cloud_u_mm",
    "edge_latency_ms",
    "cloud_latency_ms",
}


def read_trials(path: Path) -> list[AblationTrial]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError("CSV has no header")
        missing = REQUIRED - set(reader.fieldnames)
        if missing:
            raise ValueError(f"CSV is missing required columns: {sorted(missing)}")
        trials: list[AblationTrial] = []
        seen: set[str] = set()
        for row in reader:
            trial = AblationTrial(
                trial_id=row["trial_id"].strip(),
                condition=(row.get("condition") or "clean").strip() or "clean",
                true_mm=float(row["true_mm"]),
                edge_value_mm=float(row["edge_value_mm"]),
                edge_u_mm=float(row["edge_u_mm"]),
                confidence=float(row["confidence"]),
                cloud_value_mm=float(row["cloud_value_mm"]),
                cloud_u_mm=float(row["cloud_u_mm"]),
                edge_latency_ms=float(row["edge_latency_ms"]),
                cloud_latency_ms=float(row["cloud_latency_ms"]),
            )
            if trial.trial_id in seen:
                raise ValueError(f"duplicate trial_id: {trial.trial_id}")
            seen.add(trial.trial_id)
            trials.append(trial)
    return trials


def markdown(result, trials: list[AblationTrial]) -> str:
    lines = [
        "# Uncertainty-budget gate ablation",
        "",
        "This report is generated from the supplied CSV. It is not a substitute "
        "for a documented calibration/measurement protocol.",
        "",
        f"- trials: {result.total}",
        f"- budget: {result.budget_limit_mm:.6f} mm (k={result.coverage_k:g})",
        "",
        "| method | cloud calls | cloud rate | MAE (mm) | RMSE (mm) | mean latency (ms) | p95 latency (ms) | within tolerance |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name in ("fixed_confidence", "uncertainty_budget", "cloud_only"):
        arm = result.arms[name]
        lines.append(
            f"| {name} | {arm.cloud_calls} | {arm.cloud_call_rate:.3f} | "
            f"{arm.mae_mm:.4f} | {arm.rmse_mm:.4f} | {arm.mean_latency_ms:.2f} | "
            f"{arm.p95_latency_ms:.2f} | {arm.within_tolerance_rate:.3f} |"
        )
    lines += ["", "## Notes", ""]
    lines += [f"- {note}" for note in result.notes]
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--target-mm", type=float, required=True)
    parser.add_argument("--lower-mm", type=float, required=True)
    parser.add_argument("--upper-mm", type=float, required=True)
    parser.add_argument("--budget-mm", type=float, required=True)
    parser.add_argument("--k", type=float, default=2.0)
    parser.add_argument("--confidence-threshold", type=float, default=0.90)
    parser.add_argument("--out", type=Path, default=Path("research/results/budget-ablation"))
    args = parser.parse_args()

    trials = read_trials(args.input)
    config = AblationConfig(
        tolerance=ToleranceBand(
            target_mm=args.target_mm, lower_mm=args.lower_mm, upper_mm=args.upper_mm
        ),
        budget=UncertaintyBudget(limit_mm=args.budget_mm, coverage_k=args.k),
        confidence_threshold=args.confidence_threshold,
    )
    result = run_ablation(trials, config)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "ablation.json").write_text(
        result.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    (args.out / "ablation.md").write_text(markdown(result, trials), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
