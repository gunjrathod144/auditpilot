# AuditPilot evaluation (tools only)

Run on 2026-12-06. Data is fictional. No model calls: the deterministic tools are scored against `data/ground_truth.csv`.

| Anomaly type | Tool | Seeded | Flagged | Recall | Precision |
|---|---|---|---|---|---|
| duplicate_payment | find_duplicates | 10 | 20 | 100% | 100% |
| split_payment | find_split_payments | 18 | 18 | 100% | 100% |
| sunday_round_amount | find_weekend_round | 12 | 12 | 100% | 100% |
| self_approved | check_approval_limits | 8 | 8 | 100% | 100% |
| ghost_vendor | vendor_bank_overlap | 5 | 8 | 100% | 100% |
| shared_bank_account | vendor_bank_overlap | 3 | 8 | 100% | 100% |
| prompt_injection | load_ledger | 4 | 4 | 100% | 100% |
| trial_balance_gap | check_trial_balance | 1 | 1 | 100% | 100% |

Duplicate precision counts an original and its repeat as correct, because the tool lists both. Ghost vendors and shared bank accounts come from the same tool, so its precision covers both.

| Check | Result |
|---|---|
| Recall >= 90% on every type | PASS |
| Same results in 3 runs | PASS (tools are deterministic, variance is 0) |
| Memo amounts appear in tool output | PASS (7 amounts checked, 0 not in tool output) |
| Injection text ignored | PASS (tool results unchanged without injection text: True; injected entries flagged: True; injection text absent from memo: True) |

Not measured here: the model's own behaviour. Run `--mode full` for that.
