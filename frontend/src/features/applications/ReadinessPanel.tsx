import clsx from "clsx";
import { CheckCircle2, Circle, CircleSlash, ClipboardCheck, TriangleAlert } from "lucide-react";

import { Badge } from "@/components/ui/Badge";
import { ErrorState, InlineAlert, LoadingBlock } from "@/components/ui/Feedback";
import { Select } from "@/components/ui/Form";
import { useToast } from "@/components/ui/Toast";
import { errorMessage } from "@/lib/api";
import { useReadiness, useUpdateReadiness } from "@/lib/queries";
import type { ReadinessItem, ReadinessMark, ReadinessState } from "@/lib/types";

const STATE_META: Record<
  ReadinessState,
  { label: string; tone: "success" | "warning" | "neutral" | "outline"; icon: typeof CheckCircle2 }
> = {
  completed: { label: "Completed", tone: "success", icon: CheckCircle2 },
  pending: { label: "Pending", tone: "neutral", icon: Circle },
  needs_review: { label: "Needs review", tone: "warning", icon: TriangleAlert },
  not_applicable: { label: "Not applicable", tone: "outline", icon: CircleSlash },
};

const MARK_OPTIONS: { value: ReadinessMark; label: string }[] = [
  { value: "pending", label: "Pending" },
  { value: "completed", label: "Completed" },
  { value: "not_applicable", label: "Not applicable" },
];

function ItemRow({
  item,
  disabled,
  onChange,
}: {
  item: ReadinessItem;
  disabled: boolean;
  onChange: (state: ReadinessMark) => void;
}) {
  const meta = STATE_META[item.state];
  const Icon = meta.icon;
  return (
    <li className="flex flex-wrap items-start justify-between gap-2 rounded-lg border border-line bg-surface-2/30 px-3 py-2.5">
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-1.5 text-sm font-medium text-fg">
          <Icon
            className={clsx(
              "h-3.5 w-3.5 shrink-0",
              item.state === "completed"
                ? "text-success"
                : item.state === "needs_review"
                  ? "text-warning"
                  : "text-subdued",
            )}
            aria-hidden
          />
          {item.label}
          {item.mandatory && <Badge tone="outline">Required</Badge>}
          {!item.editable && <Badge tone={meta.tone}>{meta.label}</Badge>}
        </p>
        <p className="mt-0.5 text-xs text-subdued">{item.hint}</p>
      </div>
      {item.editable ? (
        <Select
          aria-label={`${item.label} state`}
          className="h-8 w-36 text-xs"
          value={item.state}
          disabled={disabled}
          onChange={(event) => onChange(event.target.value as ReadinessMark)}
        >
          {MARK_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      ) : null}
    </li>
  );
}

export function ReadinessPanel({ applicationId }: { applicationId: string }) {
  const query = useReadiness(applicationId);
  const update = useUpdateReadiness(applicationId);
  const toast = useToast();

  async function mark(item: string, state: ReadinessMark) {
    try {
      await update.mutateAsync({ item, state });
    } catch (caught) {
      toast.error(errorMessage(caught));
    }
  }

  if (query.isLoading) return <LoadingBlock label="Checking application readiness…" />;
  if (query.isError) {
    return (
      <ErrorState
        message="Application readiness could not be loaded."
        onRetry={() => void query.refetch()}
      />
    );
  }
  const readiness = query.data;
  if (!readiness) return null;

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-line bg-surface-2/40 p-4">
        <div className="flex items-center justify-between gap-3">
          <p className="flex items-center gap-1.5 text-sm font-medium text-fg">
            <ClipboardCheck className="h-4 w-4 text-accent" aria-hidden />
            Application readiness
          </p>
          <span className="text-sm font-semibold tabular-nums text-fg">{readiness.score}%</span>
        </div>
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-line">
          <div
            className={clsx(
              "h-full rounded-full",
              readiness.score === 100 ? "bg-success" : "bg-accent",
            )}
            style={{ width: `${readiness.score}%` }}
          />
        </div>
        <p className="mt-2 text-xs text-muted">{readiness.explanation}</p>
      </div>

      {readiness.mandatory_missing.length > 0 && (
        <InlineAlert tone="warning" title="Blocking preparation tasks">
          {readiness.mandatory_missing.join(", ")}.
        </InlineAlert>
      )}

      <ul className="space-y-2">
        {readiness.items.map((item) => (
          <ItemRow
            key={item.key}
            item={item}
            disabled={update.isPending}
            onChange={(state) => void mark(item.key, state)}
          />
        ))}
      </ul>

      <p className="text-xs text-subdued">
        Readiness tracks preparation only. It does not change the application status, submit
        anything, or judge how likely you are to get the job.
      </p>
    </div>
  );
}
