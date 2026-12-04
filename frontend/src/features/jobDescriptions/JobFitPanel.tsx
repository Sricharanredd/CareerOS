import clsx from "clsx";
import { AlertTriangle, CheckCircle2, FileSearch, Info, Target } from "lucide-react";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { ErrorState, InlineAlert, LoadingBlock } from "@/components/ui/Feedback";
import { Select } from "@/components/ui/Form";
import { formatRelative } from "@/lib/format";
import { useAllResumeVersions, useAssessment } from "@/lib/queries";
import type { FitCategory, JobFit, RequirementExtraction, ResumeMatch, SkillMatch } from "@/lib/types";

const STRENGTH_TONE = {
  strong: "success",
  partial: "warning",
  missing: "danger",
  insufficient: "neutral",
} as const;

const STRENGTH_LABEL = {
  strong: "Strong",
  partial: "Partial",
  missing: "Missing",
  insufficient: "No resume",
} as const;

function scoreTone(score: number | null) {
  if (score === null) return "neutral" as const;
  if (score >= 75) return "success" as const;
  if (score >= 50) return "warning" as const;
  return "danger" as const;
}

function CategoryRow({ category }: { category: FitCategory }) {
  const percent = category.score === null ? null : Math.round(category.score * 100);
  return (
    <div className="rounded-lg border border-line bg-surface-2/30 px-3 py-2">
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm font-medium text-fg">{category.label}</span>
        <span className="text-xs tabular-nums text-muted">
          {percent === null ? "Not scored" : `${percent}%`}
          <span className="ml-1.5 text-subdued">· weight {Math.round(category.weight * 100)}%</span>
        </span>
      </div>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-line">
        <div
          className={clsx(
            "h-full rounded-full",
            percent === null
              ? "bg-transparent"
              : percent >= 75
                ? "bg-success"
                : percent >= 50
                  ? "bg-warning"
                  : "bg-danger",
          )}
          style={{ width: `${percent ?? 0}%` }}
        />
      </div>
      <p className="mt-1 text-xs text-subdued">{category.detail}</p>
    </div>
  );
}

function SkillRow({ match }: { match: SkillMatch }) {
  return (
    <li className="rounded-lg border border-line bg-surface px-3 py-2">
      <div className="flex items-start justify-between gap-2">
        <span className="text-sm font-medium text-fg">{match.skill}</span>
        <Badge tone={STRENGTH_TONE[match.strength]}>{STRENGTH_LABEL[match.strength]}</Badge>
      </div>
      {match.evidence && (
        <p className="mt-1 line-clamp-2 text-xs text-muted">“{match.evidence}”</p>
      )}
      {match.source_section && match.source_section !== "general" && (
        <p className="mt-0.5 text-[11px] text-subdued">Found in: {match.source_section}</p>
      )}
    </li>
  );
}

function SkillGroup({
  title,
  matches,
  hint,
}: {
  title: string;
  matches: SkillMatch[];
  hint: string;
}) {
  if (matches.length === 0) {
    return (
      <div>
        <p className="text-[11px] font-medium uppercase tracking-wide text-subdued">{title}</p>
        <p className="mt-1 text-xs text-subdued">{hint}</p>
      </div>
    );
  }
  return (
    <div>
      <p className="text-[11px] font-medium uppercase tracking-wide text-subdued">
        {title} <span className="text-subdued">({matches.length})</span>
      </p>
      <ul className="mt-1.5 space-y-1.5">
        {matches.map((match) => (
          <SkillRow key={`${match.requirement}-${match.skill}`} match={match} />
        ))}
      </ul>
    </div>
  );
}

function RequirementsSummary({ requirements }: { requirements: RequirementExtraction }) {
  const badges: string[] = [];
  if (requirements.experience_years !== null) {
    badges.push(`${requirements.experience_years}+ years`);
  }
  if (requirements.education_mentioned) {
    badges.push(
      requirements.education_level === "none"
        ? "Degree mentioned"
        : `${requirements.education_level} degree`,
    );
  }
  if (requirements.work_mode) badges.push(requirements.work_mode.replace("_", "-"));
  if (requirements.location) badges.push(requirements.location);
  if (badges.length === 0 && requirements.salary_mentions.length === 0) return null;
  return (
    <div className="rounded-lg border border-line bg-surface-2/30 px-3 py-2">
      <p className="text-[11px] font-medium uppercase tracking-wide text-subdued">
        Extracted requirements
      </p>
      {badges.length > 0 && (
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          {badges.map((badge) => (
            <Badge key={badge} tone="outline">
              {badge}
            </Badge>
          ))}
        </div>
      )}
      {requirements.salary_mentions.map((mention) => (
        <p key={mention} className="mt-1 line-clamp-1 text-xs text-muted">
          Salary: {mention}
        </p>
      ))}
      {requirements.certifications.slice(0, 3).map((certification) => (
        <p key={certification.skill} className="mt-1 line-clamp-1 text-xs text-muted">
          Certification: {certification.skill}
        </p>
      ))}
    </div>
  );
}

function FitBody({
  fit,
  match,
  requirements,
}: {
  fit: JobFit;
  match: ResumeMatch;
  requirements: RequirementExtraction;
}) {
  const required = useMemo(
    () => fit.matches.filter((item) => item.requirement === "required"),
    [fit.matches],
  );
  const preferred = useMemo(
    () => fit.matches.filter((item) => item.requirement === "preferred"),
    [fit.matches],
  );
  const concerns = fit.eligibility.filter((item) => item.status !== "satisfied");

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <span
          className={clsx(
            "inline-flex h-14 w-14 items-center justify-center rounded-full border text-lg font-semibold tabular-nums",
            fit.score === null
              ? "border-line bg-surface-2 text-subdued"
              : fit.score >= 75
                ? "border-success/40 bg-success-soft text-success"
                : fit.score >= 50
                  ? "border-warning/40 bg-warning-soft text-warning"
                  : "border-danger/40 bg-danger-soft text-danger",
          )}
        >
          {fit.score ?? "—"}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-fg">
            {fit.status === "ok" ? "Job fit" : "Insufficient information"}
          </p>
          <p className="text-xs text-muted">{fit.recommendation}</p>
        </div>
        <Badge tone={scoreTone(fit.score)}>
          <Target className="h-3 w-3" aria-hidden />
          {match.score === null ? "Match not scored" : `Resume match ${match.score}`}
        </Badge>
      </div>

      {fit.missing_data.length > 0 && (
        <InlineAlert tone="warning" title="Missing data">
          {fit.missing_data.includes("resume") && "Attach a resume version. "}
          {fit.missing_data.includes("job_requirements") &&
            "The posting text did not contain recognizable requirements. "}
          Nothing is scored where evidence is missing.
        </InlineAlert>
      )}

      <RequirementsSummary requirements={requirements} />

      {concerns.length > 0 && (
        <InlineAlert tone={concerns.some((item) => item.status === "missing") ? "danger" : "warning"} title="Eligibility, checked separately">
          <ul className="space-y-1">
            {concerns.map((item) => (
              <li key={item.kind}>
                <span className="font-medium capitalize">{item.kind}:</span> {item.detail}
              </li>
            ))}
          </ul>
        </InlineAlert>
      )}

      <div className="space-y-1.5">
        {fit.categories.map((category) => (
          <CategoryRow key={category.key} category={category} />
        ))}
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <SkillGroup
          title="Required skills"
          matches={required}
          hint="No required skills were recognized in the posting text."
        />
        <SkillGroup
          title="Preferred skills"
          matches={preferred}
          hint="The posting did not mark separate preferred skills."
        />
      </div>

      {match.missing_keywords.length > 0 && (
        <div>
          <p className="text-[11px] font-medium uppercase tracking-wide text-subdued">
            Missing keywords
          </p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {match.missing_keywords.map((keyword) => (
              <Badge key={keyword} tone="danger">
                {keyword}
              </Badge>
            ))}
          </div>
        </div>
      )}

      <div>
        <p className="text-[11px] font-medium uppercase tracking-wide text-subdued">
          Resume match
        </p>
        <p className="mt-1 text-sm text-fg">{match.explanation}</p>
        {match.sections_to_improve.length > 0 && (
          <ul className="mt-2 space-y-1.5">
            {match.sections_to_improve.map((suggestion) => (
              <li key={suggestion.title} className="flex gap-2 text-xs text-muted">
                <span className="mt-1 h-1 w-1 shrink-0 rounded-full bg-accent" aria-hidden />
                <span>
                  <span className="font-medium text-fg">{suggestion.title}:</span>{" "}
                  {suggestion.detail}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

export function JobFitPanel({
  jobDescriptionId,
  initialResumeVersionId,
}: {
  jobDescriptionId: string;
  initialResumeVersionId?: string | null;
}) {
  const { versions, loading } = useAllResumeVersions(true);
  const [versionId, setVersionId] = useState<string | null>(null);
  const defaultId =
    versions.find((version) => version.id === initialResumeVersionId)?.id ??
    versions.find((version) => version.isCurrent)?.id ??
    versions[0]?.id ??
    null;
  const activeId = versions.some((version) => version.id === versionId) ? versionId : defaultId;
  const query = useAssessment(jobDescriptionId, activeId, !loading && versions.length > 0);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wide text-subdued">
          <FileSearch className="h-3.5 w-3.5" aria-hidden />
          Fit and resume match
        </p>
        {versions.length > 0 && (
          <Select
            aria-label="Resume version for fit analysis"
            className="h-8 w-auto max-w-56 text-xs"
            value={activeId ?? ""}
            onChange={(event) => setVersionId(event.target.value || null)}
          >
            {versions.map((version) => (
              <option key={version.id} value={version.id}>
                {version.resumeName} · v{version.versionNo}
                {version.label ? ` — ${version.label}` : ""}
                {version.isCurrent ? " (current)" : ""}
              </option>
            ))}
          </Select>
        )}
      </div>

      {versions.length === 0 ? (
        <InlineAlert tone="accent" title="Add a resume">
          Upload a resume version to score this job and see keyword evidence.
        </InlineAlert>
      ) : query.isLoading ? (
        <LoadingBlock label="Checking fit and resume match…" />
      ) : query.isError ? (
        <ErrorState
          message="Fit analysis could not be calculated."
          onRetry={() => void query.refetch()}
        />
      ) : query.data ? (
        <>
          <FitBody
            fit={query.data.job_fit}
            match={query.data.resume_match}
            requirements={query.data.requirements}
          />

          {query.data.analyzer ? (
            <div className="rounded-lg border border-line bg-surface-2/30 px-3 py-2 text-xs text-muted">
              <span className="inline-flex items-center gap-1.5 font-medium text-fg">
                {query.data.analyzer.is_stale ? (
                  <AlertTriangle className="h-3.5 w-3.5 text-warning" aria-hidden />
                ) : (
                  <CheckCircle2 className="h-3.5 w-3.5 text-success" aria-hidden />
                )}
                Optional AI analysis
              </span>{" "}
              {query.data.analyzer.score !== null
                ? `scored ${query.data.analyzer.score}`
                : "finished without a score"}{" "}
              · {formatRelative(query.data.analyzer.created_at)}
              {query.data.analyzer.is_stale
                ? " · the posting text changed since this analysis; re-run it for current advice."
                : "."}
            </div>
          ) : (
            <p className="flex items-start gap-1.5 text-xs text-subdued">
              <Info className="mt-0.5 h-3 w-3 shrink-0" aria-hidden />
              {query.data.disclaimer}
            </p>
          )}
        </>
      ) : null}
    </div>
  );
}
