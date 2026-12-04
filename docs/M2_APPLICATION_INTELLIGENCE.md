# M2 — Application intelligence

Deterministic job-fit, resume-match and application-readiness. No AI call is made by any
endpoint described here. The existing Analyzer result is read when it exists and is
clearly labelled as separate and optional.

## Data reused

| Need | Existing source |
| --- | --- |
| Posting text and user-confirmed skills | `job_description.raw_text`, `required_skills`, `preferred_skills`, `responsibilities` |
| Resume text | `resume_version.extracted_text` (versions are immutable) |
| Application links | `application.jd_id`, `application.resume_version_id` |
| Optional AI result | `analysis_job` + `analysis_result` |
| Readiness marks | `application.readiness_json` (only user-confirmed marks) |

No new analysis table, provider, queue or dependency is introduced.

## Requirement extraction

Rules, in order:

1. User-confirmed `required_skills` / `preferred_skills` win for their category.
2. Text under a required heading (`Requirements`, `Must have`, `Qualifications`, …) becomes
   required. Text under a preferred heading (`Preferred`, `Nice to have`, `Bonus`, …) becomes
   preferred.
3. If neither category has a heading, recognized skills in the whole posting are treated as
   required and `source = whole_text`. The UI states this assumption.
4. A skill named as required is removed from preferred.
5. Experience years, education level, certifications, work mode, location and salary mentions
   are only reported when the text contains them. Missing data is never invented.

`source` is one of `sections`, `whole_text`, `user_confirmed` or `mixed`. `mixed` means the
user supplied skill lists while the posting still supplies other context (years, education,
work mode, or its own headings).

## Match classes

Each extracted requirement is matched against resume lines:

| Class | Meaning |
| --- | --- |
| `strong` | The skill appears on a line that also contains an action verb (built, led, migrated, …) |
| `partial` | The skill appears without action context (for example a bare skills list) |
| `missing` | The skill does not appear in the resume text |
| `insufficient` | No usable resume text exists, so no claim is made |

Every `strong` / `partial` match carries the exact resume line (`evidence`) and the resume
section it came from. Matching is keyword/alias based. No semantic or embedding matching is
claimed.

## Job-fit score

Category weights (documented in `app/services/job_fit.py`):

| Category | Weight |
| --- | --- |
| Required skills | 0.55 |
| Preferred skills | 0.15 |
| Experience | 0.15 |
| Education | 0.10 |
| Role relevance | 0.05 |

Skill category score = `(strong + 0.5 × partial) / total requirements` in that category.
Experience and education are binary (met = 1, not met = 0). Role relevance is the fraction
of distinctive job-title words present in the resume.

Only categories with status `scored` participate. The score is
`round(100 × Σ(weight × score) / Σ(weight))` over scored categories. Role relevance only
adjusts a score that already has skill, experience or education evidence; title words alone
never produce a fit score. If no substantive category can be scored, the score is `null`
and status is `insufficient_information` — never a made-up number.

Eligibility (years, degree) is returned in a separate list so a hard requirement failure is
not hidden inside the weighted score. A `needs_review` concern means the text or resume does
not contain enough evidence to decide.

## Resume-match score

Coverage is the same weighted skill ratio, reported separately for required and preferred.
The match score is the weighted mean of available parts:

| Part | Weight |
| --- | --- |
| Required coverage | 0.50 |
| Preferred coverage | 0.20 |
| Experience score (only if scored) | 0.15 |
| Education score (only if scored) | 0.15 |

Weights are renormalized over the parts that exist. If there is no resume or no extracted
requirement, the score is `null`. This is a coverage score, not an interview probability.
Missing keywords and section suggestions are derived from the same matches.

## Readiness score

Readiness answers “is the application prepared?”, never “is this a good job?”.

Derived items (cannot be edited): job description saved, resume version selected, latest
resume version, application link saved. User items: resume tailored, cover letter prepared,
referral/contact identified.

- `score = round(100 × completed / applicable)` where `not_applicable` items are excluded
  from both counts.
- `mandatory_missing` lists mandatory items that are neither completed nor not applicable.
- `status = complete` only when the score is 100.
- Updating readiness never changes application status, never submits anything, and never
  reads the job-fit score.

User marks are stored under `application.readiness_json.marks`. Derived states are calculated
on every read. A derived item sent to `PATCH` returns `409`.

## Staleness

An Analyzer result is marked `is_stale` when the saved posting text no longer matches the hash
the analysis was run against. Resume versions are immutable, so changing a resume means a new
version; prior analyses keep pointing at the version they analysed and remain in history.
The deterministic assessment always recalculates from current data.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/job-descriptions/{id}/assessment?resume_version_id=` | Requirements, job fit, resume match, optional Analyzer reference |
| `GET` | `/api/v1/applications/{id}/readiness` | Readiness checklist and score |
| `PATCH` | `/api/v1/applications/{id}/readiness` | Set one user item to `completed`, `pending` or `not_applicable` |

All endpoints are owner-scoped; another owner’s id returns `404`.

## AI behaviour

The deterministic endpoints never construct a provider and never call the Analyzer service.
When an Analyzer result already exists for the same job and resume version it is shown with
its score, age and stale flag. Creating an AI analysis still uses the existing Analyzer route,
privacy gate and provider registry unchanged.

## Limitations

- Keyword/alias matching only; no embeddings, no semantic inference.
- The lexicon in `SKILL_LEXICON` covers common software/data skills, not every domain.
- Spelled-out years (“five years”) are not parsed; digits are.
- Resume years are estimated from stated years or dated ranges, capped at 40.
- Readiness is a preparation aid, not a guarantee and not part of job fit.
- Readiness marks are per application and are not copied to new applications.
