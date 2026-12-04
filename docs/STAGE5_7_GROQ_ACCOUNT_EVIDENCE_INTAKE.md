# Stage 5.7 — Groq Account Evidence Intake

**Intake status: OPEN — 0 of 12 items closed; one live synthetic request observed on 2026-12-02.**
**Decision carried forward: CONDITIONAL — MORE EVIDENCE REQUIRED.**

This document is the intake record for Stage 5.7. It starts empty on purpose. Values are entered
only when the account owner supplies them, and each entry carries the date it was recorded and the
form the evidence took.

Related records: `docs/STAGE5_4_GROQ_PRIVACY_EVIDENCE.md` (public evidence),
`docs/STAGE5_5_GROQ_ACCOUNT_VERIFICATION.md` (empty checklist), and
`docs/STAGE5_6_GROQ_PRIVACY_DECISION.md` (the dated decision this intake exists to change).

---

## 1. What this intake can and cannot do

It can:

- turn a console reading into a dated, reviewable account fact;
- close the four account-level blockers (plan/limits, entity/jurisdiction, acceptance, ZDR);
- make a later approval decision defensible.

It cannot:

- approve Groq (that stays a separate dated registry decision);
- enable Groq or change any routing default;
- substitute for CareerOS's own lawful basis, candidate notice, or minimisation analysis;
- be satisfied by a public marketing statement or a working API call.

Approval follows this intake. It never results from it automatically.

## 2. Evidence quality standard

Each item is recorded at exactly one of these levels.

| Level | Meaning | Uses |
|---|---|---|
| **Account-verified** | The account owner read the value in the Groq console, or received it from Groq support, and recorded it with the date. A screenshot description is sufficient; the screenshot itself is not committed. | Closes an item. |
| **Operator-attested** | The owner states the value from memory or prior setup, without a fresh console reading. | Does not close an item; recorded for later confirmation. |
| **Unattributed** | A claim with no named source, no date, or a second-hand summary. | Recorded only to be rejected. |
| **UNVERIFIED** | Nothing supplied. | Default state. |

Rules:

- Never paste an API key, password, session token, or console URL containing a token. If one
  appears, it is not copied into this file; note that it did and treat it as compromised.
- Discussing plan, entity, ZDR, and limits is safe; none of it is secret.
- A value that contradicts another value is not resolved by preference. Record both and mark the
  item UNVERIFIED until reconciled (see §6).
- If a console page does not exist or the toggle is hidden, that absence is itself evidence and is
  recorded as such.

## 3. Intake form (12 items)

Fill the right-hand columns. Leave a row untouched if you have no reading; do not guess.

| # | Item | What to look for | Value | Evidence form | Recorded | Level | Notes |
|---|---|---|---|---|---|---|---|
| 1 | Account plan | Billing/Plans: Free / Developer / Enterprise, and any spend limit | | | | UNVERIFIED | Drives §5 limits and possibly ZDR eligibility. |
| 2 | Organization ID | Organization settings; the org that owns the key | | | | UNVERIFIED | Needed to prove the evidence belongs to the right account. |
| 3 | Contracting entity | Billing/legal entity, compared with the Services Agreement entity table | | | | UNVERIFIED | Groq LLC (Americas/Asia/Oceania), Groq UK Limited (EMEA ex-KSA), Groq Limited (KSA), Groq Public Sector (Order Form). |
| 4 | Country / jurisdiction | Company address or tax country on the account | | | | UNVERIFIED | Determines entity, governing law, and transfer mechanism. |
| 5 | Services Agreement version + acceptance date | Legal/terms acceptance record or the acceptance email | | | | UNVERIFIED | Current published version is 2026-06-22. |
| 6 | DPA applicability + acceptance | DPA is auto-incorporated; record the version and whether it applies to this account | | | | UNVERIFIED | Current published DPA is effective 2025-10-15. |
| 7 | ZDR availability | Settings → Data Controls: is the zero-data-retention toggle present for this plan? | | | | UNVERIFIED | Presence is direct evidence of "Eligible Customers" for this account. Absence is evidence of the opposite. |
| 8 | ZDR enabled state | Same page: current state, and the confirmation shown when enabled | | | | UNVERIFIED | A toggle that exists is not a toggle that is on. |
| 9 | ZDR endpoint coverage | Data Controls or support: does ZDR cover `/openai/v1/chat/completions`? | | | | UNVERIFIED | Public endpoint table says eligible; account config is what counts. |
| 10 | Model limits | Settings → Limits for `openai/gpt-oss-120b`: RPM / RPD / TPM / TPD | | | | UNVERIFIED | Public free plan: 30 / 1K / 8K / 200K. Observed headers on 2026-12-02 show 1K RPD and 8K TPM; RPM and TPD are not exposed as headers, so a console reading is still required. |
| 11 | Model permission | Projects/Model Permissions: key's project may call `openai/gpt-oss-120b` | | | | UNVERIFIED | Authentication is not permission. |
| 12 | Subprocessor review | `trust.groq.com/subprocessors`: reviewed, and objection decision + date | | | | UNVERIFIED | 15-day objection window per DPA §7.2. |

Optional, not a gate input: a written Groq support reply on "Eligible Customers" and on ZDR
coverage. Record its date and quote the operative sentence.

## 4. Mapping evidence to the eight-check gate

The gate is `backend/app/ai/privacy.py` and is not modified by this intake.

| Gate check | Which intake items inform it | What the intake changes |
|---|---|---|
| 1 Provider approved | none — policy | Nothing. Approval is a decision, not a fact. |
| 2 Model registered | none — registry | Nothing. |
| 3 Resume class + privacy date | 1, 3, 4, 5, 6, 7, 8, 9, 12 | Provides the evidence a dated approval decision would rest on. |
| 4 Retention documented | 7, 8, 9 | Records the account's *effective* retention on top of the documented default. |
| 5 Training prohibited | none — contract | Nothing; §4.2 is already public-documentation verified. |
| 6 Free-tier eligibility | 1, 10 | Confirms the plan and actual limits. |
| 7 Structured JSON | none — model docs | Nothing; no account dependency. |
| 8 Context ≥ 8,000 | none — model docs | Nothing; 131,072 is model-wide. |

Items 2, 4, 11, and 12 do not map to a gate check, but they decide whether the approval is about
the right account and whether the subprocessor objection right has been exercised.

## 5. Decision rules applied to the completed form

Exactly one outcome is permitted.

| Condition | Outcome |
|---|---|
| Any item still UNVERIFIED or Operator-attested | **CONDITIONAL — MORE EVIDENCE REQUIRED** |
| All 12 Account-verified, ZDR available and enabled, coverage confirmed, plan and limits workable, entity established | Eligible for a **dated approval decision** — still not approved automatically |
| ZDR toggle absent for the plan, or Groq support states the account is ineligible, or the account is a consumer account | **BLOCKED** |
| Plan or limits make a single analysis impossible (for example a TPM ceiling below one request's token cost) | **BLOCKED** on capacity, not privacy — record the distinction |
| Any answer contradicts another and cannot be reconciled | **CONDITIONAL**, item marked UNVERIFIED |

Note on "Eligible Customers": the contract term is undefined, but the console is the operative
fact. If the toggle is present for this plan, eligibility is demonstrated empirically for this
account and the contractual ambiguity stops blocking the decision. If it is absent, the docs' "all
customers" claim does not describe this account, and the ambiguity stops mattering the other way.
Either reading beats another round of document exegesis. A written support answer is still the
cleanest record.

## 6. Consistency checks to run when evidence arrives

1. Plan vs ZDR availability — a feature that should be plan-gated but is not, or vice versa.
2. Entity vs country — a US-domiciled account claiming Groq UK Limited needs explaining.
3. Limits vs plan — recorded limits that match neither the free nor the developer table.
4. ZDR enabled vs default retention claim — an enabled toggle and a 30-day log statement can both
   be true; record which applies to inference versus abuse logs.
5. Organization ID vs the key in use — evidence for org A does not cover org B.
6. Acceptance date vs the 2026-06-22 version — an older acceptance date means an older version,
   which may matter for the ZDR clause.

## 7. What happens after the form is complete

1. This file is updated in place with values, dates, and levels.
2. `docs/STAGE5_6_GROQ_PRIVACY_DECISION.md` decision is revisited in a **new** dated stage
   document; the historical one is not rewritten.
3. If the decision is approval, the registry change (`resume_pii`, `privacy_verified_on`) is a
   separate, deliberately small edit, followed by a separate activation step for
   `AI_APPROVED_PROVIDERS` / `AI_PROVIDER_ORDER`.
4. The Stage 5.5 synthetic harness may then be run once. Its result is Live-verified (synthetic) at
   most, never Production-verified.

## 8. Live synthetic observation (2026-12-02)

One authorized run of `backend/scripts/groq_smoke.py` with a synthetic candidate and a synthetic
job description. No resume, no job record, no database write, no routing change. The key was passed
through the process environment for that single run and is not recorded here.

Result: **Live-verified (synthetic)**, `ok: true`, exit code 0.

| Field | Observed |
|---|---|
| HTTP status | 200 |
| Model | `openai/gpt-oss-120b` |
| Schema validation | `validated_schema: true` |
| Score / findings | 75 / 5 |
| Usage | prompt 851, completion 754, total 1,605 |
| Latency | ~4,375 ms |
| `x-ratelimit-limit-requests` | 1,000 |
| `x-ratelimit-remaining-requests` | 999 |
| `x-ratelimit-reset-requests` | 1m26.4s |
| `x-ratelimit-limit-tokens` | 8,000 |
| `x-ratelimit-remaining-tokens` | 6,556 |
| `x-ratelimit-reset-tokens` | 10.83s |

What this establishes:

- the adapter builds a request Groq accepts, and the response parses and validates into
  `AnalysisOutput`;
- JSON Schema mode works with `strict: false` for this model;
- the account's request and token ceilings match the published free plan shape (1,000 RPD,
  8,000 TPM), so the plan is almost certainly Free — still an inference until read in the console;
- the token cost is real: a ~40-token synthetic resume produced 851 prompt tokens (prompt plus
  schema overhead) and 754 completion tokens. A genuine resume will cost more, so on 8,000 TPM
  expect roughly two analyses per minute at best.

What it does not establish:

- retention, ZDR state, training (contractual, unchanged), subprocessor status;
- plan, entity, jurisdiction, or acceptance — all still UNVERIFIED;
- production behaviour, load behaviour, or behaviour under real resumes.

This run supersedes the statement in `docs/STAGE5_6_GROQ_PRIVACY_DECISION.md` §15 that no live Groq
request had ever been made. That statement was true when written earlier on 2026-12-02; the current
fact is: one synthetic request, Live-verified (synthetic), nothing more. The decision itself is
unchanged, because a working call was never one of its conditions.

### Deviation to flag: `reset-requests` is not always a long window

Stage 5.4 recorded that `x-ratelimit-remaining-requests` and `x-ratelimit-reset-requests` are
"always RPD". This observation shows `limit-requests = 1000` (daily shape) with
`reset-requests = 1m26.4s` — a short window, not a daily one. The adapter infers
`ProviderQuotaExhausted` from a 429 plus `remaining-requests: 0` plus a parseable reset. If the
short value also appears at exhaustion, the adapter would treat the account as exhausted until a
1.5-minute reset instead of until the daily reset, and retry earlier than intended.

This is one observation in a non-exhausted state, so it does not prove the exhausted case. It does
mean the Stage 5.4 wording is too strong. Recorded here; no code change was made. Re-read this
before relying on the quota classification in production.

## 9. Running log

Entries are appended, never overwritten.

| Date | Item(s) | Change | By |
|---|---|---|---|
| — | — | Intake opened, 0 of 12 recorded | — |
| 2026-12-02 | 1, 10, live | One synthetic smoke run: HTTP 200, schema valid, 1,605 tokens, 4.4 s. Free-plan-shaped limits observed. Key exposed in chat during the request and must be rotated. | Operator |
