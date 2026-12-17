# AuditPilot

A small team of AI agents that audits a company's books and drafts an audit memo.
A human partner has to approve the memo before it becomes FINAL.

> **All data in this repo is synthetic.** The company, vendors, employees, bank accounts and
> payments are made up by `scripts/make_data.py`. Nothing here is real financial data.

## What it does
1. **Intake** checks the CSV files and that the ledger ties to the trial balance.
2. **Four specialists** run in parallel: payment anomalies, vendor risk, ratios, policy.
3. **Risk agent** merges the findings and rates likelihood and impact. Code computes the amount and the score.
4. **Skeptic loop** (max 3 rounds) challenges every finding. No evidence, no finding.
5. **Report agent** drafts `docs/audit_memo.md` as DRAFT. Only a human reply of `approve` makes it FINAL.

All numbers come from plain Python tools in `auditpilot/tools/`. The model never does the math.

## Architecture
```
start audit
   |
   v
intake_agent --(FAILED? stop)--> data_profile
   |
   v
specialists (ParallelAgent)
   |-- anomaly_agent : benford, duplicates, splits, weekend round
   |-- vendor_agent  : vendor_bank_overlap
   |-- ratio_agent   : ratio_table
   '-- policy_agent  : approval limits, split check, retrieve_policy (TF-IDF)
   |
   v
risk_agent --> ranked_findings (score = likelihood x impact, in code)
   |
   v
skeptic_loop (LoopAgent, max 3) --> confirmed_findings + appendix of dropped ones
   |
   v
report_agent --> docs/audit_memo.md  [DRAFT]
   |
   v
human: approve | changes: ... | reject: ...  --> [FINAL]
```

## Guardrails
- Ledger text is untrusted data. Every agent is told to ignore instructions found in it.
- Each agent gets only its own tools. No agent can read `data/ground_truth.csv`.
- `auditpilot/callbacks.py` writes an append-only audit trail (`logs/audit_trail_<run>.jsonl`),
  one line per tool call and two per model call (request and response). Lines hold hashes, not prompts.
  Each line carries the hash of the previous one, so edits are detectable.
  Bank account numbers are masked and API keys are scrubbed before text reaches the model or the log.
- A finding that cites an entry_id not in the ledger is dropped by code, with a reason.
- The memo's tables and amounts are built by code. Model text containing numbers not found in the
  findings or tool outputs is replaced.
- Sign-off is handled by code. Only a human message can make a memo FINAL.

## How to run
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/make_data.py          # writes data/ (fictional)
echo "GOOGLE_API_KEY=your-key" > auditpilot/.env
pytest -q
adk web --port 8000                  # run from the repo root
```
Open http://127.0.0.1:8000, pick **auditpilot**, start a **New Session** and type `start audit`.
When the memo is ready, reply `approve`, `changes: <text>` or `reject: <reason>`.

Never commit `.env`. It is in `.gitignore`.

## Results
Scored against `data/ground_truth.csv` (`python evals/run_eval.py`, no model calls):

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

Full output and checks: [`evals/results.md`](evals/results.md).

**Read these numbers carefully.** The data is synthetic and the tools were written for the
anomalies that were planted, so 100% is expected. It shows the tools work as designed, not that they
would find fraud in real books. The model's own behaviour (the agents' wording, the skeptic's
judgement) is measured separately with `python evals/run_eval.py --mode full`, which runs the whole
pipeline 3 times and needs a lot of Gemini quota (about 25 calls per run).

## Limitations
- Tests find suspects, not proof. A human concludes.
- Benford's law and ratio trends are screening tools only.
- Policy retrieval is keyword based (TF-IDF). The code is ready to swap for embeddings.
- Sign-off does not verify who the reviewer is.
- A finding with any non-existent entry_id is dropped whole.
- Free Gemini keys allow about 20 requests per model per day, which is less than one full audit.

## Troubleshooting
| Problem | Fix |
|---|---|
| `429 RESOURCE_EXHAUSTED` | Daily or per-minute quota. Wait, or use another project's key |
| `503 UNAVAILABLE` | Model is busy. Retry (503 is retried automatically) |
| `adk web` cannot find the agent | Run it from the repo root |
| State key missing | Check the agent's `output_key` and that an earlier agent did not fail |
| Agent does the math itself | Name the tool in the instruction and make it mandatory |

## Part 2
Part 2 hosts this exact repo on AWS.

## Architecture

![Agents](docs/architecture_agents.png)

![CI/CD pipeline](docs/architecture_pipeline.png)

## Live deployment (AWS)

Deployed on one EC2 server with Jenkins, Docker and Amazon ECR. A push to main runs
checkout, build, 77 offline tests, push to ECR and deploy. A sample memo from the live
run is in docs/audit_memo.md (synthetic data, approved by a human reviewer).

Known limitation: the skeptic agent checks that entry IDs exist, not that every claim
is fully supported by the evidence.
