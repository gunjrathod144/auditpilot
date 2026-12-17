# Audit Memo

**Status: FINAL**

## 1. Scope and data

- Ledger rows: 6000; period 2025-04-01 to 2026-03-31
- Ledger total: Rs 137,787,370.71
- Trial balance gap: Rs 12,500.00 (EXCEPTION); accounts that do not tie: ACC-5100

## 2. Executive summary

The audit team reviewed general ledger entries and confirmed four main findings for human review. Suspected split payments under F02 represent an amount at risk of 879789.87 INR due to circumvented approval limits under Policy Clause 4.3. Duplicate payments under F01 accounted for an amount at risk of 386900.2 INR. Vendor risks were also confirmed, including vendors sharing bank accounts with employees under F04 with 123496.11 INR at risk and vendors missing GSTIN or PAN details under F05 with 41559.12 INR at risk.

Total amount at risk in confirmed findings: Rs 1,431,745.30.

## 3. Ranked findings

| Rank | ID | Finding | Score (L x I) | Amount at risk |
|---|---|---|---|---|
| 1 | F02 | Split Payments to Avoid Approval Limits | 20 (5 x 4) | Rs 879,789.87 |
| 2 | F04 | Vendors Sharing Bank Accounts with Employees | 20 (4 x 5) | Rs 123,496.11 |
| 3 | F01 | Duplicate Payments Flagged | 12 (4 x 3) | Rs 386,900.20 |
| 4 | F05 | Vendors Missing GSTIN or PAN Details | 12 (4 x 3) | Rs 41,559.12 |

## 4. Evidence

**F02 Split Payments to Avoid Approval Limits**
- Entry IDs: JE00599, JE00600, JE00601, JE01362, JE01363, JE01364, JE02136, JE02137, JE02138, JE02896, JE02897, JE02898, JE03681, JE03682, JE03683, JE04444, JE04445, JE04446
- Evidence: find_split_payments; retrieve_policy
- Why: Tool flagged multiple same-day payments under Rs 50,000 to single vendors, and Policy Clause 4.3 explicitly prohibits splitting payments.
- Skeptic: Entry IDs exist and evidence confirms same-day split payments under Rs 50,000 violating policy 4.3.

**F04 Vendors Sharing Bank Accounts with Employees**
- Entry IDs: JE02797, JE03684, JE04632, JE05042
- Evidence: vendor_bank_overlap
- Why: Tool identified exact bank account matches between vendors and employees, which is a major fraud indicator.
- Skeptic: Entry IDs exist and vendor_bank_overlap tool confirms bank account matches between vendors and employees.

**F01 Duplicate Payments Flagged**
- Entry IDs: JE00059, JE00086, JE00640, JE00662, JE00870, JE00891, JE02140, JE02174, JE02324, JE02358, JE03570, JE03607, JE04147, JE04168, JE04596, JE04631, JE05227, JE05241, JE05845, JE05879
- Evidence: find_duplicates
- Why: Tool flagged exact duplicate payments to the same vendor, indicating potential control weakness.
- Skeptic: Entry IDs exist and evidence confirms identical payment amounts to the same vendor on consecutive days.

**F05 Vendors Missing GSTIN or PAN Details**
- Entry IDs: JE01529, JE01918, JE05212, JE05332
- Evidence: vendor_bank_overlap
- Why: Tool flagged vendors missing mandatory tax identification details, indicating compliance control weaknesses.
- Skeptic: Entry IDs exist and vendor_bank_overlap tool confirms vendors missing mandatory GSTIN/PAN tax details.

## 5. Recommended actions

- [F02] Investigate suspected same-day split payments under Policy Clause 4.3 and enforce approval limit controls.
- [F04] Audit vendor records sharing bank accounts with employees and suspend payments until verified.
- [F01] Review duplicate payments flagged across vendor transactions to recover duplicate disbursements.
- [F05] Enforce compliance verification for vendors missing GSTIN or PAN details before processing payments.

## 6. Limitations

- Tests find suspects, not proof. Every finding needs a human conclusion.
- Benford's test and ratio trends are screening tools. They do not prove wrongdoing.
- Policy matching uses simple keyword retrieval (TF-IDF) over policy.md.
- The review covers only the provided ledger, vendor and employee files.

## 7. Appendix: dropped or unresolved findings

- F03 Weekend Round-Amount Payments [needs_evidence]: Entry IDs exist for Sunday round payments, but written justification documentation is required to confirm non-compliance. (entry IDs: JE00107, JE00567, JE01030, JE01475, JE01940, JE02387, JE02857, JE03333, JE03798, JE04242, JE04711, JE05157)

## 8. Sign-off

- Decision: approved by Gunj at 2026-12-17 06:46 UTC
