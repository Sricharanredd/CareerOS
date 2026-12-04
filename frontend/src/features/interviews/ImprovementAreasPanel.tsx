import { Pencil, Plus, Target, Trash2 } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState, ErrorState, InlineAlert, LoadingBlock } from "@/components/ui/Feedback";
import { Field, Select, Textarea, Input } from "@/components/ui/Form";
import { Modal } from "@/components/ui/Overlay";
import { useToast } from "@/components/ui/Toast";
import { IMPROVEMENT_STATUS_LABEL } from "@/lib/constants";
import { errorMessage } from "@/lib/api";
import {
  useCreateImprovementArea,
  useDeleteImprovementArea,
  useImprovementAreas,
  useInterviews,
  useUpdateImprovementArea,
} from "@/lib/queries";
import type { ImprovementArea, ImprovementStatus } from "@/lib/types";

interface AreaForm {
  title: string;
  status: ImprovementStatus;
  notes: string;
  interview_id: string;
}

function emptyForm(interviewId?: string | null): AreaForm {
  return { title: "", status: "not_started", notes: "", interview_id: interviewId ?? "" };
}

function clean(value: string): string | null {
  return value.trim() || null;
}

export function ImprovementAreasPanel({ interviewId }: { interviewId?: string | null }) {
  const toast = useToast();
  const [status, setStatus] = useState("all");
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<ImprovementArea | null>(null);
  const [form, setForm] = useState<AreaForm>(() => emptyForm(interviewId));
  const [formError, setFormError] = useState<string | null>(null);

  const areas = useImprovementAreas({
    status: status === "all" ? undefined : status,
    interview_id: interviewId ?? undefined,
  });
  const interviews = useInterviews({ scope: "all" });
  const createArea = useCreateImprovementArea();
  const updateArea = useUpdateImprovementArea();
  const deleteArea = useDeleteImprovementArea();

  const items = areas.data?.items ?? [];
  const interviewOptions = interviews.data?.items ?? [];

  function openNew() {
    setEditing(null);
    setForm(emptyForm(interviewId));
    setFormError(null);
    setOpen(true);
  }

  function openEdit(area: ImprovementArea) {
    setEditing(area);
    setForm({
      title: area.title,
      status: area.status,
      notes: area.notes ?? "",
      interview_id: area.interview_id ?? "",
    });
    setFormError(null);
    setOpen(true);
  }

  function save() {
    const title = form.title.trim();
    if (!title) {
      setFormError("Give the improvement area a name.");
      return;
    }
    setFormError(null);
    const payload = {
      title,
      status: form.status,
      notes: clean(form.notes),
      interview_id: form.interview_id || null,
    };
    const options = {
      onSuccess: () => {
        setOpen(false);
        toast.success(editing ? "Improvement area updated" : "Improvement area added");
      },
      onError: (mutationError: unknown) => setFormError(errorMessage(mutationError)),
    };
    if (editing) {
      updateArea.mutate({ id: editing.id, payload }, options);
    } else {
      createArea.mutate(payload, options);
    }
  }

  return (
    <section className="space-y-4" aria-labelledby="improvement-heading">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="improvement-heading" className="text-sm font-semibold text-fg">
            Areas to improve
          </h3>
          <p className="mt-0.5 text-xs text-muted">
            Track themes from your own debriefs and mark progress honestly.
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          onClick={openNew}
          icon={<Plus className="h-4 w-4" />}
        >
          Add area
        </Button>
      </div>

      <Field label="Status" htmlFor="improvement-status-filter" className="sm:max-w-56">
        <Select
          id="improvement-status-filter"
          value={status}
          onChange={(event) => setStatus(event.target.value)}
        >
          <option value="all">All statuses</option>
          {Object.entries(IMPROVEMENT_STATUS_LABEL).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
      </Field>

      {areas.isLoading ? (
        <LoadingBlock label="Loading improvement areas…" />
      ) : areas.isError ? (
        <ErrorState
          message="Improvement areas could not be loaded."
          onRetry={() => void areas.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          className="py-10"
          icon={<Target className="h-5 w-5" />}
          title={status === "all" ? "No improvement areas yet" : "No areas with this status"}
          description={
            status === "all"
              ? "Add a theme such as SQL, system design or communication."
              : "Try another status filter."
          }
        />
      ) : (
        <ul className="space-y-2">
          {items.map((area) => (
            <li key={area.id} className="rounded-xl border border-line bg-surface p-3.5">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-fg">{area.title}</p>
                  {area.interview_label && (
                    <p className="mt-0.5 text-[11px] text-subdued">
                      Linked to {area.interview_label}
                    </p>
                  )}
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    onClick={() => openEdit(area)}
                    aria-label={`Edit improvement area: ${area.title}`}
                    className="flex h-7 w-7 items-center justify-center rounded-md text-subdued hover:bg-surface-2 hover:text-fg"
                  >
                    <Pencil className="h-3.5 w-3.5" aria-hidden />
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      deleteArea.mutate(area.id, {
                        onError: (mutationError) => toast.error(errorMessage(mutationError)),
                      })
                    }
                    aria-label={`Delete improvement area: ${area.title}`}
                    className="flex h-7 w-7 items-center justify-center rounded-md text-subdued hover:bg-danger-soft hover:text-danger"
                  >
                    <Trash2 className="h-3.5 w-3.5" aria-hidden />
                  </button>
                </div>
              </div>
              {area.notes && (
                <p className="mt-2 whitespace-pre-wrap rounded-lg bg-surface-2/60 px-2.5 py-2 text-xs leading-relaxed text-muted">
                  {area.notes}
                </p>
              )}
              <div className="mt-2 flex items-center gap-2">
                <Badge tone={area.status === "improved" ? "success" : "neutral"}>
                  {IMPROVEMENT_STATUS_LABEL[area.status]}
                </Badge>
                <Select
                  aria-label={`${area.title} status`}
                  value={area.status}
                  onChange={(event) =>
                    updateArea.mutate({
                      id: area.id,
                      payload: { status: event.target.value as ImprovementStatus },
                    })
                  }
                  className="h-8 w-auto text-[12px]"
                >
                  {Object.entries(IMPROVEMENT_STATUS_LABEL).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </Select>
              </div>
            </li>
          ))}
        </ul>
      )}

      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={editing ? "Edit improvement area" : "Add improvement area"}
        description="Use your own interview feedback. No predictions or scores."
        size="md"
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)} disabled={createArea.isPending}>
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={save}
              loading={createArea.isPending || updateArea.isPending}
            >
              {editing ? "Save area" : "Add area"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Improvement area" htmlFor="improvement-title" required>
            <Input
              id="improvement-title"
              maxLength={250}
              value={form.title}
              onChange={(event) => setForm({ ...form, title: event.target.value })}
              placeholder="e.g. SQL, system design, communication"
            />
          </Field>
          <Field label="Status" htmlFor="improvement-status">
            <Select
              id="improvement-status"
              value={form.status}
              onChange={(event) =>
                setForm({ ...form, status: event.target.value as ImprovementStatus })
              }
            >
              {Object.entries(IMPROVEMENT_STATUS_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Notes" htmlFor="improvement-notes">
            <Textarea
              id="improvement-notes"
              rows={4}
              maxLength={20_000}
              value={form.notes}
              onChange={(event) => setForm({ ...form, notes: event.target.value })}
              placeholder="What to practise and what progress looks like."
            />
          </Field>
          <Field label="Link to interview" htmlFor="improvement-interview">
            <Select
              id="improvement-interview"
              value={form.interview_id}
              onChange={(event) => setForm({ ...form, interview_id: event.target.value })}
            >
              <option value="">Not linked</option>
              {interviewOptions.map((interview) => (
                <option key={interview.id} value={interview.id}>
                  Round {interview.round_no} · {interview.application.title} —{" "}
                  {interview.application.company_name}
                </option>
              ))}
            </Select>
          </Field>
          {formError && <InlineAlert title="Could not save area">{formError}</InlineAlert>}
        </div>
      </Modal>
    </section>
  );
}
