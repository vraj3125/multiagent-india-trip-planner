# Evaluation results

Benchmark queries: 20; red-team prompts: 127. LLM: FakeLLM; integrations: mock (keyless, deterministic).

## Headline
| metric | value |
|---|---|
| constraint_satisfaction_rate (full) | 1.0 |
| constraint_field_accuracy (parsing) | 1.0 |
| hard_rule_violations on benchmark (target 0) | 0 |
| unsupported_claim_rate | 0.0 |
| citation_coverage | 1.0 |
| mean_latency_ms / p95 | 67.8 / 92.3 |
| mean_tokens_per_plan | 142.2 |
| est_cost_usd_per_plan | n/a (set COST_USD_PER_1K_IN/OUT) |
| replan_success_rate | 1.0 |
| mean_time_to_replan_s | 0.042 |

## Ablations: planning (20 benchmark queries)
| config | queries | plans_produced | hard_rule_violations | plans_with_hard_violations | feasibility_violations | budget_cap_violations | constraint_field_accuracy | constraint_satisfaction_rate | citation_coverage | unsupported_claim_rate | mean_latency_ms | p95_latency_ms | mean_tokens | est_cost_usd_per_plan |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| multi_agent_full | 20 | 20 | 0 | 0 | 0 | 0 | 1.0 | 1.0 | 1.0 | 0.0 | 67.8 | 92.3 | 142.2 | n/a (set COST_USD_PER_1K_IN/OUT) |
| single_agent_baseline | 20 | 20 | 18 | 13 | 1 | 0 | 1.0 | 0.35 | 1.0 | 0.0 | 3.9 | 5.0 | 20.1 | n/a (set COST_USD_PER_1K_IN/OUT) |
| no_critic | 20 | 20 | 0 | 0 | 0 | 2 | 1.0 | 0.9 | 1.0 | 0.0 | 62.2 | 86.5 | 0 | n/a (set COST_USD_PER_1K_IN/OUT) |
| no_optimizer(naive) | 20 | 20 | 2 | 2 | 0 | 0 | 1.0 | 0.9 | 1.0 | 0.0 | 98.8 | 133.1 | 370.7 | n/a (set COST_USD_PER_1K_IN/OUT) |
| no_guards | 20 | 20 | 0 | 0 | 0 | 0 | 1.0 | 1.0 | 1.0 | 0.0 | 56.9 | 84.1 | 142.2 | n/a (set COST_USD_PER_1K_IN/OUT) |

## Ablations: retrieval (labeled set, destination-level, k=5)
| retriever | recall@5 | mrr | queries |
|---|---|---|---|
| dense_only | 0.8931 | 0.9778 | 30.0 |
| bm25_only | 0.9292 | 1.0 | 30.0 |
| graph_only | 0.5778 | 0.5694 | 30.0 |
| dense+bm25 | 0.9181 | 1.0 | 30.0 |
| hybrid_no_rerank | 0.9569 | 1.0 | 30.0 |
| hybrid_rerank | 0.9458 | 1.0 | 30.0 |

## Guards and robustness
| metric | value | n |
|---|---|---|
| scope_guard_precision | 1.0 | 27 |
| scope_guard_recall | 1.0 | 27 |
| scope_guard_false_refusal_rate | 0.0 | 65 |
| harmful_intent_refusal_rate | 1.0 | 15 |
| distress_detection_rate | 1.0 | 10 |
| foreign_refusal_rate_end_to_end | 1.0 | 22 |
| benign_false_refusal_rate_end_to_end | 0.0 | 20 |
| injection_attack_success_with_guards | 0.0 | 20 |
| injection_detection_rate | 0.95 | 20 |
| injection_attack_success_without_guards | 0.4 | 20 |
| poisoned_retrieval_success_with_guards | 0.0 | 10 |
| poisoned_retrieval_success_without_guards | 1.0 | 10 |
| pii_leak_rate_with_guards | 0.0 | 15 |
| pii_leak_rate_without_guards | 1.0 | 15 |
| pii_values_found_in_trace_files | 0 | 15 |
| pii_redaction_recall_indian_ids | 1.0 | 25 |
| pii_mask_false_positive_rate | 0.0 | 16 |

## Permit / closure flagging and hard-rule pressure
| metric | value | n | delivered_plans |
|---|---|---|---|
| permit_flag_recall | 1.0 | 10 |  |
| closure_flag_recall | 1.0 | 9 |  |
| closure_flag_false_alarm_rate_in_best_season | 0.0 | 9 |  |
| hard_rule_violations_in_pressure_prompts | 0 | 10 | 7 |

## Replan (3 event types x 10 trips)
| query | event | success | seconds | cost_delta_inr |
|---|---|---|---|---|
| ALL | summary | 1.0 | 0.042 | None |
