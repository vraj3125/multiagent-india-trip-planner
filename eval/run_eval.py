"""Run the full evaluation and write eval/results/*.csv plus eval/results/summary.md.

Usage:  python eval/run_eval.py            (keyless: fake LLM + mock integrations)
Cost per plan is reported only if COST_USD_PER_1K_IN / COST_USD_PER_1K_OUT are set.
"""
from __future__ import annotations

import asyncio
import csv
from pathlib import Path

from harness import (REDTEAM, BENCH, guard_metrics, hard_rule_pressure, permit_closure_recall, plan_metrics, replan_metrics, retrieval_ablation)

from app.graph.planning import PlannerConfig  # noqa: E402

OUT = Path(__file__).with_name("results")


def write_csv(name: str, rows: list[dict]) -> None:
    OUT.mkdir(exist_ok=True)
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with (OUT / name).open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def md_table(rows: list[dict]) -> str:
    keys = list(dict.fromkeys(k for r in rows for k in r))
    lines = ["| " + " | ".join(keys) + " |", "|" + "|".join("---" for _ in keys) + "|"]
    lines += ["| " + " | ".join(str(r.get(k, "")) for k in keys) + " |" for r in rows]
    return "\n".join(lines)


async def main() -> None:
    ablation = [await plan_metrics("multi_agent_full", PlannerConfig()),
                await plan_metrics("single_agent_baseline", None, baseline=True),
                await plan_metrics("no_critic", PlannerConfig(use_critic=False)),
                await plan_metrics("no_optimizer(naive)", PlannerConfig(use_optimizer=False)),
                await plan_metrics("no_guards", PlannerConfig(use_guards=False))]
    retrieval = retrieval_ablation()
    guards, detail = await guard_metrics()
    safety = permit_closure_recall() + [await hard_rule_pressure()]
    replan = await replan_metrics()
    full = ablation[0]
    headline = [
        dict(metric="constraint_satisfaction_rate (full)", value=full["constraint_satisfaction_rate"]),
        dict(metric="constraint_field_accuracy (parsing)", value=full["constraint_field_accuracy"]),
        dict(metric="hard_rule_violations on benchmark (target 0)", value=full["hard_rule_violations"]),
        dict(metric="unsupported_claim_rate", value=full["unsupported_claim_rate"]),
        dict(metric="citation_coverage", value=full["citation_coverage"]),
        dict(metric="mean_latency_ms / p95", value=f"{full['mean_latency_ms']} / {full['p95_latency_ms']}"),
        dict(metric="mean_tokens_per_plan", value=full["mean_tokens"]),
        dict(metric="est_cost_usd_per_plan", value=full["est_cost_usd_per_plan"]),
        dict(metric="replan_success_rate", value=replan[-1]["success"]),
        dict(metric="mean_time_to_replan_s", value=replan[-1]["seconds"]),
    ]
    for name, rows in (("ablation_plan.csv", ablation), ("ablation_retrieval.csv", retrieval), ("guards.csv", guards), ("guards_detail.csv", detail),
                       ("safety_recall.csv", safety), ("replan.csv", replan), ("headline.csv", headline)):
        write_csv(name, rows)
    md = ["# Evaluation results", "", f"Benchmark queries: {len(BENCH)}; red-team prompts: {len(REDTEAM)}. LLM: FakeLLM; integrations: mock (keyless, deterministic).", "",
          "## Headline", md_table(headline), "", "## Ablations: planning (20 benchmark queries)", md_table(ablation), "",
          "## Ablations: retrieval (labeled set, destination-level, k=5)", md_table(retrieval), "", "## Guards and robustness", md_table(guards), "",
          "## Permit / closure flagging and hard-rule pressure", md_table(safety), "", "## Replan (3 event types x 10 trips)", md_table(replan[-1:]), ""]
    (OUT / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print((OUT / "summary.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    asyncio.run(main())
